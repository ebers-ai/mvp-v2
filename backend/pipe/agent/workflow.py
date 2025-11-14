from __future__ import annotations
from dotenv import load_dotenv 
load_dotenv() 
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
    append_hitl_event,
    
)

from .tools import (
    extract_and_split_file,
    segment_text,
    clean_text,
    anon_chat_phi,
    intl_clinical_terms,
)


# ← DEPOIS define variáveis
MODEL_NAME = os.getenv("MODEL", "gpt-4o-mini")
llm = ChatOpenAI(model=MODEL_NAME, temperature=0)

# ===== Nodos Clínicos com HITL =====

# --- PreProcess: anonimiza e grava em clinical_text ---
from langchain_core.messages import AIMessage
# já tem os helpers importados:
# from .helpers import _get_last_human_text, _get_last_ai_text, _replace_last_ai_text, _append_human, ...

@traceable(name="PreProcess")
def pre_process(state: ClinicalState) -> ClinicalState:
    # 1) Primeiro tenta usar clinical_text_raw (caso venha de /chat ou teste direto)
    raw = (state.get("clinical_text_raw") or "").strip()

    # 2) Se estiver vazio, tenta pegar o último texto humano das mensagens
    if not raw:
        msgs = state.get("messages") or []
        last_human = _get_last_human_text(msgs)
        raw = (last_human or "").strip()
        if raw:
            state["clinical_text_raw"] = raw

    # 3) Se mesmo assim não tiver nada, aí sim reclama
    if not raw:
        state["messages"] = [
            AIMessage(
                content="Não encontrei texto clínico. Envie um texto com estrutura médica (por exemplo, evolução, HDA, exame físico, impressão e conduta)."
            )
        ]
        state["clinical_text_original"] = None
        state["clinical_text"] = None
        return state

    # 4) Anonimização
    try:
        res = anon_chat_phi.invoke({"text": raw}) or {}
        anon = (
            res.strip()
            if isinstance(res, str)
            else (res.get("redacted_text") or "").strip()
        )
    except Exception:
        anon = ""

    if not anon:
        state["messages"] = [AIMessage(content="❌ Erro ao anonimizar o texto clínico.")]
        state["clinical_text_raw"] = raw
        state["clinical_text_original"] = raw
        state["clinical_text"] = None
        return state

    # 5) Atualiza campos clínicos
    state["clinical_text_original"] = raw
    state["clinical_text"] = anon

    # 6) ***AQUI É A MÁGICA DO BALÃO***
    preview = f"Texto clínico anonimizado:\n\n{anon}"

    msgs = state.get("messages") or []

    # Se quiser sempre criar um novo balão:
    msgs.append(AIMessage(content=preview))

    # (se depois quiser algo mais sofisticado, dá pra usar _replace_last_ai_text
    #  para substituir a última resposta genérica do nó de chat pela versão anonimizada)

    state["messages"] = msgs

    # 7) Salva partial state
    save_partial_state(state, "pre_process")
    return state


# --- Review do PreProcess: aprovar/editar o anonimizado ---
@traceable(name="Review PreProcess")
def review_pre_process_node(state: ClinicalState) -> ClinicalState:
    original = state.get("clinical_text_original", "")
    anon = state.get("clinical_text", "")

    # 1) Marca etapa HITL atual + schema de UI
    state["hitl_stage"] = "review_pre_process"
    state["hitl_ui_schema"] = {
        "stage": "review_pre_process",
        "type": "form",
        "title": "Revisão de Anonimização",
        "description": "Compare, edite e confirme o texto anonimizado.",
        "fields": [
            {
                "type": "checkbox",
                "name": "anon_ok",
                "label": "Anonimização correta?",
            },
            {
                "type": "textarea",
                "name": "anon_feedback",
                "label": "Observações do médico",
            },
        ],
        "data": {
            "original_text": original,
            "anonymized_text": anon,
        },
    }

    req = make_manual_interrupt(
        action="preprocess_revisar",
        args={"original_text": original, "anonymized_text": anon},
        description_md="### Revisão de Anonimização\nCompare, edite e confirme o texto ANONIMIZADO.",
        allow_accept=True,
        allow_edit=True,
        allow_ignore=True,
        allow_respond=True,
    )
    hr = wait_human(req)

    accepted = None
    feedback = None
    edited_anon = anon

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        edited_anon = ar["args"].get("anonymized_text", anon) or anon
        if isinstance(edited_anon, str) and edited_anon.strip():
            state["clinical_text"] = edited_anon.strip()

        accepted = bool(ar["args"].get("anon_ok", False))
        feedback = ar["args"].get("anon_feedback")

    # 🔹 aqui entra o helper centralizado
    append_hitl_event(
        state,
        {
            "stage": "review_pre_process",
            "type": hr["type"],
            "accepted": accepted,
            "has_feedback": bool(feedback),
            "feedback": feedback,
            "changed_text": (edited_anon.strip() != anon.strip()),
        },
    )

    save_partial_state(state, "review_pre_process")

    # se você quiser limpar a UI pra próxima etapa:
    state["hitl_stage"] = None
    state["hitl_ui_schema"] = {}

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
def review_segment_node(state: ClinicalState) -> ClinicalState:
    chunks_before = state.get("chunks", []) or []

    # 1) HITL stage + schema
    state["hitl_stage"] = "review_segment"
    state["hitl_ui_schema"] = {
        "stage": "review_segment",
        "type": "chunks_review",
        "title": "Revisão de Segmentação",
        "description": "Ajuste/ordene/remova segmentos.",
        "chunks": chunks_before,
        "actions": [
            {
                "type": "button-group",
                "name": "status",
                "options": ["correto", "incorreto"],
                "per_chunk": True,
            },
            {
                "type": "editable-text",
                "name": "edited_text",
                "label": "Texto ajustado (opcional)",
                "per_chunk": True,
            },
        ],
    }

    req = make_manual_interrupt(
        action="segmento_revisar",
        args={"chunks": chunks_before},
        description_md="### Revisão de Segmentação\nAjuste/ordene/remova segmentos.",
        allow_accept=True,
        allow_edit=True,
        allow_ignore=True,
        allow_respond=True,
    )
    hr = wait_human(req)

    chunks_after = chunks_before

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        chunks_after = ar["args"].get("chunks", chunks_before) or chunks_before
        state["chunks"] = chunks_after

    # calcular quantos chunks foram alterados (bem simples, por len)
    append_hitl_event(
        state,
        {
            "stage": "review_segment",
            "type": hr["type"],
            "num_chunks_before": len(chunks_before),
            "num_chunks_after": len(chunks_after),
            "changed": chunks_after != chunks_before,
        },
    )

    save_partial_state(state, "review_segment")

    state["hitl_stage"] = None
    state["hitl_ui_schema"] = {}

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
def review_normalization_node(state: ClinicalState) -> ClinicalState:
    chunks_before = state.get("chunks", []) or []

    state["hitl_stage"] = "review_normalization"
    state["hitl_ui_schema"] = {
        "stage": "review_normalization",
        "type": "chunks_review",
        "title": "Revisão de Normalização",
        "description": "Ajuste expansões/diffs.",
        "chunks": chunks_before,
        "actions": [
            {
                "type": "editable-text",
                "name": "normalized",
                "label": "Texto normalizado",
                "per_chunk": True,
            }
        ],
    }

    req = make_manual_interrupt(
        action="normalizacao_revisar",
        args={"chunks": chunks_before},
        description_md="### Revisão de Normalização\nAjuste expansões/diffs.",
        allow_accept=True,
        allow_edit=True,
        allow_ignore=True,
        allow_respond=True,
    )
    hr = wait_human(req)

    chunks_after = chunks_before

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        chunks_after = ar["args"].get("chunks", chunks_before) or chunks_before
        state["chunks"] = chunks_after

    append_hitl_event(
        state,
        {
            "stage": "review_normalization",
            "type": hr["type"],
            "num_chunks_before": len(chunks_before),
            "num_chunks_after": len(chunks_after),
            "changed": chunks_after != chunks_before,
        },
    )

    save_partial_state(state, "review_normalization")
    state["hitl_stage"] = None
    state["hitl_ui_schema"] = {}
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
def review_concept_node(state: ClinicalState) -> ClinicalState:
    chunks_before = state.get("chunks", []) or []

    state["hitl_stage"] = "review_concept"
    state["hitl_ui_schema"] = {
        "stage": "review_concept",
        "type": "concepts_review",
        "title": "Revisão de Conceitos",
        "description": "Edite/aceite conceitos sugeridos.",
        "chunks": chunks_before,
        "concept_fields": [
            {"name": "concept_id", "label": "ConceptId"},
            {"name": "term", "label": "Termo"},
            {"name": "validated", "label": "Validado?", "type": "checkbox"},
        ],
    }

    req = make_manual_interrupt(
        action="conceito_revisar",
        args={"chunks": chunks_before},
        description_md="### Revisão de Conceitos\nEdite/aceite conceitos sugeridos.",
        allow_accept=True,
        allow_edit=True,
        allow_ignore=True,
        allow_respond=True,
    )
    hr = wait_human(req)

    chunks_after = chunks_before

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        chunks_after = ar["args"].get("chunks", chunks_before) or chunks_before
        state["chunks"] = chunks_after

    try:
        append_hitl_event(
            state,
            {
                "stage": "review_concept",
                "type": hr["type"],
                "num_chunks_before": len(chunks_before),
                "num_chunks_after": len(chunks_after),
                "changed": chunks_after != chunks_before,
            },
        )
        save_partial_state(state, "review_concept")
    except Exception:
        pass

    state["hitl_stage"] = None
    state["hitl_ui_schema"] = {}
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
def review_snomed_node(state: ClinicalState) -> ClinicalState:
    chunks_before = state.get("chunks", []) or []

    state["hitl_stage"] = "review_snomed"
    state["hitl_ui_schema"] = {
        "stage": "review_snomed",
        "type": "snomed_review",
        "title": "Revisão SNOMED",
        "description": "Ajuste a expressão pós-coordenada.",
        "chunks": chunks_before,
        "fields": [
            {
                "type": "checkbox",
                "name": "snomed_ok",
                "label": "Expressão SNOMED coerente?",
            },
            {
                "type": "textarea",
                "name": "snomed_feedback",
                "label": "Justificativa / comentários",
            },
        ],
    }

    req = make_manual_interrupt(
        action="snomed_revisar",
        args={"chunks": chunks_before},
        description_md="### Revisão SNOMED\nAjuste a expressão pós-coordenada.",
        allow_accept=True,
        allow_edit=True,
        allow_ignore=True,
        allow_respond=True,
    )
    hr = wait_human(req)

    chunks_after = chunks_before
    accepted = None
    feedback = None

    if hr["type"] in ("accept", "edit", "response"):
        ar = coerce_action_args(hr["args"])
        chunks_after = ar["args"].get("chunks", chunks_before) or chunks_before
        state["chunks"] = chunks_after

        accepted = bool(ar["args"].get("snomed_ok", False))
        feedback = ar["args"].get("snomed_feedback")

    append_hitl_event(
        state,
        {
            "stage": "review_snomed",
            "type": hr["type"],
            "accepted": accepted,
            "has_feedback": bool(feedback),
            "feedback": feedback,
            "num_chunks_before": len(chunks_before),
            "num_chunks_after": len(chunks_after),
        },
    )

    save_partial_state(state, "review_snomed")
    state["hitl_stage"] = None
    state["hitl_ui_schema"] = {}
    return state
