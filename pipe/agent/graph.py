from __future__ import annotations
from typing import Optional

from pipe.agent.state import ClinicalState
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver  # pode até deixar pra uso futuro

from pipe.agent.workflow import (
    pre_process, review_pre_process_node,
    ingest_and_segment, review_segment_node, extract_corpus,
    annotate_and_normalize, review_normalization_node,
    concept_clinical_node, review_concept_node, clinical_structuring,
    snomed_processing, review_snomed_node, fhir_envelope_builder,
)


def build_pipeline():
    G = StateGraph(ClinicalState)

    # início
    G.add_node("pre_process", pre_process)
    G.add_node("review_pre_process", review_pre_process_node)

    # resto da linha
    G.add_node("ingest_and_segment", ingest_and_segment)
    G.add_node("review_segment", review_segment_node)
    G.add_node("extract_corpus", extract_corpus)
    G.add_node("annotate_and_normalize", annotate_and_normalize)
    G.add_node("review_normalization", review_normalization_node)
    G.add_node("concept_clinical", concept_clinical_node)
    G.add_node("review_concept", review_concept_node)
    G.add_node("clinical_structuring", clinical_structuring)
    G.add_node("snomed_processing", snomed_processing)
    G.add_node("review_snomed", review_snomed_node)
    G.add_node("fhir_envelope_builder", fhir_envelope_builder)

    # edges lineares
    G.set_entry_point("pre_process")
    G.add_edge("pre_process", "review_pre_process")
    G.add_edge("review_pre_process", "ingest_and_segment")
    G.add_edge("ingest_and_segment", "review_segment")
    G.add_edge("review_segment", "extract_corpus")
    G.add_edge("extract_corpus", "annotate_and_normalize")
    G.add_edge("annotate_and_normalize", "review_normalization")
    G.add_edge("review_normalization", "concept_clinical")
    G.add_edge("concept_clinical", "review_concept")
    G.add_edge("review_concept", "clinical_structuring")
    G.add_edge("clinical_structuring", "snomed_processing")
    G.add_edge("snomed_processing", "review_snomed")
    G.add_edge("review_snomed", "fhir_envelope_builder")
    G.add_edge("fhir_envelope_builder", END)

    # ❗ sem checkpointer aqui
    return G.compile()


# você ainda pode manter isso se quiser usar em outro contexto manualmente
memory = MemorySaver()

# grafo que o FastAPI, CopilotKit e LangGraph API vão usar
agent = build_pipeline()


def normalize_session_id(s: str | None) -> str:
    s = (s or "web:anon").strip()
    return s.replace(" ", "_")[:64]
