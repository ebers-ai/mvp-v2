from __future__ import annotations

from typing import Any

from pipe.contracts.artifacts import artifacts_by_schema, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "grounding_validator"


def _span_exists_in_chunks(span: dict[str, Any], chunks: list[dict[str, Any]]) -> bool:
    text = str(span.get("text") or "")
    if not text:
        return False
    for chunk in chunks:
        haystack = str(chunk.get("anon") or "")
        if text in haystack:
            return True
    return False


def validate_grounding(payload: dict[str, Any]) -> dict[str, Any]:
    refs = artifacts_by_schema(payload)
    candidate_ref = refs.get("FhirTransactionCandidate")
    prepared_ref = refs.get("DocumentPreparationResult")
    if not candidate_ref:
        raise ValueError("FhirTransactionCandidate artifact is required")
    candidate = load_artifact(candidate_ref)
    prepared = load_artifact(prepared_ref) if prepared_ref else {"chunks": []}
    chunks = prepared.get("chunks", [])
    findings: list[dict[str, Any]] = []
    valid = True
    for entry in (candidate.get("bundle_candidate") or {}).get("entry", []):
        span = entry.get("source_span") or {}
        ok = _span_exists_in_chunks(span, chunks)
        if not ok:
            valid = False
        findings.append(
            {
                "entity_id": entry.get("entity_id"),
                "valid": ok,
                "source_span": span,
                "reason": None if ok else "source_span_not_found_in_prepared_document",
            }
        )
    run_id = payload["run_id"]
    document_id = payload["document_id"]
    correlation_id = payload["correlation_id"]
    result = {
        "schemaVersion": "1.0.0",
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "service": SERVICE,
        "status": "completed" if valid else "review_required",
        "valid": valid,
        "findings": findings,
        "created_at": utc_now(),
    }
    validate_payload("grounding_validation_result", result)
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="GroundingValidationResult",
        filename="grounding_validation_result.v1.json",
        payload=result,
    )
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status=result["status"],
        summary={"valid": valid, "findings": len(findings)},
        input_artifacts=[ref for ref in [candidate_ref, prepared_ref] if ref],
        output_artifacts=[ref],
    )
    return {"status": result["status"], "artifact": ref}
