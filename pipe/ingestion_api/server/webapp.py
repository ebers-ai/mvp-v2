from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.ingestion_api.service import SERVICE, ingest_document


app = FastAPI(title="Ebers ingestion-api")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/documents")
async def documents(req: Request):
    try:
        return ingest_document(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/ingest")
async def ingest(req: Request):
    return await documents(req)

