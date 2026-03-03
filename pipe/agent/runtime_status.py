from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, TypeVar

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
_TRACE_BY_SESSION: Dict[str, list[Dict[str, Any]]] = {}
_LOCK = Lock()
_TRACE_MAX_EVENTS = max(50, int((os.getenv("PIPELINE_TRACE_MAX_EVENTS") or "500").strip()))
T = TypeVar("T")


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
        _TRACE_BY_SESSION[session_id] = []
    return payload


def _append_trace(session_id: str, event: Dict[str, Any]) -> None:
    if not session_id:
        return
    with _LOCK:
        events = _TRACE_BY_SESSION.setdefault(session_id, [])
        events.append(event)
        if len(events) > _TRACE_MAX_EVENTS:
            del events[:-_TRACE_MAX_EVENTS]


def trace_call(
    session_id: str | None,
    stage: str,
    operation: str,
    fn: Callable[[], T],
    metadata: Dict[str, Any] | None = None,
) -> T:
    sid = (session_id or "").strip()
    started_at = _utc_now_iso()
    start_perf = time.perf_counter()
    status = "completed"
    error_message = None
    try:
        return fn()
    except Exception as exc:
        status = "error"
        error_message = str(exc)
        raise
    finally:
        ended_at = _utc_now_iso()
        duration_ms = int((time.perf_counter() - start_perf) * 1000)
        _append_trace(
            sid,
            {
                "stage": stage,
                "operation": operation,
                "status": status,
                "started_at": started_at,
                "ended_at": ended_at,
                "duration_ms": max(0, duration_ms),
                "error": error_message,
                "metadata": metadata or {},
            },
        )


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
            base = dict(payload)
            base["trace"] = [dict(item) for item in _TRACE_BY_SESSION.get(sid, [])]
            return base

    return {
        "session_id": sid,
        "status": "idle",
        "stage": "idle",
        "action": "Aguardando execução",
        "progress": 0,
        "error": None,
        "updated_at": _utc_now_iso(),
        "trace": [dict(item) for item in _TRACE_BY_SESSION.get(sid, [])],
    }
