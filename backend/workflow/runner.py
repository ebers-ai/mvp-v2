from __future__ import annotations

import importlib
import json
import os
import threading
import uuid
from typing import Any
from urllib import request as urllib_request

from django.db import close_old_connections
from django.db import transaction
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from fastapi.testclient import TestClient

from pipe.contracts.artifacts import load_artifact, sha256_bytes, utc_now, write_artifact
from pipe.contracts.validation import validate_payload

from .models import ArtifactReference, PipelineRun, PipelineStageExecution, PromptTemplate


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

ARTIFACT_FILENAMES = {
    "IngestionResult": "raw_document.v1.json",
    "DocumentPreparationResult": "result.v1.json",
    "CategorySet": "category_set.v1.json",
    "ConceptCandidateSet": "concept_candidate_set.v1.json",
    "AssertionResultSet": "assertion_result_set.v1.json",
    "TerminologyMappingResult": "terminology_mapping_result.v1.json",
    "FhirTransactionCandidate": "fhir_transaction_candidate.v1.json",
    "ReconciliationResult": "reconciliation_result.v1.json",
    "GroundingValidationResult": "grounding_validation_result.v1.json",
    "FhirValidationResult": "fhir_validation_result.v1.json",
    "FhirPublicationReceipt": "fhir_publication_receipt.v1.json",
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

PIPELINE_STAGES = [
    {"stage": "ingestion_api", "service": "ingestion_api", "path": "/documents", "outputs": ["IngestionResult"], "inputs": []},
    {"stage": "document_preparation", "service": "document_preparation", "path": "/prepare", "outputs": ["DocumentPreparationResult"], "inputs": ["IngestionResult"]},
    {"stage": "ai_extraction_concepts", "service": "ai_extraction", "path": "/concepts", "outputs": ["ConceptCandidateSet"], "inputs": ["DocumentPreparationResult"]},
    {"stage": "ai_extraction_assertions", "service": "ai_extraction", "path": "/assertions", "outputs": ["AssertionResultSet"], "inputs": ["ConceptCandidateSet"]},
    {"stage": "terminology_mapper_snomed", "service": "terminology_mapper", "path": "/snomed", "outputs": ["TerminologyMappingResult"], "inputs": ["AssertionResultSet"]},
    {"stage": "fhir_transaction_factory", "service": "fhir_transaction_factory", "path": "/transactions", "outputs": ["FhirTransactionCandidate"], "inputs": ["TerminologyMappingResult"]},
    {"stage": "entity_reconciliation", "service": "entity_reconciliation", "path": "/reconcile", "outputs": ["ReconciliationResult"], "inputs": ["FhirTransactionCandidate"]},
    {"stage": "grounding_validator", "service": "grounding_validator", "path": "/validate", "outputs": ["GroundingValidationResult"], "inputs": ["FhirTransactionCandidate", "DocumentPreparationResult"]},
    {"stage": "ig_profile_validator", "service": "ig_profile_validator", "path": "/validate", "outputs": ["FhirValidationResult"], "inputs": ["FhirTransactionCandidate", "ReconciliationResult", "GroundingValidationResult"]},
    {"stage": "fhir_upsert_service", "service": "fhir_upsert_service", "path": "/upsert", "outputs": ["FhirPublicationReceipt"], "inputs": ["FhirValidationResult", "FhirTransactionCandidate", "ReconciliationResult"]},
]


def _uuid_for(prefix: str, value: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"ebers:{prefix}:{value}")


def _external_url_for(service: str) -> str:
    return os.getenv(f"PIPE_SERVICE_{service.upper()}_URL", "").rstrip("/")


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


def call_service(service: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = _external_url_for(service)
    if url:
        return _post_external(url, path, payload)

    module = importlib.import_module(SERVICE_MODULES[service])
    response = TestClient(module.app).post(path, json=payload)
    if response.status_code >= 400:
        raise RuntimeError(f"{service}{path} failed: {response.status_code} {response.text}")
    return response.json()


def _prompt_overrides_for_service(service: str) -> dict[str, str]:
    overrides: dict[str, str] = {}
    templates = PromptTemplate.objects.filter(service=service).select_related("active_version")
    for template in templates:
        content = template.active_version.content if template.active_version_id and template.active_version else ""
        if content:
            overrides[template.key] = content
    return overrides


def _artifact_is_valid(ref: dict[str, Any]) -> bool:
    try:
        payload = load_artifact(ref)
        contract = SCHEMA_CONTRACTS.get(str(ref.get("schema_name") or ""))
        if contract:
            validate_payload(contract, payload)
        return True
    except Exception:
        return False


def _artifact_rows_by_schema(run: PipelineRun) -> dict[str, ArtifactReference]:
    return {artifact.schema_name: artifact for artifact in run.artifacts.all()}


def _refs_by_schema(run: PipelineRun) -> dict[str, dict[str, Any]]:
    return {name: artifact.as_reference() for name, artifact in _artifact_rows_by_schema(run).items()}


def _checkpoint_valid(stage: PipelineStageExecution | None, outputs: list[str]) -> bool:
    if stage is None or stage.status not in {"completed", "review_required"}:
        return False
    refs = stage.output_artifacts or []
    by_schema = {ref.get("schema_name"): ref for ref in refs}
    for schema_name in outputs:
        ref = by_schema.get(schema_name)
        if not ref or not _artifact_is_valid(ref):
            return False
    return True


def _save_artifact(run: PipelineRun, stage: PipelineStageExecution, ref: dict[str, Any]) -> None:
    created_at = parse_datetime(str(ref.get("created_at") or "")) or timezone.now()
    ArtifactReference.objects.update_or_create(
        run=run,
        schema_name=ref["schema_name"],
        defaults={
            "stage": stage,
            "schema_version": ref.get("schema_version", "1.0.0"),
            "uri": ref["uri"],
            "sha256": ref["sha256"],
            "document_id": ref["document_id"],
            "correlation_id": ref["correlation_id"],
            "created_at": created_at,
        },
    )


def _stage_spec_for_schema(schema_name: str) -> dict[str, Any]:
    for spec in PIPELINE_STAGES:
        if schema_name in spec["outputs"]:
            return spec
    raise ValueError(f"Schema sem stage produtor: {schema_name}")


def _pipeline_index_for_stage(stage_name: str) -> int:
    for index, spec in enumerate(PIPELINE_STAGES):
        if spec["stage"] == stage_name:
            return index
    raise ValueError(f"Stage desconhecido: {stage_name}")


def _human_filename(schema_name: str) -> str:
    base = ARTIFACT_FILENAMES.get(schema_name, f"{schema_name}.v1.json")
    stem = base[:-5] if base.endswith(".json") else base
    stamp = timezone.now().strftime("%Y%m%dT%H%M%S%fZ")
    return f"{stem}.human.{stamp}.json"


_MISSING = object()


def _diff_value(value: Any) -> Any:
    if value is _MISSING:
        return None
    return value


def _field_diffs(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    current_path = path or "/"
    if isinstance(before, dict) and isinstance(after, dict):
        diffs: list[dict[str, Any]] = []
        keys = sorted(set(before) | set(after))
        for key in keys:
            if key == "created_at":
                continue
            diffs.extend(_field_diffs(before.get(key, _MISSING), after.get(key, _MISSING), f"{current_path.rstrip('/')}/{key}"))
        return diffs
    if isinstance(before, list) and isinstance(after, list):
        diffs = []
        for index in range(max(len(before), len(after))):
            left = before[index] if index < len(before) else _MISSING
            right = after[index] if index < len(after) else _MISSING
            diffs.extend(_field_diffs(left, right, f"{current_path.rstrip('/')}/{index}"))
        return diffs
    if before == after:
        return []
    return [
        {
            "path": current_path,
            "before": _diff_value(before),
            "after": _diff_value(after),
            "before_missing": before is _MISSING,
            "after_missing": after is _MISSING,
        }
    ]


def _status_from_payload(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "completed")
    if status == "failed":
        return "failed"
    if status == "review_required":
        return "review_required"
    return "completed"


def load_run_artifact(run: PipelineRun, schema_name: str) -> tuple[ArtifactReference, dict[str, Any]]:
    artifact = ArtifactReference.objects.get(run=run, schema_name=schema_name)
    return artifact, load_artifact(artifact.as_reference())


def text_for_resume(run: PipelineRun) -> str:
    try:
        _, ingestion = load_run_artifact(run, "IngestionResult")
    except ArtifactReference.DoesNotExist as exc:
        raise ValueError("Não há IngestionResult para retomar este run") from exc
    text = str((ingestion.get("raw_document") or {}).get("text") or "").strip()
    if not text:
        raise ValueError("O texto original não está disponível no IngestionResult")
    if sha256_bytes(text.encode("utf-8")) != run.text_sha256:
        raise ValueError("O IngestionResult foi alterado e não corresponde ao hash original do run")
    return text


def save_human_corrected_artifact(
    *,
    run: PipelineRun,
    schema_name: str,
    payload: dict[str, Any],
    edited_by: str = "human",
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("payload deve ser um objeto JSON")

    spec = _stage_spec_for_schema(schema_name)
    stage = PipelineStageExecution.objects.get(run=run, stage=spec["stage"])
    previous_ref = ArtifactReference.objects.get(run=run, schema_name=schema_name).as_reference()
    previous_payload = load_artifact(previous_ref)

    corrected = dict(payload)
    corrected["schemaVersion"] = "1.0.0"
    corrected["run_id"] = str(run.run_id)
    corrected["document_id"] = str(run.document_id)
    corrected["correlation_id"] = str(run.correlation_id)
    corrected["service"] = spec["service"]
    corrected["created_at"] = utc_now()

    result_status = _status_from_payload(corrected)
    corrected["status"] = result_status

    contract = SCHEMA_CONTRACTS.get(schema_name)
    if contract:
        validate_payload(contract, corrected)

    ref = write_artifact(
        run_id=str(run.run_id),
        document_id=str(run.document_id),
        correlation_id=str(run.correlation_id),
        service=spec["service"],
        schema_name=schema_name,
        filename=_human_filename(schema_name),
        payload=corrected,
    )

    with transaction.atomic():
        _save_artifact(run, stage, ref)
        stage.status = "review_required" if result_status == "review_required" else result_status
        stage.result_status = result_status
        stage.output_artifacts = [ref]
        stage.error_code = ""
        stage.error_message = ""
        stage.finished_at = timezone.now()
        stage.save()

        edited_index = _pipeline_index_for_stage(spec["stage"])
        downstream_outputs: list[str] = []
        for downstream in PIPELINE_STAGES[edited_index + 1 :]:
            downstream_outputs.extend(downstream["outputs"])
            PipelineStageExecution.objects.filter(run=run, stage=downstream["stage"]).update(
                status="pending",
                input_artifacts=[],
                output_artifacts=[],
                result_status="",
                error_code="",
                error_message="",
                started_at=None,
                finished_at=None,
            )
        ArtifactReference.objects.filter(run=run, schema_name__in=downstream_outputs).delete()

        metadata = dict(run.metadata or {})
        reviews = list(metadata.get("human_reviews") or [])
        reviews.append(
            {
                "schema_name": schema_name,
                "stage": spec["stage"],
                "edited_by": edited_by or "human",
                "previous_sha256": previous_ref.get("sha256"),
                "new_sha256": ref["sha256"],
                "created_at": ref["created_at"],
                "field_diffs": _field_diffs(previous_payload, corrected),
            }
        )
        metadata["human_reviews"] = reviews
        run.metadata = metadata
        run.status = "review_required" if stage.status == "review_required" else "pending"
        run.error_code = ""
        run.error_message = ""
        run.save(update_fields=["metadata", "status", "error_code", "error_message", "updated_at"])

    return ref


def ensure_stage_rows(run: PipelineRun) -> None:
    for spec in PIPELINE_STAGES:
        PipelineStageExecution.objects.get_or_create(
            run=run,
            stage=spec["stage"],
            defaults={
                "service": spec["service"],
                "endpoint": spec["path"],
                "status": "pending",
            },
        )


def get_or_create_run(*, text: str, session_id: str, user_id: str | None = None, run_id: str | None = None) -> PipelineRun:
    text_sha = sha256_bytes(text.encode("utf-8"))
    stable = f"{session_id}:{text_sha}"
    resolved_run_id = uuid.UUID(str(run_id)) if run_id else _uuid_for("django-run", stable)
    document_id = _uuid_for("document", text_sha)
    correlation_id = _uuid_for("correlation", str(resolved_run_id))
    run, created = PipelineRun.objects.get_or_create(
        run_id=resolved_run_id,
        defaults={
            "document_id": document_id,
            "correlation_id": correlation_id,
            "session_id": session_id,
            "user_external_id": user_id or "",
            "input_preview": text.strip().splitlines()[0][:160] if text.strip() else "",
            "text_sha256": text_sha,
            "mode": "services",
            "status": "pending",
            "metadata": {},
        },
    )
    if not created and run.text_sha256 != text_sha:
        raise ValueError("run_id já existe com texto diferente")
    ensure_stage_rows(run)
    return run


def run_pipeline(*, text: str, session_id: str, user_id: str | None = None, run_id: str | None = None) -> PipelineRun:
    if not text.strip():
        raise ValueError("Texto clínico vazio")

    run = get_or_create_run(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
    run.status = "running"
    run.error_code = ""
    run.error_message = ""
    run.save(update_fields=["status", "error_code", "error_message", "updated_at"])

    stages_by_name = {stage.stage: stage for stage in run.stages.all()}

    try:
        for spec in PIPELINE_STAGES:
            stage = stages_by_name.get(spec["stage"])
            if _checkpoint_valid(stage, spec["outputs"]):
                continue

            artifact_refs = _refs_by_schema(run)
            input_refs = [artifact_refs[name] for name in spec["inputs"] if name in artifact_refs]
            missing = [name for name in spec["inputs"] if name not in artifact_refs]
            if missing:
                raise RuntimeError(f"Stage {spec['stage']} missing input artifacts: {', '.join(missing)}")

            with transaction.atomic():
                stage, _ = PipelineStageExecution.objects.select_for_update().get_or_create(
                    run=run,
                    stage=spec["stage"],
                    defaults={"service": spec["service"], "endpoint": spec["path"]},
                )
                stage.service = spec["service"]
                stage.endpoint = spec["path"]
                stage.status = "running"
                stage.attempts += 1
                stage.input_artifacts = input_refs
                stage.output_artifacts = []
                stage.error_code = ""
                stage.error_message = ""
                stage.started_at = timezone.now()
                stage.finished_at = None
                stage.save()

            if spec["stage"] == "ingestion_api":
                request_payload = {
                    "run_id": str(run.run_id),
                    "document_id": str(run.document_id),
                    "correlation_id": str(run.correlation_id),
                    "text": text,
                    "source": "django_workflow",
                }
            else:
                request_payload = {
                    "run_id": str(run.run_id),
                    "document_id": str(run.document_id),
                    "correlation_id": str(run.correlation_id),
                    "stage": spec["stage"],
                    "input_artifacts": input_refs,
                    "metadata": {"session_id": session_id, "user_id": user_id},
                }

            prompt_overrides = _prompt_overrides_for_service(spec["service"])
            if prompt_overrides:
                request_payload["prompt_overrides"] = prompt_overrides

            response = call_service(spec["service"], spec["path"], request_payload)
            output_ref = response.get("artifact")
            if not output_ref:
                raise RuntimeError(f"Stage {spec['stage']} did not return artifact")
            if not _artifact_is_valid(output_ref):
                raise RuntimeError(f"Stage {spec['stage']} returned invalid artifact")

            result_status = str(response.get("status") or "completed")
            stage.status = "review_required" if result_status == "review_required" else "completed"
            stage.result_status = result_status
            stage.output_artifacts = [output_ref]
            stage.finished_at = timezone.now()
            stage.save()
            _save_artifact(run, stage, output_ref)
            stages_by_name[stage.stage] = stage

    except Exception as exc:
        run.status = "failed"
        run.error_code = exc.__class__.__name__
        run.error_message = str(exc)[:1000]
        run.save(update_fields=["status", "error_code", "error_message", "updated_at"])
        current_stage = locals().get("stage")
        if isinstance(current_stage, PipelineStageExecution):
            current_stage.status = "failed"
            current_stage.error_code = exc.__class__.__name__
            current_stage.error_message = str(exc)[:1000]
            current_stage.finished_at = timezone.now()
            current_stage.save()
        raise

    run.status = "completed"
    run.save(update_fields=["status", "updated_at"])
    return run


def start_pipeline_background(*, text: str, session_id: str, user_id: str | None = None, run_id: str | None = None) -> PipelineRun:
    run = get_or_create_run(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
    run.status = "running"
    run.error_code = ""
    run.error_message = ""
    run.save(update_fields=["status", "error_code", "error_message", "updated_at"])

    def _target() -> None:
        close_old_connections()
        try:
            run_pipeline(text=text, session_id=session_id, user_id=user_id, run_id=str(run.run_id))
        finally:
            close_old_connections()

    thread = threading.Thread(target=_target, name=f"workflow-run-{run.run_id}", daemon=True)
    thread.start()
    return run
