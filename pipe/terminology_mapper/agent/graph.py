from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict

from langgraph.graph import END, StateGraph

from .tools import anchor_concepts_to_text, expand_medical_terms, intl_clinical_terms, search_snomed


class ConceptState(TypedDict, total=False):
    chunks: list[dict[str, Any]]
    categories: list[dict[str, Any]]
    concept_candidates: list[dict[str, Any]]
    status: str


class TerminologyState(TypedDict, total=False):
    assertions: list[dict[str, Any]]
    terminology_mappings: list[dict[str, Any]]
    status: str


def normalize(state: ConceptState) -> ConceptState:
    by_chunk = {item.get("chunk_id"): item for item in state.get("categories", [])}
    candidates: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        category = by_chunk.get(chunk.get("id"), {}).get("clinical_category", "")
        normalized = expand_medical_terms(str(chunk.get("anon") or ""))
        candidates.append(
            {
                "chunk_id": chunk.get("id"),
                "paragrafo": chunk.get("paragrafo"),
                "anon": chunk.get("anon"),
                "clinical_category": category,
                **normalized,
            }
        )
    state["concept_candidates"] = candidates
    state["status"] = "normalized"
    return state


def concepts(state: ConceptState) -> ConceptState:
    enriched: list[dict[str, Any]] = []
    for item in state.get("concept_candidates", []):
        if item.get("clinical_category") not in {"Clinical", "Diagnostics"}:
            item["concepts"] = []
            item["concepts_audit"] = []
            enriched.append(item)
            continue
        raw_terms = intl_clinical_terms(str(item.get("normalized_text") or item.get("anon") or ""), max_terms=8)
        anchored = anchor_concepts_to_text(str(item.get("normalized_text") or item.get("anon") or ""), raw_terms)
        for accepted in anchored["accepted"]:
            enriched.append({**item, **accepted})
        if not anchored["accepted"]:
            item["concepts"] = []
            item["concepts_audit"] = anchored["audit"]
            enriched.append(item)
    state["concept_candidates"] = enriched
    state["status"] = "concepts_extracted"
    return state


def persist_concept_candidates(state: ConceptState) -> ConceptState:
    state["status"] = "completed"
    return state


def snomed(state: TerminologyState) -> TerminologyState:
    mappings: list[dict[str, Any]] = []
    for entity in state.get("assertions", []):
        concept = str(entity.get("source_concept") or entity.get("normalized_text") or "")
        candidates = search_snomed(concept)
        selected = None
        requires_review = bool(entity.get("requires_human_review"))
        reason = entity.get("review_reason")
        if candidates:
            selected = {"code": str(candidates[0].get("conceptId", "")), "display": concept, "match_type": "vector"}
        else:
            requires_review = True
            reason = f"{reason};missing_snomed_candidate" if reason else "missing_snomed_candidate"
        mappings.append(
            {
                "entity_id": entity.get("entity_id"),
                "chunk_id": entity.get("chunk_id"),
                "source_concept": concept,
                "source_span": entity.get("source_span"),
                "assertion_status": entity.get("assertion_status"),
                "snomed_candidates": candidates,
                "selected_snomed": selected,
                "requires_human_review": requires_review,
                "review_reason": reason,
            }
        )
    state["terminology_mappings"] = mappings
    state["status"] = "snomed_coded"
    return state


def persist_terminology_mapping(state: TerminologyState) -> TerminologyState:
    state["status"] = "completed"
    return state


def build_concept_discovery_graph():
    graph = StateGraph(ConceptState)
    graph.add_node("normalize", normalize)
    graph.add_node("concepts", concepts)
    graph.add_node("persist_concept_candidates", persist_concept_candidates)
    graph.set_entry_point("normalize")
    graph.add_edge("normalize", "concepts")
    graph.add_edge("concepts", "persist_concept_candidates")
    graph.add_edge("persist_concept_candidates", END)
    return graph.compile()


def build_terminology_resolution_graph():
    graph = StateGraph(TerminologyState)
    graph.add_node("snomed", snomed)
    graph.add_node("persist_terminology_mapping", persist_terminology_mapping)
    graph.set_entry_point("snomed")
    graph.add_edge("snomed", "persist_terminology_mapping")
    graph.add_edge("persist_terminology_mapping", END)
    return graph.compile()


concept_discovery_graph = build_concept_discovery_graph()
terminology_resolution_graph = build_terminology_resolution_graph()


def run_concepts(chunks: list[dict[str, Any]], categories: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(concept_discovery_graph.invoke({"chunks": chunks, "categories": categories}))


def run_snomed(assertions: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(terminology_resolution_graph.invoke({"assertions": assertions}))

