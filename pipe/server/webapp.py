# app/server/webapp.py
from __future__ import annotations
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from pipe.agent.graph import agent, normalize_session_id
from langchain_core.messages import HumanMessage, AIMessage  # <-- IMPORTANTE

app = FastAPI(title="Clinical Chat (LangGraph puro)")

def cfg(session_id: str):
    return {"configurable": {"thread_id": session_id}}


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

    try:
        # >>> AQUI: manda HumanMessage (ou poderia mandar {"type":"human", "content": text})
        state_in = {"messages": _to_human_messages(text)}
        result = await agent.ainvoke(state_in, config=cfg(sid))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao invocar agente: {e}")

    reply = _last_ai_text(result.get("messages") or [])
    return {"reply_text": reply, "trace_id": result.get("run_id", "")}

@app.get("/stream")
async def stream(session_id: str, input: str):
    sid = normalize_session_id(session_id)
    # (opcional) força a pipeline
    # input = input + ("\n/pipeline_executar" if "/pipeline_executar" not in input else "")

    async def gen():
        state_in = {"messages": _to_human_messages(input)}
        async for chunk in agent.astream(state_in, config=cfg(sid)):
            yield f"data: {chunk}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
