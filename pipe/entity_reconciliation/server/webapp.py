from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.entity_reconciliation.service import SERVICE, reconcile


app = FastAPI(title="Ebers entity-reconciliation")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/reconcile")
async def reconcile_endpoint(req: Request):
    try:
        return reconcile(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

