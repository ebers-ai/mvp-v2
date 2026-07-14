from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.fhir_transaction_factory.service import SERVICE, build_transaction_candidate


app = FastAPI(title="Ebers fhir-transaction-factory")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/transactions")
async def transactions(req: Request):
    try:
        return build_transaction_candidate(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

