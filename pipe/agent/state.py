# pipe/agent/state.py
from __future__ import annotations
from typing import Any, Dict, List, Optional, Sequence
from typing_extensions import Annotated, TypedDict
from langchain_core.messages import AnyMessage, HumanMessage, AIMessage
from operator import add


def _merge_chunks(existing: List[Dict[str, Any]] | None, new: List[Dict[str, Any]] | None) -> List[Dict[str, Any]]:
    """Merge chunks, preferring new ones if provided."""
    return new if new else (existing or [])


def _merge_messages(existing: List[AnyMessage] | None, new: List[AnyMessage] | None) -> List[AnyMessage]:
    """Append new messages to existing."""
    if not new:
        return existing or []
    return (existing or []) + new


def _merge_metadata(existing: Dict[str, Any] | None, new: Dict[str, Any] | None) -> Dict[str, Any]:
    """Merge metadata dicts, new values override."""
    merged = existing or {}
    if new:
        merged.update(new)
    return merged


class ClinicalState(TypedDict, total=False):
    """
    Estado compartilhado do pipeline de processamento clínico com HITL (Human-in-the-Loop).
    Cada campo representa uma etapa específica do workflow.
    """
    
    # ===== Entrada =====
    clinical_text_raw: str
    """Texto clínico original (não processado)"""
    
    clinical_text_original: str
    """Backup do texto original antes de anonimização"""
    
    clinical_text: str
    """Texto anonimizado pronto para processar"""
    
    file_path: Optional[str]
    """Caminho do arquivo se entrada for via arquivo"""
    
    session_id: str
    """ID da sessão para rastreamento"""
    
    
    # ===== Mensagens (LangGraph tracking) =====
    messages: Annotated[List[AnyMessage], _merge_messages]
    """Histórico de mensagens (usuario/assistente) para HITL"""
    
    
    # ===== Pipeline Stage: Segmentação =====
    chunks: Annotated[List[Dict[str, Any]], _merge_chunks]
    """
    Lista de chunks segmentados com evolução através do pipeline.
    Cada dict evolui com novos campos em cada estágio:
    - id: int (identificador único)
    - raw: str (texto original)
    - anon: str (texto anonimizado) [após pre_process]
    - clinical_category: str (categoria clínica inferida) [após extract_corpus]
    - normalized: str (texto expandido) [após annotate_and_normalize]
    - concepts_text: str
    - fhir_type: str (tipo de recurso FHIR) [após clinical_structuring]
    - fhir_structured: Dict[str, Any] (metadados de estrutura clínica/FHIR)
    - postcoord: str (expressão SNOMED pós-coordenada) [após snomed_processing]
    - primary_snomed: Dict[str, str] (coding SNOMED principal)
    - fhir_resource: Dict[str, Any] (recurso FHIR pronto) [após fhir_envelope_builder]
    - status: str (segmented|classified|normalized|concepts|structured|postcoord|fhir_ready)
    - error: Optional[str] (mensagem de erro se houver)
    """
    
    normalized_chunks: List[str]
    """Cache do texto normalizado de cada chunk (para referência rápida)"""

    chunk_categories: List[str]
    """Categorias clínicas inferidas em extract_corpus"""

    fhir_resources: List[Dict[str, Any]]
    """Recursos FHIR produzidos por chunk"""

    fhir_bundle: Dict[str, Any]
    """Bundle FHIR final com resources em formato interoperável"""
    
    
    # ===== Metadata e Controle =====
    ran_pipeline: bool
    """Flag indicando se o pipeline completou com sucesso"""
    
    _route_prep: Optional[str]
    """Indicador interno de roteamento (ex.: 'end' para sair antes do pipeline)"""
    
    processing_metadata: Annotated[Dict[str, Any], _merge_metadata]
    """
    Metadados de processamento (timestamps, IDs de rastreamento, etc):
    - started_at: str (ISO timestamp)
    - completed_at: str (ISO timestamp)
    - node_timings: Dict[str, float] (tempo por nó)
    - error_log: List[str] (log de erros acumulativos)
    """
    
    anonimization_config: Dict[str, Any]
    """Configuração usada para anonimização (preservar para auditoria)"""

    hitl_stage: Optional[str]
    """
    Qual etapa HITL está ativa no momento.
    Exemplos:
      - "review_pre_process"
      - "review_segment"
      - "review_normalization"
      - "review_concept"
      - "review_snomed"
      - None (quando não tem nada pendente)
    """

    hitl_ui_schema: Dict[str, Any]
    """
    Descreve o que a UI deve renderizar para essa etapa:
    - tipo de componente (checkbox, textarea, tabela de conceitos, etc.)
    - labels dos campos
    - dados que devem ser exibidos (ex: chunks, conceitos, postcoord)
    """

    hitl_events: List[Dict[str, Any]]
    """
    Log estruturado de eventos HITL para métricas, por exemplo:
    - stage: "review_pre_process"
    - accepted: bool
    - feedback: str
    - created_at / completed_at
    - duration_seconds
    - user_id / reviewer_id
    """
