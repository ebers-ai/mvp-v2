#Permite o uso de anotações de tipo modernas no Python sem problemas de referência circular
from __future__ import annotations

# gerar identificadores únicos e para a tipagem de dicionários genéricos, respectivamente.
import uuid
from typing import Any

# Importa funções utilitárias e constantes internas do seu projeto. 
# Isso indica uma arquitetura orientada a contratos, onde a validação, versionamento (SCHEMA_VERSION)
# e persistência (write_artifact) são centralizados.
from pipe.contracts.artifacts import SCHEMA_VERSION, sha256_bytes, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "ingestion_api"


def ingest_document(payload: dict[str, Any]) -> dict[str, Any]:
    """recebe um payload (um dicionário) e retorna outro dicionário."""
    # Tenta extrair o texto de duas chaves possíveis: "text" ou "clinical_text_raw"
    text = str(payload.get("text") or payload.get("clinical_text_raw") or "").strip()
    if not text:
        # Se após tentar extrair e limpar o texto o resultado for vazio, a função lança um erro e interrompe a execução
        raise ValueError("Campo 'text' é obrigatório")
    
    # O código busca por IDs no payload original. 
    # Se o chamador da API não enviou um ID, o código gera um novo usando uuid.uuid4()
    run_id = str(payload.get("run_id") or uuid.uuid4()) # Identifica a execução atual do pipeline
    document_id = str(payload.get("document_id") or uuid.uuid4()) # Identificador único do documento em si
    correlation_id = str(payload.get("correlation_id") or uuid.uuid4()) # Usado para rastrear a requisição através de vários microserviços.
    raw_document = {
        "text": text,
        # ext_sha256 é uma excelente prática: cria um "hash" do texto. 
        # Que permite verificar no futuro se o texto foi adulterado ou usar o hash para evitar o reprocessamento de documentos idênticos (deduplicação)
        "text_sha256": sha256_bytes(text.encode("utf-8")),
        "source": payload.get("source"),
    }
    # "envelope" final que será passado para as próximas etapas do pipeline
    result = {
        # agrupa todos os IDs
        "schemaVersion": SCHEMA_VERSION,
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "service": SERVICE,
        # sinaliza o status
        "status": "completed",
        # Define flags de moderação (requires_human_review), que estão inativas por padrão nesta etapa.
        "requires_human_review": False,
        "review_reason": None,
        # embute o raw_document gerado acima
        "raw_document": raw_document,
        "input_artifacts": [],
        "summary": {"chars": len(text), "lines": len(text.splitlines())},
        "created_at": utc_now(),
    }
    #validate_payload: Antes de salvar, garante que o dicionário result obedece às regras estritas do contrato "ingestion_result"
    validate_payload("ingestion_result", result)
    # write_artifact: Salva fisicamente o JSON resultante em algum armazenamento (S3, disco local, banco de dados) 
    # e retorna uma referência (ref) de onde o arquivo foi salvo.
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="IngestionResult",
        filename="raw_document.v1.json",
        payload=result,
    )
    # write_debug_snapshot: Registra uma "foto" do que aconteceu nesta etapa. 
    # Isso é vital para auditoria e observabilidade. 
    # Se um documento travar três passos à frente, o desenvolvedor pode olhar este snapshot e ver exatamente como o documento saiu da ingestão.
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status="completed",
        summary=result["summary"],
        output_artifacts=[ref],
    )
    # Retorna um dicionário simples de sucesso para quem chamou a função 
    # (provavelmente um endpoint de API), 
    # devolvendo a referência (artifact) para que o sistema saiba onde buscar os dados recém-ingeridos.
    return {"accepted": True, "status": "completed", "artifact": ref}

