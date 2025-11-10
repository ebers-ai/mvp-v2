from __future__ import annotations
import os
from typing import Dict, Any
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, AnyMessage
from langsmith import traceable
from pipe.agent.state import ClinicalState

from .embeddings import search_snomed
from langsmith import traceable  # (já importado acima; ok manter)


from .helpers import (
    make_manual_interrupt,
    wait_human,
    coerce_action_args,
    _get_last_human_text,
    _get_last_ai_text,
    _replace_last_human_text,
    _replace_last_ai_text,
    _append_human,
    save_partial_state,
    
)

from .tools import (
    extract_and_split_file,
    segment_text,
    clean_text,
    anon_chat_phi,
    intl_clinical_terms,
)

from dotenv import load_dotenv 
load_dotenv()  # ← Depois carrega .env

# ← DEPOIS define variáveis
MODEL_NAME = os.getenv("MODEL", "gpt-4o-mini")
llm = ChatOpenAI(model=MODEL_NAME, temperature=0)

# ===== Nodos Clínicos com HITL =====

# --- PreProcess: anonimiza e grava em clinical_text ---
@traceable(name="PreProcess")
def pre_process(state: ClinicalState) -> ClinicalState:
    raw = (state.get("clinical_text_raw") or "").strip()

    if not raw:
        state["messages"] = [AIMessage(
            content="Não encontrei texto clínico. Envie um texto com estrutura médica."
        )]
        return state

    try:
        res = anon_chat_phi.invoke({"text": raw}) or {}
        anon = res.strip() if isinstance(res, str) else (res.get("redacted_text") or "").strip()
    except Exception:
        anon = ""

    if not anon:
        state["messages"] = [AIMessage(content="❌ Erro ao anonimizar")]
        state["clinical_text_raw"] = ""
        return state

    state["clinical_text_original"] = raw
    state["clinical_text"] = anon
    save_partial_state(state, "pre_process")
    return state

# --- Review do PreProcess: aprovar/editar o anonimizado ---
@traceable(name="Review PreProcess")
def review_pre_process_node(state: ClinicalState) -> ClinicalState:
    original = state.get("clinical_text_original", "")
    anon = state.get("clinical_text", "")

    req = make_manual_interrupt(
        action="preprocess_revisar",
        args={"original_text": original, "anonymized_text": anon},
        description_md="### Revisão de Anonimização\nCompare, edite e confirme o texto ANONIMIZADO.",
        allow_accept=True, allow_edit=True, allow_ignore=True, allow_respond=True,
    )
    hr = wait_human(req)

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        edited_anon = ar["args"].get("anonymized_text", anon)
        if isinstance(edited_anon, str) and edited_anon.strip():
            state["clinical_text"] = edited_anon.strip()

    save_partial_state(state, "review_pre_process")
    return state

# ---
@traceable(name="Ingest and Segment Node")
def ingest_and_segment(state: dict) -> dict:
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


    save_partial_state(state, "ingest_segment")
    return state

@traceable(name="Review Segment Node")
def review_segment_node(state: Dict[str, Any]) -> Dict[str, Any]:
    req = make_manual_interrupt(
        action="segmento_revisar",
        args={"chunks": state.get("chunks", [])},
        description_md="### Revisão de Segmentação\nAjuste/ordene/remova segmentos.",
        allow_accept=True, allow_edit=True, allow_ignore=True, allow_respond=True,
    )
    hr = wait_human(req)
    if hr["type"] in ("accept","edit","response"):
        ar = coerce_action_args(hr["args"])
        state["chunks"] = ar["args"].get("chunks", state.get("chunks", []))
    save_partial_state(state, "review_segment")
    return state

# ---
@traceable(name="Annotate and Normalize Node")
def annotate_and_normalize(state: dict) -> dict:
    chunks = state.get("chunks", []) or []
    
    NORMALIZE_PROMPT = "Normalize medical text: Expand abbreviations, correct spelling, standardize dates..."
    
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

@traceable(name="Review Normalization Node") 
def review_normalization_node(state: Dict[str, Any]) -> Dict[str, Any]:
    req = make_manual_interrupt(
        action="normalizacao_revisar",
        args={"chunks": state.get("chunks", [])},
        description_md="### Revisão de Normalização\nAjuste expansões/diffs.",
        allow_accept=True, allow_edit=True, allow_ignore=True, allow_respond=True,
    )
    hr = wait_human(req)
    if hr["type"] in ("accept","edit","response"):
        ar = coerce_action_args(hr["args"])
        state["chunks"] = ar["args"].get("chunks", state.get("chunks", []))
    save_partial_state(state, "review_normalization")
    return state

# ---
@traceable(name="Concept Clinical Node")
def concept_clinical_node(state: Dict[str, Any]) -> Dict[str, Any]:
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
        save_partial_state(state, "concept_clinical")
    except Exception:
        pass
    return state

@traceable(name="Review Concept Node (HITL)")
def review_concept_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Interrupção para revisão humana dos conceitos sugeridos (adicionar/remover/editar).
    """
    req = make_manual_interrupt(
        action="conceito_revisar",
        args={"chunks": state.get("chunks", [])},
        description_md="### Revisão de Conceitos\nEdite/aceite conceitos sugeridos.",
        allow_accept=True, allow_edit=True, allow_ignore=True, allow_respond=True,
    )
    hr = wait_human(req)
    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        state["chunks"] = ar["args"].get("chunks", state.get("chunks", []))
    try:
        save_partial_state(state, "review_concept")
    except Exception:
        pass
    return state

# ---
@traceable(name="Snomed Processing Node")
def snomed_processing(state: dict) -> dict:
    print("[INFO] Iniciando etapa de pós-coordenação SNOMED...")
    chunks = state.get("chunks", [])
    if not chunks:
        raise ValueError("Nenhum chunk normalizado encontrado para processar SNOMED.")

    out = []
    for chunk in chunks:
        concepts_text = (chunk.get("concepts_text") or "").replace("\r", "").strip()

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
                else:
                    # fallback: mantém o termo textual caso não encontre
                    post_blocks.append(ln)

            out.append({
                **chunk,
                "postcoord": " \n ".join(post_blocks),
                "status": "postcoord",
            })
            continue

        # Se não houver concepts_text, não faz busca: postcoord vazio
        out.append({**chunk, "postcoord": "", "status": "postcoord"})

    state["chunks"] = out
    state["ran_pipeline"] = True
    save_partial_state(state, "snomed_processing")
    return state


@traceable(name="Review Snomed Node")
def review_snomed_node(state: Dict[str, Any]) -> Dict[str, Any]:
    req = make_manual_interrupt(
        action="snomed_revisar",
        args={"chunks": state.get("chunks", [])},
        description_md="### Revisão SNOMED\nAjuste a expressão pós-coordenada.",
        allow_accept=True, allow_edit=True, allow_ignore=True, allow_respond=True,
    )
    hr = wait_human(req)
    if hr["type"] in ("accept","edit","response"):
        ar = coerce_action_args(hr["args"])
        state["chunks"] = ar["args"].get("chunks", state.get("chunks", []))
    save_partial_state(state, "review_snomed")
    return state
