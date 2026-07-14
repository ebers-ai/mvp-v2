from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.contracts.artifacts import first_artifact, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload
from pipe.terminology_mapper.agent.graph import run_concepts, run_snomed


SERVICE = "terminology_mapper"
app = FastAPI(title="Ebers terminology-mapper")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/concepts")
async def concepts_endpoint(req: Request):
    try:
        payload = await req.json()
        prep_ref = first_artifact(payload, schema_name="DocumentPreparationResult")
        category_ref = first_artifact(payload, schema_name="CategorySet")
        prepared = load_artifact(prep_ref)
        categories = load_artifact(category_ref)
        state = run_concepts(prepared.get("chunks", []), categories.get("categories", []))
        run_id = payload["run_id"]
        document_id = payload["document_id"]
        correlation_id = payload["correlation_id"]
        result = {
            "schemaVersion": "1.0.0",
            "run_id": run_id,
            "document_id": document_id,
            "correlation_id": correlation_id,
            "service": SERVICE,
            "status": "completed",
            "concept_candidates": state.get("concept_candidates", []),
            "confidence": 0.78,
            "created_at": utc_now(),
        }
        validate_payload("concept_candidate_set", result)
        ref = write_artifact(
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            service=SERVICE,
            schema_name="ConceptCandidateSet",
            filename="concept_candidate_set.v1.json",
            payload=result,
        )
        write_debug_snapshot(
            service=SERVICE,
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            status="completed",
            summary={"concept_candidates": len(result["concept_candidates"])},
            input_artifacts=[prep_ref, category_ref],
            output_artifacts=[ref],
        )
        return {"status": "completed", "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/snomed")
async def snomed_endpoint(req: Request):
    try:
        payload = await req.json()
        assertion_ref = first_artifact(payload, schema_name="AssertionResultSet")
        assertions = load_artifact(assertion_ref)
        state = run_snomed(assertions.get("assertions", []))
        mappings = state.get("terminology_mappings", [])
        status = "review_required" if any(item.get("requires_human_review") for item in mappings) else "completed"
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
            "terminology_mappings": mappings,
            "confidence": 0.72,
            "created_at": utc_now(),
        }
        validate_payload("terminology_mapping_result", result)
        ref = write_artifact(
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            service=SERVICE,
            schema_name="TerminologyMappingResult",
            filename="terminology_mapping_result.v1.json",
            payload=result,
        )
        write_debug_snapshot(
            service=SERVICE,
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            status=status,
            summary={"terminology_mappings": len(mappings), "requires_review": status == "review_required"},
            input_artifacts=[assertion_ref],
            output_artifacts=[ref],
        )
        return {"status": status, "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

