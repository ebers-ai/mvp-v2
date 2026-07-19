from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict

from langgraph.graph import END, StateGraph

from .assertion_llm import assertion_periphery_llm
from .assertion_reconciliation import reconcile_assertion
from .context_lexicon import semantic_type_from_concept
from .tools import (
    TARGET_CONCEPT_CATEGORIES,
    anchor_concepts_to_text,
    assertion_for_concept,
    expand_medical_terms,
    infer_clinical_category,
    intl_clinical_terms,
)


class CategoryState(TypedDict, total=False):
    chunks: list[dict[str, Any]]
    categories: list[dict[str, Any]]
    prompt_overrides: dict[str, str]
    status: str


class ConceptState(TypedDict, total=False):
    chunks: list[dict[str, Any]]
    concept_candidates: list[dict[str, Any]]
    prompt_overrides: dict[str, str]
    status: str


class AssertionState(TypedDict, total=False):
    concept_candidates: list[dict[str, Any]]
    assertions: list[dict[str, Any]]
    status: str


def _prompt_override(state: CategoryState | ConceptState, key: str) -> str | None:
    overrides = state.get("prompt_overrides") or {}
    if not isinstance(overrides, dict):
        return None
    value = overrides.get(key)
    return str(value) if value else None


def categorize(state: CategoryState) -> CategoryState:
    categories: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        category_payload: dict[str, Any] = {"text": str(chunk.get("normalized") or chunk.get("anon") or "")}
        category_prompt = _prompt_override(state, "ai_extraction.categorize")
        if category_prompt:
            category_payload["prompt_override"] = category_prompt
        result = infer_clinical_category.invoke(category_payload)
        categories.append(
            {
                "chunk_id": chunk.get("id"),
                "clinical_category": result.get("clinical_category", "Clinical"),
                "confidence": result.get("confidence", 0.0),
                "status": "categorized",
            }
        )
    state["categories"] = categories
    state["status"] = "categorized"
    return state


def persist_category_result(state: CategoryState) -> CategoryState:
    state["status"] = "completed"
    return state


def normalize_segments(state: ConceptState) -> ConceptState:
    normalized_chunks: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        text = str(chunk.get("normalized") or chunk.get("anon") or "")
        normalization_payload: dict[str, Any] = {"text": text}
        normalize_prompt = _prompt_override(state, "ai_extraction.normalize")
        if normalize_prompt:
            normalization_payload["prompt_override"] = normalize_prompt
        normalization = expand_medical_terms.invoke(normalization_payload)

        category_payload = {"text": normalization.get("normalized_text") or text}
        category_prompt = _prompt_override(state, "ai_extraction.categorize")
        if category_prompt:
            category_payload["prompt_override"] = category_prompt
        category_result = infer_clinical_category.invoke(category_payload)
        normalized_chunks.append(
            {
                **chunk,
                **normalization,
                "clinical_category": chunk.get("clinical_category") or category_result.get("clinical_category", "Clinical"),
                "category_confidence": category_result.get("confidence", 0.0),
                "normalized": normalization.get("normalized_text") or text,
                "status": "normalized",
            }
        )
    state["chunks"] = normalized_chunks
    state["status"] = "normalized"
    return state


def concepts(state: ConceptState) -> ConceptState:
    concept_candidates: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        category = str(chunk.get("clinical_category") or "")
        normalized_text = str(chunk.get("normalized_text") or chunk.get("normalized") or chunk.get("anon") or "")
        base = {
            "chunk_id": chunk.get("id"),
            "paragrafo": chunk.get("paragrafo"),
            "anon": chunk.get("anon"),
            "clinical_category": category,
            "original_text": chunk.get("original_text") or chunk.get("anon"),
            "normalized_text": normalized_text,
            "expanded_abbreviations": chunk.get("expanded_abbreviations", []),
            "normalization_confidence": chunk.get("confidence"),
            "category_confidence": chunk.get("category_confidence"),
        }

        if category not in TARGET_CONCEPT_CATEGORIES or not normalized_text.strip():
            concept_candidates.append(
                {
                    **base,
                    "concepts": [],
                    "concepts_raw": "",
                    "concepts_anchored": [],
                    "concepts_audit": [],
                    "concepts_text": "",
                    "status": "skipped_non_target_category",
                }
            )
            continue

        term_payload: dict[str, Any] = {"text": normalized_text, "max_terms": 8}
        term_prompt = _prompt_override(state, "ai_extraction.intl_clinical_terms")
        if term_prompt:
            term_payload["prompt_override"] = term_prompt
        raw_terms = intl_clinical_terms.invoke(term_payload)
        anchored = anchor_concepts_to_text.invoke({"text": normalized_text, "raw_concepts": raw_terms})
        accepted = anchored.get("accepted", [])
        if not accepted:
            concept_candidates.append(
                {
                    **base,
                    "concepts": [],
                    "concepts_raw": raw_terms,
                    "concepts_anchored": [],
                    "concepts_audit": anchored.get("audit", []),
                    "concepts_text": "",
                    "status": "no_anchored_concepts",
                }
            )
            continue

        for accepted_concept in accepted:
            concept_candidates.append(
                {
                    **base,
                    **accepted_concept,
                    "concepts": [accepted_concept.get("concept")],
                    "concepts_raw": raw_terms,
                    "concepts_anchored": accepted,
                    "concepts_audit": anchored.get("audit", []),
                    "concepts_text": anchored.get("concepts_text", ""),
                    "status": "concepts_extracted",
                }
            )

    state["concept_candidates"] = concept_candidates
    state["status"] = "concepts_extracted"
    return state


def persist_concept_candidates(state: ConceptState) -> ConceptState:
    state["status"] = "completed"
    return state


def _concept_id_for(candidate: dict[str, Any]) -> str:
    source_span = candidate.get("source_span") or {}
    concept_key = (candidate.get("concept"), source_span.get("start"), source_span.get("end"))
    return f"ent-{candidate.get('chunk_id')}-{abs(hash(concept_key)) % 1000000}"


def _legacy_status_and_confidence(final_context: dict[str, Any]) -> tuple[str, float]:
    """Mesmo dobramento pro enum legado de 3 valores (present/absent/possible)
    que tools.py:assertion_for_concept aplica pro lado determinístico sozinho
    - reaplicado aqui sobre o final_context JÁ reconciliado, porque em casos
    llm_only/assertion_conflict o valor final pode vir de uma fonte diferente
    da que o tool determinístico usou pra calcular seu próprio legacy_status."""
    assertion = final_context.get("assertion") or "present"
    certainty = final_context.get("certainty") or "certain"
    legacy_status = "possible" if assertion == "present" and certainty in {"possible", "probable"} else assertion
    confidence = 0.96 if legacy_status == "absent" else (0.74 if legacy_status == "possible" else 0.86)
    return legacy_status, confidence


def assertion_detection(state: AssertionState) -> AssertionState:
    candidates = [
        candidate
        for candidate in state.get("concept_candidates", [])
        if candidate.get("concept") and candidate.get("source_span")
    ]
    for candidate in candidates:
        candidate["concept_id"] = _concept_id_for(candidate)

    # 1. Motor determinístico roda pra todo conceito, sem exceção (nunca é
    #    condicionado ao resultado da LLM nem vice-versa).
    deterministic_by_id: dict[str, dict[str, Any]] = {
        candidate["concept_id"]: assertion_for_concept.invoke({"candidate": candidate}) for candidate in candidates
    }

    # 2. LLM roda em lote por chunk (não por conceito) - preserva coordenação
    #    entre conceitos da mesma frase e nunca vê o resultado determinístico
    #    (análise independente, não confirmação - ver seção 6-8 do documento).
    chunks: dict[Any, list[dict[str, Any]]] = {}
    for candidate in candidates:
        chunks.setdefault(candidate.get("chunk_id"), []).append(candidate)

    llm_by_id: dict[str, dict[str, Any]] = {}
    for chunk_candidates in chunks.values():
        chunk_text = str(chunk_candidates[0].get("normalized_text") or chunk_candidates[0].get("anon") or "")
        llm_payload = [
            {
                "concept_id": candidate["concept_id"],
                "source_text": (candidate.get("source_span") or {}).get("text"),
                "source_start": (candidate.get("source_span") or {}).get("start"),
                "source_end": (candidate.get("source_span") or {}).get("end"),
                "normalized_term": candidate.get("concept"),
                "semantic_type": semantic_type_from_concept(str(candidate.get("concept") or "")),
            }
            for candidate in chunk_candidates
        ]
        try:
            llm_results = assertion_periphery_llm.invoke({"chunk_text": chunk_text, "concepts": llm_payload})
        except Exception:
            llm_results = []
        for result in llm_results:
            concept_id = result.get("concept_id")
            if concept_id:
                llm_by_id[concept_id] = result

    # 3. Reconciliação automática, sem humano no loop - produz um
    #    final_context executável pra todo conceito, mesmo em divergência.
    assertions = []
    for candidate in candidates:
        concept_id = candidate["concept_id"]
        deterministic_result = deterministic_by_id[concept_id]
        reconciliation = reconcile_assertion(
            concept_id,
            deterministic_result["deterministic_result"],
            llm_by_id.get(concept_id),
        )
        legacy_status, confidence = _legacy_status_and_confidence(reconciliation["final_context"])

        review_flags = dict(deterministic_result.get("review_flags") or {})
        review_reasons = [name for name, active in review_flags.items() if active]
        if reconciliation["requires_clinical_review"]:
            review_reasons.append(f"reconciliation:{reconciliation['classification']}")

        assertions.append(
            {
                **deterministic_result,
                "assertion_status": legacy_status,
                "certainty": reconciliation["final_context"].get("certainty"),
                "temporality": reconciliation["final_context"].get("temporality"),
                "experiencer": reconciliation["final_context"].get("experiencer"),
                "context_confidence": confidence,
                "requires_human_review": bool(deterministic_result.get("requires_human_review"))
                or reconciliation["requires_clinical_review"],
                "review_reason": ";".join(review_reasons) if review_reasons else None,
                "llm_result": llm_by_id.get(concept_id),
                "reconciliation": reconciliation,
                "processing_status": reconciliation["processing_status"],
                "clinical_validation_status": reconciliation["clinical_validation_status"],
            }
        )

    state["assertions"] = assertions
    state["status"] = "assertion_detected"
    return state


def persist_assertion_result(state: AssertionState) -> AssertionState:
    state["status"] = "completed"
    return state


def build_categorization_graph():
    graph = StateGraph(CategoryState)
    graph.add_node("categorize", categorize)
    graph.add_node("persist_category_result", persist_category_result)
    graph.set_entry_point("categorize")
    graph.add_edge("categorize", "persist_category_result")
    graph.add_edge("persist_category_result", END)
    return graph.compile()


def build_concepts_graph():
    graph = StateGraph(ConceptState)
    graph.add_node("normalize", normalize_segments)
    graph.add_node("concepts", concepts)
    graph.add_node("persist_concept_candidates", persist_concept_candidates)
    graph.set_entry_point("normalize")
    graph.add_edge("normalize", "concepts")
    graph.add_edge("concepts", "persist_concept_candidates")
    graph.add_edge("persist_concept_candidates", END)
    return graph.compile()


def build_assertion_graph():
    graph = StateGraph(AssertionState)
    graph.add_node("assertion_detection", assertion_detection)
    graph.add_node("persist_assertion_result", persist_assertion_result)
    graph.set_entry_point("assertion_detection")
    graph.add_edge("assertion_detection", "persist_assertion_result")
    graph.add_edge("persist_assertion_result", END)
    return graph.compile()


categorization_graph = build_categorization_graph()
concepts_graph = build_concepts_graph()
assertion_graph = build_assertion_graph()


def run_categorization(chunks: list[dict[str, Any]], prompt_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    return dict(categorization_graph.invoke({"chunks": chunks, "prompt_overrides": prompt_overrides or {}}))


def run_concepts(chunks: list[dict[str, Any]], prompt_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    return dict(concepts_graph.invoke({"chunks": chunks, "prompt_overrides": prompt_overrides or {}}))


def run_assertions(concept_candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(assertion_graph.invoke({"concept_candidates": concept_candidates}))
