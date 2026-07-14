from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.contracts.artifacts import first_artifact, load_artifact, utc_now, write_artifact, write_debug_snapshot
from pipe.contracts.validation import validate_payload
from pipe.document_preparation.agent.graph import run_document_preparation


SERVICE = "document_preparation"
app = FastAPI(title="Ebers document-preparation")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/prepare")
async def prepare(req: Request):
    try:
        payload = await req.json()
        input_ref = first_artifact(payload, schema_name="IngestionResult")
        ingestion = load_artifact(input_ref)
        raw_document = ingestion["raw_document"]
        run_id = payload["run_id"]
        document_id = payload["document_id"]
        correlation_id = payload["correlation_id"]
        prepared = run_document_preparation(
            {
                "run_id": run_id,
                "document_id": document_id,
                "correlation_id": correlation_id,
                "clinical_text_raw": raw_document["text"],
            }
        )
        prepared_text = prepared.get("prepared_text") or "\n\n".join(
            str(chunk.get("normalized") or chunk.get("anon") or "").strip()
            for chunk in prepared.get("chunks", [])
            if str(chunk.get("normalized") or chunk.get("anon") or "").strip()
        )
        result = {
            "schemaVersion": "1.0.0",
            "run_id": run_id,
            "document_id": document_id,
            "correlation_id": correlation_id,
            "service": SERVICE,
            "status": "completed",
            "prepared_document": {
                "text": prepared_text,
                "block_count": len(prepared.get("blocos", [])),
                "source_text_sha256": raw_document["text_sha256"],
                "blocos": prepared.get("blocos", []),
            },
            "anonymized_document": {
                "text": prepared.get("clinical_text", ""),
                "phi_map": prepared.get("phi_map", {}),
            },
            "chunks": prepared.get("chunks", []),
            "confidence": 0.9,
            "created_at": utc_now(),
        }
        validate_payload("document_preparation_result", result)
        ref = write_artifact(
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            service=SERVICE,
            schema_name="DocumentPreparationResult",
            filename="result.v1.json",
            payload=result,
        )
        write_debug_snapshot(
            service=SERVICE,
            run_id=run_id,
            document_id=document_id,
            correlation_id=correlation_id,
            status="completed",
            summary={"chunks": len(result["chunks"]), "blocks": result["prepared_document"]["block_count"]},
            input_artifacts=[input_ref],
            output_artifacts=[ref],
        )
        return {"status": "completed", "artifact": ref}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
