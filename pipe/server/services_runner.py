from __future__ import annotations

import importlib
import json
import os
import uuid
from pathlib import Path
from typing import Any
from urllib import request as urllib_request

from fastapi.testclient import TestClient

from pipe.contracts.artifacts import artifact_root, load_artifact, sha256_bytes, utc_now
from pipe.contracts.validation import validate_payload


SCHEMA_VERSION = "1.0.0"

SCHEMA_CONTRACTS = {
    "IngestionResult": "ingestion_result",
    "DocumentPreparationResult": "document_preparation_result",
    "CategorySet": "category_set",
    "ConceptCandidateSet": "concept_candidate_set",
    "AssertionResultSet": "assertion_result_set",
    "TerminologyMappingResult": "terminology_mapping_result",
    "FhirTransactionCandidate": "fhir_transaction_candidate",
    "ReconciliationResult": "reconciliation_result",
    "GroundingValidationResult": "grounding_validation_result",
    "FhirValidationResult": "fhir_validation_result",
    "FhirPublicationReceipt": "fhir_publication_receipt",
}

SERVICE_MODULES = {
    "ingestion_api": "pipe.ingestion_api.server.webapp",
    "document_preparation": "pipe.document_preparation.server.webapp",
    "ai_extraction": "pipe.ai_extraction.server.webapp",
    "terminology_mapper": "pipe.terminology_mapper.server.webapp",
    "fhir_transaction_factory": "pipe.fhir_transaction_factory.server.webapp",
    "entity_reconciliation": "pipe.entity_reconciliation.server.webapp",
    "grounding_validator": "pipe.grounding_validator.server.webapp",
    "ig_profile_validator": "pipe.ig_profile_validator.server.webapp",
    "fhir_upsert_service": "pipe.fhir_upsert_service.server.webapp",
}

STAGES = [
    {
        "stage": "ingestion_api",
        "service": "ingestion_api",
        "path": "/documents",
        "outputs": ["IngestionResult"],
        "inputs": [],
    },
    {
        "stage": "document_preparation",
        "service": "document_preparation",
        "path": "/prepare",
        "outputs": ["DocumentPreparationResult"],
        "inputs": ["IngestionResult"],
    },
    {
        "stage": "ai_extraction_concepts",
        "service": "ai_extraction",
        "path": "/concepts",
        "outputs": ["ConceptCandidateSet"],
        "inputs": ["DocumentPreparationResult"],
    },
    {
        "stage": "ai_extraction_assertions",
        "service": "ai_extraction",
        "path": "/assertions",
        "outputs": ["AssertionResultSet"],
        "inputs": ["ConceptCandidateSet"],
    },
    {
        "stage": "terminology_mapper_snomed",
        "service": "terminology_mapper",
        "path": "/snomed",
        "outputs": ["TerminologyMappingResult"],
        "inputs": ["AssertionResultSet"],
    },
    {
        "stage": "fhir_transaction_factory",
        "service": "fhir_transaction_factory",
        "path": "/transactions",
        "outputs": ["FhirTransactionCandidate"],
        "inputs": ["TerminologyMappingResult"],
    },
    {
        "stage": "entity_reconciliation",
        "service": "entity_reconciliation",
        "path": "/reconcile",
        "outputs": ["ReconciliationResult"],
        "inputs": ["FhirTransactionCandidate"],
    },
    {
        "stage": "grounding_validator",
        "service": "grounding_validator",
        "path": "/validate",
        "outputs": ["GroundingValidationResult"],
        "inputs": ["FhirTransactionCandidate", "DocumentPreparationResult"],
    },
    {
        "stage": "ig_profile_validator",
        "service": "ig_profile_validator",
        "path": "/validate",
        "outputs": ["FhirValidationResult"],
        "inputs": ["FhirTransactionCandidate", "ReconciliationResult", "GroundingValidationResult"],
    },
    {
        "stage": "fhir_upsert_service",
        "service": "fhir_upsert_service",
        "path": "/upsert",
        "outputs": ["FhirPublicationReceipt"],
        "inputs": ["FhirValidationResult", "FhirTransactionCandidate", "ReconciliationResult"],
    },
]


def _uuid_for(prefix: str, value: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"ebers:{prefix}:{value}"))


def _state_path(run_id: str) -> Path:
    path = artifact_root() / str(run_id) / "runner" / "pipeline_run_state.v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load_state(run_id: str) -> dict[str, Any] | None:
    path = _state_path(run_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _save_state(state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now()
    _state_path(state["run_id"]).write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _stage_records(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["stage"]: item for item in state.get("stages", [])}


def _artifact_is_valid(ref: dict[str, Any]) -> bool:
    try:
        payload = load_artifact(ref)
        contract_name = SCHEMA_CONTRACTS.get(str(ref.get("schema_name") or ""))
        if contract_name:
            validate_payload(contract_name, payload)
        return True
    except Exception:
        return False


def _completed_checkpoint_is_valid(record: dict[str, Any] | None, outputs: list[str]) -> bool:
    if not record or record.get("status") not in {"completed", "review_required"}:
        return False
    refs = record.get("output_artifacts") or []
    by_schema = {ref.get("schema_name"): ref for ref in refs}
    for schema_name in outputs:
        ref = by_schema.get(schema_name)
        if not ref or not _artifact_is_valid(ref):
            return False
    return True


def _external_url_for(service: str) -> str:
    env_name = f"PIPE_SERVICE_{service.upper()}_URL"
    return os.getenv(env_name, "").rstrip("/")


def _post_external(url: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib_request.Request(
        f"{url}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib_request.urlopen(req, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_local(service: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    module = importlib.import_module(SERVICE_MODULES[service])
    response = TestClient(module.app).post(path, json=payload)
    if response.status_code >= 400:
        raise RuntimeError(f"{service}{path} failed: {response.status_code} {response.text}")
    return response.json()


def _call_service(service: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = _external_url_for(service)
    if url:
        return _post_external(url, path, payload)
    return _post_local(service, path, payload)


def _new_state(*, run_id: str, document_id: str, correlation_id: str, session_id: str, text: str, user_id: str | None) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "session_id": session_id,
        "user_id": user_id,
        "mode": "services",
        "status": "pending",
        "input_preview": text.strip().splitlines()[0][:80] if text.strip() else "",
        "text_sha256": sha256_bytes(text.encode("utf-8")),
        "artifacts": {},
        "stages": [],
        "updated_at": utc_now(),
    }


def run_services_pipeline(*, text: str, session_id: str, user_id: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    if not text.strip():
        raise ValueError("Texto clínico vazio")
    stable = f"{session_id}:{sha256_bytes(text.encode('utf-8'))}"
    run_id = run_id or _uuid_for("run", stable)
    document_id = _uuid_for("document", sha256_bytes(text.encode("utf-8")))
    correlation_id = _uuid_for("correlation", run_id)
    state = _load_state(run_id) or _new_state(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        session_id=session_id,
        text=text,
        user_id=user_id,
    )
    records = _stage_records(state)
    artifacts = dict(state.get("artifacts") or {})
    state["status"] = "running"
    _save_state(state)

    for spec in STAGES:
        stage = spec["stage"]
        record = records.get(stage)
        if _completed_checkpoint_is_valid(record, spec["outputs"]):
            for ref in record.get("output_artifacts") or []:
                artifacts[ref["schema_name"]] = ref
            continue

        input_refs = [artifacts[name] for name in spec["inputs"] if name in artifacts]
        missing = [name for name in spec["inputs"] if name not in artifacts]
        if missing:
            raise RuntimeError(f"Stage {stage} missing input artifacts: {', '.join(missing)}")

        attempts = int((record or {}).get("attempts") or 0) + 1
        current = {
            "stage": stage,
            "status": "running",
            "attempts": attempts,
            "input_artifacts": input_refs,
            "output_artifacts": [],
            "started_at": utc_now(),
            "finished_at": None,
            "error_code": None,
            "error_message": None,
        }
        records[stage] = current
        state["stages"] = list(records.values())
        state["artifacts"] = artifacts
        _save_state(state)

        try:
            if stage == "ingestion_api":
                request_payload = {
                    "run_id": run_id,
                    "document_id": document_id,
                    "correlation_id": correlation_id,
                    "text": text,
                    "source": "backend_runner",
                }
            else:
                request_payload = {
                    "run_id": run_id,
                    "document_id": document_id,
                    "correlation_id": correlation_id,
                    "stage": stage,
                    "input_artifacts": input_refs,
                    "metadata": {"session_id": session_id, "user_id": user_id},
                }
            response = _call_service(spec["service"], spec["path"], request_payload)
            output_ref = response.get("artifact")
            if not output_ref:
                raise RuntimeError(f"Stage {stage} did not return artifact")
            if not _artifact_is_valid(output_ref):
                raise RuntimeError(f"Stage {stage} returned invalid artifact")
            artifacts[output_ref["schema_name"]] = output_ref
            result_status = str(response.get("status") or "completed")
            current["status"] = "review_required" if result_status == "review_required" else "completed"
            current["result_status"] = result_status
            current["output_artifacts"] = [output_ref]
            current["finished_at"] = utc_now()
            records[stage] = current
            state["stages"] = list(records.values())
            state["artifacts"] = artifacts
            _save_state(state)
        except Exception as exc:
            current["status"] = "failed"
            current["finished_at"] = utc_now()
            current["error_code"] = exc.__class__.__name__
            current["error_message"] = str(exc)[:500]
            records[stage] = current
            state["status"] = "failed"
            state["stages"] = list(records.values())
            state["artifacts"] = artifacts
            _save_state(state)
            raise

    state["status"] = "completed"
    state["stages"] = list(records.values())
    state["artifacts"] = artifacts
    _save_state(state)
    return state
