# app/server/webapp.py
from __future__ import annotations
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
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
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

def cfg(session_id: str):
    return {"configurable": {"thread_id": session_id}}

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
@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    sid = normalize_session_id(body.get("session_id", "web:anon"))
    text = (body.get("input") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Campo 'input' é obrigatório")

    # (opcional) força a pipeline quando quiser
    # text = text + ("\n/pipeline_executar" if "/pipeline_executar" not in text else "")

    init_session_status(sid)

    try:
        # >>> AQUI: manda HumanMessage (ou poderia mandar {"type":"human", "content": text})
        state_in = {
            "messages": _to_human_messages(text),
            "session_id": sid,
            "clinical_text_raw": text,
        }
        result = await agent.ainvoke(state_in, config=cfg(sid))
        mark_completed(sid, "Pipeline concluída")
    except Exception as e:
        mark_error(sid, str(e))
        raise HTTPException(status_code=500, detail=f"Erro ao invocar agente: {e}")

    reply = _last_ai_text(result.get("messages") or [])
    return {"reply_text": reply, "trace_id": result.get("run_id", "")}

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
