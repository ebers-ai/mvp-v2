from __future__ import annotations

import os
from typing import Any

from pipe.contracts.artifacts import artifacts_by_schema, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "fhir_upsert_service"


def publish(payload: dict[str, Any]) -> dict[str, Any]:
    refs = artifacts_by_schema(payload)
    validation_ref = refs.get("FhirValidationResult")
    candidate_ref = refs.get("FhirTransactionCandidate")
    reconciliation_ref = refs.get("ReconciliationResult")
    if not validation_ref or not candidate_ref:
        raise ValueError("FhirValidationResult and FhirTransactionCandidate artifacts are required")
    validation = load_artifact(validation_ref)
    candidate = load_artifact(candidate_ref)
    reconciliation = load_artifact(reconciliation_ref) if reconciliation_ref else {"decisions": []}
    blocked_reasons: list[str] = []
    if not validation.get("valid"):
        blocked_reasons.append("fhir_validation_failed")
    if any(item.get("decision") == "revisaoHumana" for item in reconciliation.get("decisions", [])):
        blocked_reasons.append("human_review_pending")
    fhir_store_url = os.getenv("FHIR_STORE_URL", "").strip()
    if not fhir_store_url:
        blocked_reasons.append("missing_fhir_store_url")

    published = False
    response_summary: dict[str, Any] = {}
    if not blocked_reasons:
        try:
            import httpx

            response = httpx.post(fhir_store_url, json=candidate.get("bundle_candidate"), timeout=30)
            response_summary = {"status_code": response.status_code, "text": response.text[:500]}
            published = 200 <= response.status_code < 300
            if not published:
                blocked_reasons.append("fhir_store_rejected_transaction")
        except Exception as exc:
            blocked_reasons.append("fhir_store_request_failed")
            response_summary = {"error": str(exc)}

    run_id = payload["run_id"]
    document_id = payload["document_id"]
    correlation_id = payload["correlation_id"]
    result = {
        "schemaVersion": "1.0.0",
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "service": SERVICE,
        "status": "completed" if published else "blocked",
        "published": published,
        "receipt": {
            "fhir_store_url_configured": bool(fhir_store_url),
            "blocked_reasons": blocked_reasons,
            "response": response_summary,
        },
        "created_at": utc_now(),
    }
    validate_payload("fhir_publication_receipt", result)
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="FhirPublicationReceipt",
        filename="fhir_publication_receipt.v1.json",
        payload=result,
    )
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status=result["status"],
        summary={"published": published, "blocked_reasons": blocked_reasons},
        input_artifacts=[ref for ref in [validation_ref, candidate_ref, reconciliation_ref] if ref],
        output_artifacts=[ref],
    )
    return {"status": result["status"], "artifact": ref}

