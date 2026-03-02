from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict

STAGE_ORDER = [
    "preprocess",
    "anonymize",
    "segment",
    "categorize",
    "normalize",
    "concepts",
    "structure",
    "snomed",
    "fhir",
]

_STATUS_BY_SESSION: Dict[str, Dict[str, Any]] = {}
_LOCK = Lock()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _progress_for_stage(stage: str) -> int:
    if stage not in STAGE_ORDER:
        return 0
    index = STAGE_ORDER.index(stage) + 1
    return int((index / len(STAGE_ORDER)) * 100)


def init_session_status(session_id: str) -> Dict[str, Any]:
    payload = {
        "session_id": session_id,
        "status": "running",
        "stage": "preprocess",
        "action": "Iniciando pipeline",
        "progress": 0,
        "error": None,
        "updated_at": _utc_now_iso(),
    }
    with _LOCK:
        _STATUS_BY_SESSION[session_id] = payload
    return payload


def mark_stage(session_id: str | None, stage: str, action: str) -> Dict[str, Any]:
    sid = (session_id or "").strip()
    if not sid:
        return {}

    payload = {
        "session_id": sid,
        "status": "running",
        "stage": stage,
        "action": action,
        "progress": _progress_for_stage(stage),
        "error": None,
        "updated_at": _utc_now_iso(),
    }
    with _LOCK:
        _STATUS_BY_SESSION[sid] = payload
    return payload


def mark_completed(session_id: str | None, action: str = "Pipeline concluída") -> Dict[str, Any]:
    sid = (session_id or "").strip()
    if not sid:
        return {}

    payload = {
        "session_id": sid,
        "status": "completed",
        "stage": "done",
        "action": action,
        "progress": 100,
        "error": None,
        "updated_at": _utc_now_iso(),
    }
    with _LOCK:
        _STATUS_BY_SESSION[sid] = payload
    return payload


def mark_error(session_id: str | None, error: str) -> Dict[str, Any]:
    sid = (session_id or "").strip()
    if not sid:
        return {}

    with _LOCK:
        base = dict(_STATUS_BY_SESSION.get(sid) or {})
        payload = {
            "session_id": sid,
            "status": "error",
            "stage": base.get("stage", "unknown"),
            "action": base.get("action", "Falha durante execução"),
            "progress": int(base.get("progress", 0)),
            "error": error,
            "updated_at": _utc_now_iso(),
        }
        _STATUS_BY_SESSION[sid] = payload
    return payload


def get_session_status(session_id: str | None) -> Dict[str, Any]:
    sid = (session_id or "").strip()
    if not sid:
        return {
            "session_id": "",
            "status": "idle",
            "stage": "idle",
            "action": "Sem sessão",
            "progress": 0,
            "error": None,
            "updated_at": _utc_now_iso(),
        }

    with _LOCK:
        payload = _STATUS_BY_SESSION.get(sid)
        if payload:
            return dict(payload)

    return {
        "session_id": sid,
        "status": "idle",
        "stage": "idle",
        "action": "Aguardando execução",
        "progress": 0,
        "error": None,
        "updated_at": _utc_now_iso(),
    }
