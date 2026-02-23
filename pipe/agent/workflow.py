from __future__ import annotations
from dotenv import load_dotenv 
load_dotenv() 
import os
import re
import json
from itertools import groupby
from typing import Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, AnyMessage
from langsmith import traceable
from pipe.agent.state import ClinicalState
from pipe.agent.prompts import (NORMALIZE_PROMPT)
from pipe.agent.constants import (FHIR_CATEGORY_TO_RESOURCE)

from .embeddings import search_snomed

from .helpers import (
    make_manual_interrupt,
    wait_human,
    coerce_action_args,
    _get_last_human_text,
    save_partial_state,
    append_hitl_event,
)

from .tools import (
    segment_text,
    anon_chat_phi,
    intl_clinical_terms,
    _infer_clinical_category,
)

MODEL_NAME = os.getenv("MODEL", "gpt-4o-mini")
llm = ChatOpenAI(model=MODEL_NAME, temperature=0)


# =============================================================================
# preprocess -> anonymize -> segment -> categorize -> normalize(só clinicos) -> 
# structure -> snomed -> fhir 
# =============================================================================
@traceable(name="PreProcess")
def preprocess(state: ClinicalState) -> ClinicalState:
    pass

@traceable(name="Anonymize")
def anonymize(state: ClinicalState) -> ClinicalState:
    pass

@traceable(name="Segment")
def segment(state: dict) -> dict:
    src = (state.get("clinical_text") or "").strip()
    source_is_anon = bool(src)
    if not src:
        src = (state.get("clinical_text_raw") or "").strip()
    if not src:
        src = (_get_last_human_text(state.get("messages", [])) or "").strip()
    if not src:
        raise ValueError("Nenhum texto clínico recebido para processar.")

    pieces = segment_text.invoke({"text": src, "min_words": 3})
    state["chunks"] = []
    source_is_anon = bool(state.get("clinical_text"))
    for i, s in enumerate(pieces):
        item = {"id": i, "raw": s, "status": "segmented"}
        if source_is_anon:
            item["anon"] = s
        state["chunks"].append(item)


    save_partial_state(state, "segment")
    return state

@traceable(name="Categorize")
def categorize(state: dict) -> dict:
    chunks = state.get("chunks", []) or []
    out = []
    for chunk in chunks:
        src = chunk.get("anon") or chunk.get("raw") or ""
        category = _infer_clinical_category(src)
        out.append(
            {
                **chunk,
                "clinical_category": category,
                "is_clinical": category != "non_clinical",
                "status": "classified",
            }
        )

    state["chunks"] = out
    state["chunk_categories"] = [c.get("clinical_category") for c in out]
    save_partial_state(state, "categorize")
    return state

@traceable(name="Normalize")
def normalize(state: dict) -> dict:
    chunks = state.get("chunks", []) or []

    results = []
    for chunk in chunks:
        text = chunk.get("anon", chunk.get("raw", ""))
        try:
            msg = llm.invoke([
                SystemMessage(content=NORMALIZE_PROMPT),
                HumanMessage(content=text)
            ])
            normalized = msg.content
        except Exception as e:
            print(f"[WARN] Normalização falhou para chunk {chunk['id']}: {e}")
            normalized = text  # Fallback: use texto original
        
        results.append({
            **chunk,
            "normalized": normalized,
            "status": "normalized",
            "error": str(e) if 'e' in locals() else None
        })
    
    state["normalized_chunks"] = [r.get("normalized") for r in results]
    state["chunks"] = results
    save_partial_state(state, "normalize")
    return state

@traceable(name="Concepts")
def concepts(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Usa a tool 'intl_clinical_terms' para escrever, em inglês e estilo SNOMED CT,
    os termos clínicos do chunk NORMALIZADO. 
    Salva em item['concepts_text'] (string, não lista).
    """
    out = []
    for item in state.get("chunks", []):
        norm = item.get("normalized") or item.get("anon") or item.get("raw") or ""
        try:
            terms_str = intl_clinical_terms.invoke({"text": norm, "max_terms": 8}) or "Clinical finding (finding)"
        except Exception as e:
            terms_str = "Clinical finding (finding)"
            item = {**item, "error": f"concept_terms_failed: {e}"}

        # grava como STRING (não lista), conforme seu requisito
        out.append({
            **item,
            "concepts_text": terms_str,
            "status": "concepts"
        })

    state["chunks"] = out
    try:
        save_partial_state(state, "concepts")
    except Exception:
        pass
    return state

@traceable(name="Structure")
def structure(state: dict) -> dict:
    chunks = state.get("chunks", []) or []
    out = []
    for chunk in chunks:
        category = (chunk.get("clinical_category") or "").strip() or _infer_clinical_category(
            chunk.get("normalized") or chunk.get("anon") or chunk.get("raw") or ""
        )
        fhir_type = FHIR_CATEGORY_TO_RESOURCE.get(category, "Basic")
        concepts_text = (chunk.get("concepts_text") or "").strip()
        code_text = _first_non_empty_line(concepts_text) or (
            chunk.get("normalized") or chunk.get("anon") or chunk.get("raw") or "clinical statement"
        )
        clinical_status = _default_fhir_status(fhir_type)
        fhir_structured = {
            "fhir_type": fhir_type,
            "code_text": code_text,
            "clinical_status": clinical_status,
            "clinical_category": category,
        }
        out.append(
            {
                **chunk,
                "clinical_category": category,
                "fhir_type": fhir_type,
                "fhir_structured": fhir_structured,
                "status": "structured",
            }
        )

    state["chunks"] = out
    save_partial_state(state, "structure")
    return state

@traceable(name="Snomed")
def snomed(state: dict) -> dict:
    print("[INFO] Iniciando etapa de pós-coordenação SNOMED...")
    chunks = state.get("chunks", [])
    if not chunks:
        raise ValueError("Nenhum chunk normalizado encontrado para processar SNOMED.")

    out = []
    for chunk in chunks:
        concepts_text = (chunk.get("concepts_text") or "").replace("\r", "").strip()
        snomed_candidates = []
        primary_snomed = None

        if concepts_text:
            lines = [ln.strip() for ln in concepts_text.split("\n") if ln.strip()]
            post_blocks = []

            for ln in lines:
                # Usa o search_snomed APENAS na linha de concepts_text
                matches = search_snomed(ln, k=8, distance_threshold=0.7) or []
                best = matches[0] if matches else None

                # Pós-coordenação simples por linha (apenas conceito principal)
                if best:
                    post_blocks.append(f"{best.get('conceptId','???')} |{best.get('term','N/A')}|")
                    coding = {
                        "system": "http://snomed.info/sct",
                        "code": best.get("conceptId", ""),
                        "display": best.get("term", ""),
                    }
                    snomed_candidates.append(coding)
                    if primary_snomed is None:
                        primary_snomed = coding
                else:
                    # fallback: mantém o termo textual caso não encontre
                    post_blocks.append(ln)

            out.append({
                **chunk,
                "postcoord": " \n ".join(post_blocks),
                "snomed_candidates": snomed_candidates,
                "primary_snomed": primary_snomed,
                "status": "postcoord",
            })
            continue

        # Se não houver concepts_text, não faz busca: postcoord vazio
        out.append(
            {
                **chunk,
                "postcoord": "",
                "snomed_candidates": [],
                "primary_snomed": None,
                "status": "postcoord",
            }
        )

    state["chunks"] = out
    state["ran_pipeline"] = True
    save_partial_state(state, "snomed")
    return state

@traceable(name="Fhir")
def fhir(state: dict) -> dict:
    chunks = state.get("chunks", []) or []
    patient_ref = state.get("subject_ref") or "Patient/123"
    encounter_ref = state.get("encounter_ref") or "Encounter/enc-1"

    resources = []
    out = []

    for chunk in chunks:
        fhir_structured = chunk.get("fhir_structured") or {}
        resource_type = fhir_structured.get("fhir_type") or chunk.get("fhir_type") or "Basic"
        code_text = (
            fhir_structured.get("code_text")
            or _first_non_empty_line(chunk.get("concepts_text") or "")
            or chunk.get("normalized")
            or chunk.get("anon")
            or chunk.get("raw")
            or "clinical statement"
        )
        status = fhir_structured.get("clinical_status") or _default_fhir_status(resource_type)
        coding = chunk.get("primary_snomed")

        code_obj = {"text": code_text}
        if coding and coding.get("code"):
            code_obj["coding"] = [coding]

        resource_id = f"{resource_type.lower()}-{chunk.get('id', len(resources))}"
        resource = {
            "resourceType": resource_type,
            "id": resource_id,
            "code": code_obj,
        }

        if resource_type == "FamilyMemberHistory":
            resource["patient"] = {"reference": patient_ref}
        elif resource_type == "Patient":
            resource["id"] = patient_ref.split("/")[-1]
        else:
            resource["subject"] = {"reference": patient_ref}

        if resource_type not in {"Patient"}:
            resource["encounter"] = {"reference": encounter_ref}

        if status:
            resource["status"] = status
        if resource_type == "Condition" and status:
            resource["clinicalStatus"] = {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                        "code": status,
                    }
                ]
            }
        if resource_type == "Observation":
            resource["valueString"] = chunk.get("normalized") or code_text

        resources.append(resource)
        out.append({**chunk, "fhir_resource": resource, "status": "fhir_ready"})

    state["chunks"] = out
    state["fhir_resources"] = resources
    state["fhir_bundle"] = {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [{"resource": r} for r in resources],
    }
    save_partial_state(state, "fhir")
    return state
