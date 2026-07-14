from __future__ import annotations

from typing import Any

from pipe.contracts.artifacts import first_artifact, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "fhir_transaction_factory"


def _resource_for_mapping(mapping: dict[str, Any]) -> dict[str, Any] | None:
    if mapping.get("requires_human_review") or not mapping.get("selected_snomed"):
        return None
    assertion = mapping.get("assertion_status")
    if assertion in {"absent", "possible"}:
        return None
    snomed = mapping.get("selected_snomed") or {}
    entity_id = str(mapping.get("entity_id") or "")
    return {
        "resourceType": "Observation",
        "id": entity_id or None,
        "status": "final",
        "code": {
            "coding": [
                {
                    "system": "http://snomed.info/sct",
                    "code": snomed.get("code"),
                    "display": snomed.get("display"),
                }
            ],
            "text": mapping.get("source_concept"),
        },
        "valueBoolean": True,
        "extension": [
            {
                "url": "https://ebers.local/fhir/StructureDefinition/source-span",
                "valueString": str((mapping.get("source_span") or {}).get("text") or ""),
            }
        ],
    }


def build_transaction_candidate(payload: dict[str, Any]) -> dict[str, Any]:
    terminology_ref = first_artifact(payload, schema_name="TerminologyMappingResult")
    terminology = load_artifact(terminology_ref)
    entries: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for mapping in terminology.get("terminology_mappings", []):
        resource = _resource_for_mapping(mapping)
        if resource is None:
            blocked.append(
                {
                    "entity_id": mapping.get("entity_id"),
                    "reason": mapping.get("review_reason") or "not_publishable_before_reconciliation",
                    "source_span": mapping.get("source_span"),
                }
            )
            continue
        entries.append(
            {
                "fullUrl": f"urn:uuid:{mapping.get('entity_id')}",
                "resource": resource,
                "request": {"method": "POST", "url": resource["resourceType"]},
                "source_span": mapping.get("source_span"),
                "entity_id": mapping.get("entity_id"),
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
        "status": "review_required" if blocked else "completed",
        "bundle_candidate": {
            "resourceType": "Bundle",
            "type": "transaction",
            "entry": entries,
            "blocked_entities": blocked,
        },
        "provenance_draft": {
            "resourceType": "Provenance",
            "target": [{"reference": entry["fullUrl"]} for entry in entries],
            "entity": [{"role": "source", "what": {"identifier": {"value": document_id}}}],
        },
        "created_at": utc_now(),
    }
    validate_payload("fhir_transaction_candidate", result)
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="FhirTransactionCandidate",
        filename="fhir_transaction_candidate.v1.json",
        payload=result,
    )
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status=result["status"],
        summary={"entries": len(entries), "blocked_entities": len(blocked)},
        input_artifacts=[terminology_ref],
        output_artifacts=[ref],
    )
    return {"status": result["status"], "artifact": ref}

