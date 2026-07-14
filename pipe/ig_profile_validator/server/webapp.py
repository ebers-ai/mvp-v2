from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from pipe.ig_profile_validator.service import SERVICE, validate_fhir


app = FastAPI(title="Ebers ig-profile-validator")


@app.get("/health")
async def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/validate")
async def validate_endpoint(req: Request):
    try:
        return validate_fhir(await req.json())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

