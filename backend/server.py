"""
Servidor FastAPI que expõe o agente LangGraph da Ebers:

- /chat         → endpoint simples para testar o agente direto (usa ClinicalState, clinical_text_raw etc.)
- /stream       → SSE simples (streaming bruto do LangGraph)
- /health       → health check
- /genesis/...  → endpoint CopilotKit (info + agents/execute) usado pelo frontend /api/copilotkit

Integração:
- O CopilotKitRuntime do frontend aponta para AGENT_BASE_URL = http://127.0.0.1:8000/genesis
- O LangGraph dev continua rodando separado (porta 2024) para /threads etc.
"""

from __future__ import annotations
import os
from typing import List, Dict, Any
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from langchain_core.messages import HumanMessage, AIMessage
from pipe.agent.graph import agent, normalize_session_id

# CopilotKit + LangGraphAgent
from copilotkit import CopilotKitSDK, LangGraphAgent
from copilotkit.integrations.fastapi import add_fastapi_endpoint

# ----------------- Configuração básica -----------------
ALLOW_ORIGINS = os.getenv("ALLOW_ORIGINS", "*")
ALLOW_CREDENTIALS = os.getenv("ALLOW_CREDENTIALS", "false").strip().lower() in ("true", "1", "yes")

AGENT_NAME = os.getenv("AGENT_NAME", "tophawks-agent")
AGENT_DESCRIPTION = os.getenv("AGENT_DESCRIPTION", "Agente clínico Ebers (pipeline SNOMED + HITL).")
AGENT_ENDPOINT_PATH = os.getenv("AGENT_ENDPOINT_PATH", "/genesis")
DEBUG_LOGS = os.getenv("DEBUG_LOGS", "false").strip().lower() in ("true", "1", "yes")


def dbg(*args: Any, **kwargs: Any) -> None:
    if DEBUG_LOGS:
        try:
            print(*args, **kwargs)
        except Exception:
            pass


def cfg(session_id: str) -> Dict[str, Any]:
    """
    Config básico para rodar o grafo diretamente (usado no /chat e /stream).
    O CopilotKit, por sua vez, usa langgraph_config no LangGraphAgent.
    """
    return {"configurable": {"thread_id": session_id}}


# ----------------- Lifespan: monta CopilotKit em /genesis -----------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    No startup:
      - cria o SDK do CopilotKit
      - registra o endpoint /genesis (info + agents/execute)
    """
    def build_agents(context: Dict[str, Any] | None):
        headers = (context or {}).get("headers") or {}
        lowered = {k.lower(): v for k, v in headers.items()}
        user_id = lowered.get("x-user-id")

        # Config adicional que o LangGraph pode usar
        langgraph_config: Dict[str, Any] = {}
        if user_id:
            langgraph_config["context"] = {"user_id": user_id}
            langgraph_config["configurable"] = {"user_id": user_id}
        dbg("[AGENT INIT] X-User-ID=", user_id, "langgraph_config=", langgraph_config)

        return [
            LangGraphAgent(
                name=AGENT_NAME,
                description=AGENT_DESCRIPTION,
                graph=agent,
                langgraph_config=langgraph_config or None,
            )
        ]

    sdk = CopilotKitSDK(agents=build_agents)
    add_fastapi_endpoint(app, sdk, AGENT_ENDPOINT_PATH)

    # se quiser debugar depois:
    app.state.copilot_sdk = sdk

    yield


# ----------------- App FastAPI -----------------
pipe = FastAPI(
    title="Clinical Chat (LangGraph + CopilotKit)",
    lifespan=lifespan,
)

origins = (
    [o.strip() for o in ALLOW_ORIGINS.split(",") if o.strip()]
    if ALLOW_ORIGINS != "*"
    else ["*"]
)

pipe.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=ALLOW_CREDENTIALS,
)

# -------- helpers de mensagens --------
def _to_human_messages(text: str):
    """
    Converte o input para o que o grafo espera (HumanMessage).
    """
    if not isinstance(text, str):
        text = str(text or "")
    text = text.strip()
    return [HumanMessage(content=text)]


def _last_ai_text(messages: List[Any]) -> str:
    """Extrai o último conteúdo textual do assistente.
    Suporta AIMessage e dicionários serializados (role/type)."""
    for m in reversed(messages or []):
        if isinstance(m, AIMessage):
            return (m.content or "")
        if isinstance(m, dict):
            if m.get("type") in ("ai", "assistant"):
                return (m.get("content") or "")
            if m.get("role") in ("assistant", "ai"):
                return (m.get("content") or "")
    return ""


# -------- endpoints diretos (úteis para teste/manual) --------
@pipe.post("/chat")
async def chat(req: Request):
    """
    Endpoint simples de chat:
    - alimenta messages + clinical_text_raw/original + session_id
    - roda o grafo
    - devolve reply_text + info de HITL para o frontend (se quiser usar direto)
    """
    body = await req.json()
    sid = normalize_session_id((body.get("session_id") or "web:anon"))
    text = (body.get("input") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Campo 'input' é obrigatório")

    try:
        state_in: Dict[str, Any] = {
            "messages": _to_human_messages(text),
            "clinical_text_raw": text,
            "clinical_text_original": text,
            "session_id": sid,
        }
        result = await agent.ainvoke(state_in, config=cfg(sid))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao invocar agente: {e}")

    reply = _last_ai_text(result.get("messages") or [])

    return {
        "reply_text": reply,
        "trace_id": result.get("run_id", ""),
        "hitl_stage": result.get("hitl_stage"),
        "hitl_ui_schema": result.get("hitl_ui_schema") or {},
        "ran_pipeline": result.get("ran_pipeline", False),
    }


@pipe.get("/stream")
async def stream(session_id: str, input: str):
    sid = normalize_session_id(session_id)

    async def gen():
        state_in = {"messages": _to_human_messages(input)}
        async for chunk in agent.astream(state_in, config=cfg(sid)):
            # Envia chunks como SSE (Server-Sent Events)
            yield f"data: {chunk}\n\n"
        yield "event: done\ndata: {{}}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@pipe.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("server:pipe", host="0.0.0.0", port=port, reload=True)
