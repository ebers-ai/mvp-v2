from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.ai_extraction.agent.graph import run_assertions, run_categorization, run_concepts
from pipe.contracts.artifacts import first_artifact, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload


SERVICE = "ai_extraction"
app = FastAPI(title="Ebers ai-extraction")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/categorize")
async def categorize_endpoint(req: Request):
    try:
        payload = await req.json()
        input_ref = first_artifact(payload, schema_name="DocumentPreparationResult")
        prepared = load_artifact(input_ref)
        result_state = run_categorization(prepared.get("chunks", []))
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
            "categories": result_state.get("categories", []),
            "confidence": 0.8,
            "created_at": utc_now(),
        }
        validate_payload("category_set", result)
        ref = write_artifact(
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            service=SERVICE,
            schema_name="CategorySet",
            filename="category_set.v1.json",
            payload=result,
        )
        write_debug_snapshot(
            service=SERVICE,
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            status="completed",
            summary={"categories": len(result["categories"])},
            input_artifacts=[input_ref],
            output_artifacts=[ref],
        )
        return {"status": "completed", "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/concepts")
async def concepts_endpoint(req: Request):
    try:
        payload = await req.json()
        input_ref = first_artifact(payload, schema_name="DocumentPreparationResult")
        prepared = load_artifact(input_ref)
        result_state = run_concepts(prepared.get("chunks", []))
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
            "concept_candidates": result_state.get("concept_candidates", []),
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
            input_artifacts=[input_ref],
            output_artifacts=[ref],
        )
        return {"status": "completed", "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/assertions")
async def assertions_endpoint(req: Request):
    try:
        payload = await req.json()
        input_ref = first_artifact(payload, schema_name="ConceptCandidateSet")
        concepts = load_artifact(input_ref)
        result_state = run_assertions(concepts.get("concept_candidates", []))
        assertions = result_state.get("assertions", [])
        status = "review_required" if any(item.get("requires_human_review") for item in assertions) else "completed"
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
            "assertions": assertions,
            "confidence": 0.84,
            "created_at": utc_now(),
        }
        validate_payload("assertion_result_set", result)
        ref = write_artifact(
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            service=SERVICE,
            schema_name="AssertionResultSet",
            filename="assertion_result_set.v1.json",
            payload=result,
        )
        write_debug_snapshot(
            service=SERVICE,
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            status=status,
            summary={"assertions": len(assertions), "requires_review": status == "review_required"},
            input_artifacts=[input_ref],
            output_artifacts=[ref],
        )
        return {"status": status, "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
