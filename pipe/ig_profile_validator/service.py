from __future__ import annotations

from typing import Any

from pipe.contracts.artifacts import artifacts_by_schema, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "ig_profile_validator"


def validate_fhir(payload: dict[str, Any]) -> dict[str, Any]:
    refs = artifacts_by_schema(payload)
    candidate_ref = refs.get("FhirTransactionCandidate")
    reconciliation_ref = refs.get("ReconciliationResult")
    grounding_ref = refs.get("GroundingValidationResult")
    if not candidate_ref:
        raise ValueError("FhirTransactionCandidate artifact is required")
    candidate = load_artifact(candidate_ref)
    reconciliation = load_artifact(reconciliation_ref) if reconciliation_ref else {"decisions": []}
    grounding = load_artifact(grounding_ref) if grounding_ref else {"valid": True}
    issues: list[dict[str, Any]] = []
    bundle = candidate.get("bundle_candidate") or {}
    if bundle.get("resourceType") != "Bundle" or bundle.get("type") != "transaction":
        issues.append({"severity": "error", "code": "bundle", "message": "Bundle transaction inválido"})
    if not grounding.get("valid", False):
        issues.append({"severity": "error", "code": "grounding", "message": "Grounding inválido"})
    if any(item.get("decision") == "revisaoHumana" for item in reconciliation.get("decisions", [])):
        issues.append({"severity": "error", "code": "review", "message": "Há revisão humana pendente"})
    for index, entry in enumerate(bundle.get("entry", [])):
        resource = entry.get("resource") or {}
        if not resource.get("resourceType"):
            issues.append({"severity": "error", "code": "resource", "message": f"entry[{index}] sem resourceType"})
        if not entry.get("request"):
            issues.append({"severity": "error", "code": "request", "message": f"entry[{index}] sem request"})
    valid = not any(issue.get("severity") == "error" for issue in issues)
    run_id = payload["run_id"]
    document_id = payload["document_id"]
    correlation_id = payload["correlation_id"]
    result = {
        "schemaVersion": "1.0.0",
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "service": SERVICE,
        "status": "completed" if valid else "blocked",
        "valid": valid,
        "issues": issues,
        "created_at": utc_now(),
    }
    validate_payload("fhir_validation_result", result)
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="FhirValidationResult",
        filename="fhir_validation_result.v1.json",
        payload=result,
    )
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status=result["status"],
        summary={"valid": valid, "issues": len(issues)},
        input_artifacts=[ref for ref in [candidate_ref, reconciliation_ref, grounding_ref] if ref],
        output_artifacts=[ref],
    )
    return {"status": result["status"], "artifact": ref}

