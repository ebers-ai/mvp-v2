from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.fhir_upsert_service.service import SERVICE, publish


app = FastAPI(title="Ebers fhir-upsert-service")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/upsert")
async def upsert(req: Request):
    try:
        return publish(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

