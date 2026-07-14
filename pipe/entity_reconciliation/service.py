from __future__ import annotations

from collections import defaultdict
from typing import Any

from pipe.contracts.artifacts import first_artifact, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "entity_reconciliation"
VALID_DECISIONS = {
    "criarRecurso",
    "atualizarRecurso",
    "encerrarRecurso",
    "criarNovoEpisodio",
    "manterComoEvidencia",
    "naoPublicar",
    "revisaoHumana",
}


def reconcile(payload: dict[str, Any]) -> dict[str, Any]:
    candidate_ref = first_artifact(payload, schema_name="FhirTransactionCandidate")
    candidate = load_artifact(candidate_ref)
    bundle = candidate.get("bundle_candidate") or {}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in bundle.get("entry", []):
        resource = entry.get("resource") or {}
        key = str(((resource.get("code") or {}).get("text")) or entry.get("entity_id") or "")
        groups[key].append(entry)
    decisions: list[dict[str, Any]] = []
    for key, entries in groups.items():
        decision = "criarRecurso" if len(entries) == 1 else "criarNovoEpisodio"
        decisions.append({"entity_key": key, "decision": decision, "entries": entries})
    for blocked in bundle.get("blocked_entities", []):
        decisions.append({"entity_id": blocked.get("entity_id"), "decision": "revisaoHumana", "reason": blocked.get("reason")})
    status = "review_required" if any(item.get("decision") == "revisaoHumana" for item in decisions) else "completed"
    run_id = payload["run_id"]
    document_id = payload["document_id"]
    correlation_id = payload["correlation_id"]
    result = {
        "schemaVersion": "1.0.0",
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "service": SERVICE,
        "status": status,
        "decisions": decisions,
        "created_at": utc_now(),
    }
    validate_payload("reconciliation_result", result)
    ref = write_artifact(
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        service=SERVICE,
        schema_name="ReconciliationResult",
        filename="reconciliation_result.v1.json",
        payload=result,
    )
    write_debug_snapshot(
        service=SERVICE,
        run_id=run_id,
        document_id=document_id,
        correlation_id=correlation_id,
        status=status,
        summary={"decisions": len(decisions), "patient_context_owner": SERVICE},
        input_artifacts=[candidate_ref],
        output_artifacts=[ref],
    )
    return {"status": status, "artifact": ref}

