from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.grounding_validator.service import SERVICE, validate_grounding


app = FastAPI(title="Ebers grounding-validator")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/validate")
async def validate_endpoint(req: Request):
    try:
        return validate_grounding(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

