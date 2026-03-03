#graph.py
from __future__ import annotations
from dotenv import load_dotenv
load_dotenv()
from typing import Optional
from pipe.agent.state import ClinicalState
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver  # pode até deixar pra uso futuro

from pipe.agent.workflow import (
    preprocess,
    anonymize,
    segment, categorize,
    normalize,
    concepts, structure,
    snomed, fhir,
)


def build_pipeline():
    G = StateGraph(ClinicalState)

    # início
    G.add_node("preprocess", preprocess)
    G.add_node("anonymize", anonymize)

    # resto da linha
    G.add_node("segment", segment)
    G.add_node("categorize", categorize)
    G.add_node("normalize", normalize)
    G.add_node("concepts", concepts)
    G.add_node("structure", structure)
    G.add_node("snomed", snomed)
    G.add_node("fhir", fhir)

    # edges lineares
    G.set_entry_point("preprocess")
    G.add_edge("preprocess", "anonymize")
    G.add_edge("anonymize", "segment")
    G.add_edge("segment", "categorize") # Categoriza primeiro
    G.add_edge("categorize", "normalize") # Normaliza sabendo a categoria
    G.add_edge("normalize", "concepts") # Extrai conceitos do texto limpo
    G.add_edge("concepts", "structure")
    G.add_edge("structure", "snomed")
    G.add_edge("snomed", "fhir")
    G.add_edge("fhir", END)

    # ❗ sem checkpointer aqui
    return G.compile()


# você ainda pode manter isso se quiser usar em outro contexto manualmente
memory = MemorySaver()

# grafo que o FastAPI, CopilotKit e LangGraph API vão usar
agent = build_pipeline()


def normalize_session_id(s: str | None) -> str:
    s = (s or "web:anon").strip()
    return s.replace(" ", "_")[:64]
