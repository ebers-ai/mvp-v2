# app/server/webapp.py
from __future__ import annotations
import asyncio
import os
import re
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware

from pipe.agent.graph import agent, normalize_session_id
from pipe.agent.persistence import load_latest_pipeline_state
from pipe.agent.runtime_status import (
    get_session_status,
    init_session_status,
    mark_completed,
    mark_error,
)
from langchain_core.messages import HumanMessage, AIMessage  # <-- IMPORTANTE

app = FastAPI(title="Clinical Chat (LangGraph puro)")

FRONTEND_URL = "https://mvp-v2-97an.vercel.app"

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_RUNNING_PIPELINES: dict[str, asyncio.Task] = {}

def cfg(session_id: str):
    return {"configurable": {"thread_id": session_id}}


def _is_rate_limit_error(err: Exception) -> bool:
    msg = str(err).lower()
    return "rate limit" in msg or "rate_limit_exceeded" in msg or "error code: 429" in msg


def _retry_after_seconds(err: Exception, default: float) -> float:
    msg = str(err)
    match = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)s", msg, flags=re.IGNORECASE)
    if match:
        try:
            value = float(match.group(1))
            return max(0.2, min(10.0, value))
        except ValueError:
            return default
    return default

# -------- helpers --------
def _to_human_messages(text: str):
    """
    Converte o input para o que o grafo espera.
    Preferimos HumanMessage do LangChain.
    """
    if not isinstance(text, str):
        text = str(text or "")
    text = text.strip()
    return [HumanMessage(content=text)]

def _last_ai_text(messages):
    # funciona p/ HumanMessage/AIMessage ou dicts serializados
    for m in reversed(messages or []):
        if isinstance(m, AIMessage):
            return m.content or ""
        if isinstance(m, dict):
            if m.get("type") in ("ai", "assistant"):
                return m.get("content", "") or ""
            if m.get("role") in ("assistant", "ai"):
                return m.get("content", "") or ""
    return ""


# -------- endpoints --------
async def _run_pipeline_background(sid: str, text: str, max_attempts: int) -> None:
    state_in = {
        "messages": _to_human_messages(text),
        "session_id": sid,
        "clinical_text_raw": text,
    }
    last_error: Exception | None = None
    rate_limited = False
    retry_after = 1.0

    for attempt in range(max_attempts):
        try:
            await agent.ainvoke(state_in, config=cfg(sid))
            mark_completed(sid, "Pipeline concluída")
            last_error = None
            break
        except Exception as e:
            last_error = e
            rate_limited = _is_rate_limit_error(e)
            if not rate_limited or attempt >= max_attempts - 1:
                break
            retry_after = _retry_after_seconds(e, default=min(2.0 * (attempt + 1), 5.0))
            await asyncio.sleep(retry_after)

    if last_error is not None:
        if rate_limited:
            mark_error(sid, f"Rate limit da OpenAI durante a pipeline: {last_error}")
        else:
            mark_error(sid, str(last_error))


@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    sid = normalize_session_id(body.get("session_id", "web:anon"))
    text = (body.get("input") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Campo 'input' é obrigatório")

    # (opcional) força a pipeline quando quiser
    # text = text + ("\n/pipeline_executar" if "/pipeline_executar" not in text else "")

    max_attempts = max(1, int(os.getenv("PIPELINE_RATE_LIMIT_MAX_ATTEMPTS", "3")))
    existing = _RUNNING_PIPELINES.get(sid)
    if existing and not existing.done():
        return JSONResponse(
            status_code=202,
            content={"accepted": True, "status": "already_running", "session_id": sid},
        )

    init_session_status(sid)
    task = asyncio.create_task(_run_pipeline_background(sid, text, max_attempts))
    _RUNNING_PIPELINES[sid] = task
    task.add_done_callback(lambda _task, _sid=sid: _RUNNING_PIPELINES.pop(_sid, None))
    return JSONResponse(
        status_code=202,
        content={"accepted": True, "status": "started", "session_id": sid},
    )

@app.get("/stream")
async def stream(session_id: str, input: str):
    sid = normalize_session_id(session_id)
    # (opcional) força a pipeline
    # input = input + ("\n/pipeline_executar" if "/pipeline_executar" not in input else "")

    async def gen():
        state_in = {
            "messages": _to_human_messages(input),
            "session_id": sid,
            "clinical_text_raw": input,
        }
        async for chunk in agent.astream(state_in, config=cfg(sid)):
            yield f"data: {chunk}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/pipeline/latest")
async def pipeline_latest(session_id: str | None = None):
    sid = normalize_session_id(session_id) if session_id else None
    result = load_latest_pipeline_state(session_id=sid)
    if not result.get("ok"):
        reason = str(result.get("reason") or "unknown_error")
        if reason in {"not_found", "sqlite_db_not_found"}:
            raise HTTPException(status_code=404, detail=result)
        raise HTTPException(status_code=500, detail=result)
    return result


@app.get("/pipeline/status")
async def pipeline_status(session_id: str):
    sid = normalize_session_id(session_id)
    return get_session_status(sid)
