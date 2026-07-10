# pipe/agent/state.py
from __future__ import annotations
from typing import Any, Dict, List, Optional
from typing_extensions import Annotated, TypedDict
from langchain_core.messages import AnyMessage


# =============================
# Merge helpers
# =============================

def _merge_messages(
    existing: List[AnyMessage] | None,
    new: List[AnyMessage] | None
) -> List[AnyMessage]:
    return (existing or []) + (new or [])

def _merge_chunks(
    existing: List[Dict[str, Any]] | None,
    new: List[Dict[str, Any]] | None
) -> List[Dict[str, Any]]:
    # Se o nodo não retornou a chave 'chunks' ou retornou None, mantenha o que existe
    if new is None:
        return existing if existing is not None else []
    
    # Se o novo for uma lista vazia, mas já tínhamos dados, 
    # ignore o 'vazio' para evitar limpeza acidental por erro de nodo
    if not new and existing:
        return existing
        
    return new

# =============================
# Estruturas auxiliares
# =============================

class Bloco(TypedDict):
    titulo_detectado: str
    linhas: List[str]
    blocos_anon: List[Bloco]
    phi_map: Dict[str, str]

# =============================
# Estado principal
# =============================

class ClinicalState(TypedDict, total=False):
    """
    Estado do pipeline clínico completo.
    Cada etapa adiciona ou transforma partes do estado.
    """

    # ===== Entrada =====
    clinical_text_raw: str
    clinical_text: str
    session_id: str

    # ===== Estruturação =====
    blocos: List[Bloco]
    blocos_raw: List[Bloco]


    # ===== Histórico de mensagens (HITL / chat) =====
    messages: Annotated[List[AnyMessage], _merge_messages]

    # ===== Unidade central do pipeline =====
    chunks: Annotated[List[Dict[str, Any]], _merge_chunks]

    """
    Estrutura esperada por chunk:

    {
        id: int,
        raw: str,
        anon: str,
        normalized: str,
        paragrafo:str
        clinical_category: str,
        concepts_text: str,
        concepts_raw: str,
        concepts_anchored: List[Dict],
        concepts_audit: List[Dict],
        clinical_entities: List[Dict],
        context_debug: Dict,
        context_metrics: Dict,
        assertion_detection: Dict,
        derivation_type: explicit_span|lexicalized_negation|lexicalized_context|span_group,
        fhir_structured: Dict,
        primary_snomed: Dict,
        snomed_audit: List[Dict],
        fhir_resource: Dict,
        status: str,
        error: Optional[str]
    }
    """

    # ===== Resultado final =====
    fhir_bundle: Dict[str, Any]

    # ===== Controle =====
    ran_pipeline: bool
    processing_metadata: Dict[str, Any]
