from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict

from langgraph.graph import END, StateGraph

from .tools import is_vector_search_configured, search_snomed


class TerminologyState(TypedDict, total=False):
    assertions: list[dict[str, Any]]
    terminology_mappings: list[dict[str, Any]]
    status: str


def _append_reason(reason: str | None, addition: str) -> str:
    return f"{reason};{addition}" if reason else addition


def snomed(state: TerminologyState) -> TerminologyState:
    mappings: list[dict[str, Any]] = []
    for entity in state.get("assertions", []):
        concept = str(entity.get("source_concept") or entity.get("normalized_text") or "")
        requires_review = bool(entity.get("requires_human_review"))
        reason = entity.get("review_reason")
        selected = None

        if not is_vector_search_configured():
            candidates: list[dict[str, Any]] = []
            requires_review = True
            reason = _append_reason(reason, "vector_search_disabled")
        else:
            candidates = search_snomed(concept)
            if candidates:
                top = candidates[0]
                selected = {
                    "code": str(top.get("conceptId", "")),
                    "display": top.get("term") or concept,
                    "matched_term": top.get("matched_term"),
                    "distance": top.get("distance"),
                    "match_type": "vector",
                }
            else:
                requires_review = True
                reason = _append_reason(reason, "missing_snomed_candidate")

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


def build_terminology_resolution_graph():
    graph = StateGraph(TerminologyState)
    graph.add_node("snomed", snomed)
    graph.add_node("persist_terminology_mapping", persist_terminology_mapping)
    graph.set_entry_point("snomed")
    graph.add_edge("snomed", "persist_terminology_mapping")
    graph.add_edge("persist_terminology_mapping", END)
    return graph.compile()


terminology_resolution_graph = build_terminology_resolution_graph()


def run_snomed(assertions: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(terminology_resolution_graph.invoke({"assertions": assertions}))
