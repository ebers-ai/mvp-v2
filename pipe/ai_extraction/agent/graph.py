from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict

from langgraph.graph import END, StateGraph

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
    status: str


class ConceptState(TypedDict, total=False):
    chunks: list[dict[str, Any]]
    concept_candidates: list[dict[str, Any]]
    status: str


class AssertionState(TypedDict, total=False):
    concept_candidates: list[dict[str, Any]]
    assertions: list[dict[str, Any]]
    status: str


def categorize(state: CategoryState) -> CategoryState:
    categories: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        result = infer_clinical_category.invoke({"text": str(chunk.get("normalized") or chunk.get("anon") or "")})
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
        normalization = expand_medical_terms.invoke({"text": text})
        category_result = infer_clinical_category.invoke({"text": normalization.get("normalized_text") or text})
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

        raw_terms = intl_clinical_terms.invoke({"text": normalized_text, "max_terms": 8})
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


def assertion_detection(state: AssertionState) -> AssertionState:
    assertions = []
    for candidate in state.get("concept_candidates", []):
        if not candidate.get("concept") or not candidate.get("source_span"):
            continue
        assertions.append(assertion_for_concept.invoke({"candidate": candidate}))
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


def run_categorization(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(categorization_graph.invoke({"chunks": chunks}))


def run_concepts(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(concepts_graph.invoke({"chunks": chunks}))


def run_assertions(concept_candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(assertion_graph.invoke({"concept_candidates": concept_candidates}))
