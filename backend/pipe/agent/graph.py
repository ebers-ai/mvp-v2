from __future__ import annotations
from pipe.agent.state import ClinicalState
from langgraph.graph import StateGraph, END

from pipe.agent.workflow import (
    pre_process, review_pre_process_node,
    ingest_and_segment, review_segment_node,
    annotate_and_normalize, review_normalization_node,
    concept_clinical_node, review_concept_node,
    snomed_processing, review_snomed_node,
)

def build_pipeline():
    G = StateGraph(ClinicalState)

    # início
    G.add_node("pre_process", pre_process)
    G.add_node("review_pre_process", review_pre_process_node)

    # resto da linha
    G.add_node("ingest_and_segment", ingest_and_segment)
    G.add_node("review_segment", review_segment_node)
    G.add_node("annotate_and_normalize", annotate_and_normalize)
    G.add_node("review_normalization", review_normalization_node)
    G.add_node("concept_clinical", concept_clinical_node)
    G.add_node("review_concept", review_concept_node)
    G.add_node("snomed_processing", snomed_processing)
    G.add_node("review_snomed", review_snomed_node)

    # edges lineares
    G.set_entry_point("pre_process")
    G.add_edge("pre_process", "review_pre_process")
    G.add_edge("review_pre_process", "ingest_and_segment")
    G.add_edge("ingest_and_segment", "review_segment")
    G.add_edge("review_segment", "annotate_and_normalize")
    G.add_edge("annotate_and_normalize", "review_normalization")
    G.add_edge("review_normalization", "concept_clinical")
    G.add_edge("concept_clinical", "review_concept")
    G.add_edge("review_concept", "snomed_processing")
    G.add_edge("snomed_processing", "review_snomed")
    G.add_edge("review_snomed", END)

    return G.compile()

agent = build_pipeline()

def normalize_session_id(s: str) -> str:
    return (s or "web:anon").replace(" ", "_")[:64]