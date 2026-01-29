# pipe/agent/helpers.py
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from typing import TypedDict, Literal, Optional, Union, Dict, Any
from langgraph.types import interrupt
import json
import os
from pathlib import Path

MODEL_NAME = os.getenv("MODEL", "gpt-4o-mini")
OUTPUT_DIR = Path("data/tests/output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


from typing import Dict, Any
from datetime import datetime  # opcional, só se quiser timestamp ISO

def append_hitl_event(state: Dict[str, Any], event: Dict[str, Any]) -> None:
    """
    Adiciona um evento HITL estruturado em state['hitl_events'].

    - Garante que sempre seja uma lista.
    - Preenche timestamp e session_id se não vierem no event.
    """
    events = state.get("hitl_events")
    if not isinstance(events, list):
        events = []

    # Campos padrão úteis para métricas / auditoria
    event.setdefault("timestamp", datetime.utcnow().isoformat())
    event.setdefault("session_id", state.get("session_id"))

    events.append(event)
    state["hitl_events"] = events

# ==== Tipos do Agent Inbox ====
class HumanInterruptConfig(TypedDict, total=False):
    allow_ignore: bool
    allow_respond: bool
    allow_edit: bool
    allow_accept: bool

# O que o humano pode fazer no cartão
class ActionRequest(TypedDict):
    action: str
    args: Dict[str, Any]

# Payload que você envia para o interrupt(...): o que pedir, quais permissões e uma descrição/markdown.
class HumanInterrupt(TypedDict, total=False):
    action_request: ActionRequest
    config: HumanInterruptConfig
    description: Optional[str]

class HumanResponse(TypedDict):
    type: Literal["accept", "ignore", "response", "edit"]
    args: Union[None, str, ActionRequest]

# ==== Helpers ====
def make_manual_interrupt(
    action: str,
    args: Dict[str, Any],
    description_md: str,
    *,
    allow_ignore: bool = True,
    allow_respond: bool = True,
    allow_edit: bool = True,
    allow_accept: bool = True,
) -> HumanInterrupt:
    return {
        "action_request": {"action": action, "args": args},
        "config": {
            "allow_ignore": allow_ignore,
            "allow_respond": allow_respond,
            "allow_edit": allow_edit,
            "allow_accept": allow_accept,
        },
        "description": description_md,
    }

def _normalize_human_response(obj: Any) -> HumanResponse:
    """
    Aceita vários formatos possíveis e converte para HumanResponse:
    - lista -> pega primeiro
    - dict com 'type'/'args' -> usa direto
    - dict com 'action'/'args' -> assume ACCEPT com ActionRequest
    - string -> RESPONSE com texto
    - None/outros -> IGNORE
    """
    # lista -> pega o 1º
    if isinstance(obj, list) and obj:
        obj = obj[0]

    # dict com type/args
    if isinstance(obj, dict):
        if "type" in obj and "args" in obj:
            t = obj["type"]
            a = obj["args"]
            # sanity: se vier string nos dois campos, mantém
            return {"type": t, "args": a}  # type: ignore[return-value]
        # ActionRequest "cru" -> trate como ACCEPT
        if "action" in obj and "args" in obj:
            return {"type": "accept", "args": obj}  # type: ignore[return-value]

    # string simples -> RESPONSE
    if isinstance(obj, str):
        return {"type": "response", "args": obj}

    # fallback
    return {"type": "ignore", "args": None}

def wait_human(request: HumanInterrupt) -> HumanResponse:
    """
    Dispara o interrupt e retorna SEMPRE um HumanResponse válido.
    """
    raw = interrupt(request)
    return _normalize_human_response(raw)

# helper para tentar decodificar strings JSON do tipo "{...}"
def _parse_json_if_dict_like(s: str):
    s = s.strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            return json.loads(s)
        except Exception:
            pass
    return s

# aceita Any e SEMPRE retorna {"action": <str|None>, "args": <dict>}
def coerce_action_args(ar: Any) -> ActionRequest:
    """
    Aceita:
      - None
      - string (JSON ou texto livre)
      - dict simples
      - dict no formato ActionRequest {"action": ..., "args": {...}}
    Retorna: {"action": <str|None>, "args": <dict>}
    """
    if ar is None:
        return {"action": None, "args": {}}

    # Se vier string, tenta JSON; senão trata como mensagem livre
    if isinstance(ar, str):
        parsed = _parse_json_if_dict_like(ar)
        if isinstance(parsed, dict):
            ar = parsed
        else:
            return {"action": None, "args": {"message": parsed}}

    # Se não for dict, serialize
    if not isinstance(ar, dict):
        return {"action": None, "args": {"value": str(ar)}}

    # Agora é dict; normalize campos
    action = ar.get("action")
    raw_args = ar.get("args", {})

    # args pode vir string/dict/None/outro
    if isinstance(raw_args, str):
        parsed = _parse_json_if_dict_like(raw_args)
        raw_args = parsed if isinstance(parsed, dict) else {"message": parsed}
    elif raw_args is None:
        raw_args = {}
    elif not isinstance(raw_args, dict):
        raw_args = {"value": str(raw_args)}

    # Coerção de valores string -> JSON quando possível
    coerced: Dict[str, Any] = {}
    for k, v in raw_args.items():
        coerced[k] = _parse_json_if_dict_like(v) if isinstance(v, str) else v

    return {"action": action, "args": coerced}


# ===== Funções de serialização =====
def _serialize_message(msg):
    """Converte mensagens LangChain em dicionários serializáveis."""
    if isinstance(msg, (HumanMessage, AIMessage, SystemMessage)):
        return {
            "type": msg.__class__.__name__.lower().replace("message", ""),
            "content": msg.content
        }
    return msg

def _serialize_state(state: dict) -> dict:
    """Prepara o estado para serialização JSON."""
    serialized = {}
    for key, value in state.items():
        if key == "messages" and isinstance(value, list):
            serialized[key] = [_serialize_message(m) for m in value]
        else:
            serialized[key] = value
    return serialized

# ===== Função para salvar estado parcial =====
def save_partial_state(state: dict, node_name: str):
    if "file_path" in state and state["file_path"]:
        base = Path(state["file_path"]).stem
    else:
        base = "state"
    out_file = OUTPUT_DIR / f"{base}_{node_name}.json"
    
    try:
        serialized_state = _serialize_state(state)
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(serialized_state, f, ensure_ascii=False, indent=2)
        print(f"[LOG] Estado parcial salvo: {out_file}")
    except Exception as e:
        print(f"[WARN] Erro ao salvar estado: {str(e)}")

# Segmentation
import re
from langsmith import traceable

# ---- helpers locais para segmentação ----
_BLOCK_RE = re.compile(r"\u2588+")  # remove █
_QUOTES_RE = re.compile(r'^\s*([\'"])(.*)\1\s*$', re.DOTALL)

def _sanitize_for_seg(text: str) -> str:
    if not isinstance(text, str):
        return ""
    t = text.strip()

    # tira aspas que às vezes o modelo coloca ao redor do texto todo
    m = _QUOTES_RE.match(t)
    if m:
        t = m.group(2)

    # normaliza quebras e tabs; transforma literais em reais
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = t.replace("\\n", "\n").replace("\\t", "\t")

    # remove blocos █ (apenas para segmentar)
    t = _BLOCK_RE.sub("", t)

    # colapsa espaços repetidos por linha, preservando \n
    t = "\n".join(re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in t.splitlines())
    # reduz excesso de linhas vazias
    t = re.sub(r"\n{3,}", "\n\n", t)

    return t.strip()





# ===== Esquema do estado global =====
# workflow.py - Use UNIFIED state type from both files
# -------- utilidades de processamento de mensagens --------
def _get_last_human_text(messages: list[Any]) -> str | None:
    for m in reversed(messages):
        if isinstance(m, HumanMessage): return str(m.content)
        if isinstance(m, dict) and m.get("type") in ("human","user"): return str(m.get("content",""))
    return None

def _get_last_ai_text(messages: list[Any]) -> str | None:
    for m in reversed(messages):
        if isinstance(m, AIMessage): return str(m.content)
        if isinstance(m, dict) and m.get("type") in ("ai","assistant"): return str(m.get("content",""))
    return None

def _replace_last_human_text(messages: list[Any], new_text: str) -> None:
    for i in range(len(messages)-1, -1, -1):
        m = messages[i]
        if isinstance(m, HumanMessage): messages[i] = HumanMessage(content=new_text); return
        if isinstance(m, dict) and m.get("type") in ("human","user"): messages[i]["content"] = new_text; return

def _replace_last_ai_text(messages: list[Any], new_text: str) -> None:
    for i in range(len(messages)-1, -1, -1):
        m = messages[i]
        if isinstance(m, AIMessage): messages[i] = AIMessage(content=new_text); return
        if isinstance(m, dict) and m.get("type") in ("ai","assistant"): messages[i]["content"] = new_text; return

def _append_human(messages: list[Any], text: str) -> None:
    try: messages.append(HumanMessage(content=text))
    except Exception: messages.append({"type": "human", "content": text})

#--------------------------------------------------------------------------------------------------


# ============================================================
#  SALVAMENTO DE ESTADO — utilitários
#  Serializam o estado e mensagens para JSON sem quebrar tipos.
# ============================================================
from langchain_core.messages import BaseMessage, HumanMessage as LC_Human, AIMessage as LC_AI, SystemMessage as LC_System

def _serialize_message(m: BaseMessage | dict | str) -> dict | str:
    """Serializa mensagens (LangChain/str/dict) em JSON-ável."""
    if isinstance(m, str):
        return m
    if isinstance(m, dict):
        out = {}
        for k, v in m.items():
            out[k] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
        return out
    if isinstance(m, BaseMessage):
        role = "human" if isinstance(m, LC_Human) else "ai" if isinstance(m, LC_AI) else "system" if isinstance(m, LC_System) else getattr(m, "type", "message")
        content = m.content
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and isinstance(p.get("text"), str):
                    parts.append(p["text"])
                elif isinstance(p, str):
                    parts.append(p)
                else:
                    parts.append(str(p))
            content = "\n".join(parts)
        elif not isinstance(content, (str, int, float, bool)) and content is not None:
            content = str(content)
        return {"role": role, "content": content, "name": getattr(m, "name", None), "additional_kwargs": getattr(m, "additional_kwargs", {}) or {}}
    return str(m)

def _jsonable_state(state: dict) -> dict:
    """Copia o estado e converte tudo que não é JSON-ável."""
    def simplify(x):
        if isinstance(x, (str, int, float, bool)) or x is None:
            return x
        if isinstance(x, list):
            return [simplify(i) for i in x]
        if isinstance(x, dict):
            return {str(k): simplify(v) for k, v in x.items()}
        if isinstance(x, BaseMessage) or isinstance(x, (LC_Human, LC_AI, LC_System)):
            return _serialize_message(x)
        return str(x)

    out = {}
    for k, v in state.items():
        if k == "messages":
            msgs = v or []
            out[k] = [_serialize_message(m) for m in msgs]
        else:
            out[k] = simplify(v)
    return out

OUTPUT_DIR = Path("data/test/output")

def save_partial_state(state: dict, node_name: str):
    """
    Salva um snapshot do estado em disco (JSON) para auditoria/HITL.
    Nome do arquivo: <stem>_<node_name>.json (usa file_path se existir).
    """
    if "file_path" in state and state["file_path"]:
        base = Path(state["file_path"]).stem
    else:
        base = "state"
    out_file = OUTPUT_DIR / f"{base}_{node_name}.json"

    serial = _jsonable_state(state)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(serial, f, ensure_ascii=False, indent=2)
    print(f"[LOG] Estado parcial salvo: {out_file}")
