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
_RUN_ID_BY_SESSION: Dict[str, int] = {}
_LOCK = Lock()
_DEBUG_SCHEMA_READY = False
_LAST_DB_ERROR: str | None = None
_TRACE_MAX_EVENTS = max(50, int((os.getenv("PIPELINE_TRACE_MAX_EVENTS") or "500").strip()))
T = TypeVar("T")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db_url() -> str:
    primary = (os.getenv("DATABASE_URL_PIPELINE") or "").strip()
    if primary:
        return primary
    fallback = (os.getenv("DATABASE_PUBLIC_URL") or "").strip()
    return fallback


def _ensure_debug_tables(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_debug_runs (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at TIMESTAMPTZ,
            session_id TEXT NOT NULL,
            input_preview TEXT,
            status TEXT NOT NULL DEFAULT 'running',
            final_stage TEXT,
            final_action TEXT,
            progress INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            trace_count INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_pipeline_debug_runs_session_id
        ON pipeline_debug_runs (session_id, id DESC);
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_debug_events (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            run_id BIGINT NOT NULL REFERENCES pipeline_debug_runs(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            stage TEXT,
            action TEXT,
            operation TEXT,
            status TEXT,
            progress INTEGER,
            error TEXT,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            duration_ms INTEGER
        );
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_pipeline_debug_events_run_id
        ON pipeline_debug_events (run_id, id ASC);
        """
    )


def _db_execute(fn: Callable[[Any], Any]) -> Any:
    global _DEBUG_SCHEMA_READY, _LAST_DB_ERROR
    db_url = _db_url()
    if not db_url:
        _LAST_DB_ERROR = "DATABASE_URL_PIPELINE/DATABASE_PUBLIC_URL não configurada"
        print(f"[pipeline-debug-db] {_LAST_DB_ERROR}")
        return None
    try:
        import psycopg2

        conn = psycopg2.connect(db_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    if not _DEBUG_SCHEMA_READY:
                        _ensure_debug_tables(cur)
                        _DEBUG_SCHEMA_READY = True
                    result = fn(cur)
                    _LAST_DB_ERROR = None
                    return result
        finally:
            conn.close()
    except Exception as exc:
        _LAST_DB_ERROR = str(exc)
        print(f"[pipeline-debug-db] {_LAST_DB_ERROR}")
        return None


def _create_debug_run(session_id: str, input_preview: str | None = None) -> int | None:
    def _insert(cur):
        cur.execute(
            """
            INSERT INTO pipeline_debug_runs (session_id, input_preview, status, progress)
            VALUES (%s, %s, 'running', 0)
            RETURNING id;
            """,
            (session_id, input_preview),
        )
        row = cur.fetchone()
        return int(row[0]) if row else None

    return _db_execute(_insert)


def _append_debug_event(
    session_id: str,
    event_type: str,
    stage: str | None = None,
    action: str | None = None,
    operation: str | None = None,
    status: str | None = None,
    progress: int | None = None,
    error: str | None = None,
    metadata: Dict[str, Any] | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    duration_ms: int | None = None,
) -> None:
    with _LOCK:
        run_id = _RUN_ID_BY_SESSION.get(session_id)
    if not run_id:
        return

    def _insert(cur):
        from psycopg2.extras import Json

        cur.execute(
            """
            INSERT INTO pipeline_debug_events (
                run_id, session_id, event_type, stage, action, operation, status, progress, error,
                metadata, started_at, ended_at, duration_ms
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """,
            (
                run_id,
                session_id,
                event_type,
                stage,
                action,
                operation,
                status,
                progress,
                error,
                Json(metadata or {}),
                started_at,
                ended_at,
                duration_ms,
            ),
        )

    _db_execute(_insert)


def _finalize_debug_run(
    session_id: str,
    status: str,
    stage: str,
    action: str,
    progress: int,
    error: str | None = None,
) -> None:
    with _LOCK:
        run_id = _RUN_ID_BY_SESSION.get(session_id)
        trace_count = len(_TRACE_BY_SESSION.get(session_id, []))
    if not run_id:
        return

    def _update(cur):
        cur.execute(
            """
            UPDATE pipeline_debug_runs
            SET
                updated_at = NOW(),
                finished_at = NOW(),
                status = %s,
                final_stage = %s,
                final_action = %s,
                progress = %s,
                error = %s,
                trace_count = %s
            WHERE id = %s;
            """,
            (
                status,
                stage,
                action,
                int(progress),
                error,
                int(trace_count),
                run_id,
            ),
        )

    _db_execute(_update)


def _progress_for_stage(stage: str) -> int:
    if stage not in STAGE_ORDER:
        return 0
    index = STAGE_ORDER.index(stage) + 1
    return int((index / len(STAGE_ORDER)) * 100)


def init_session_status(session_id: str, input_preview: str | None = None) -> Dict[str, Any]:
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
        _RUN_ID_BY_SESSION.pop(session_id, None)
    run_id = _create_debug_run(session_id=session_id, input_preview=input_preview)
    if run_id:
        with _LOCK:
            _RUN_ID_BY_SESSION[session_id] = int(run_id)
        _append_debug_event(
            session_id=session_id,
            event_type="status",
            stage="preprocess",
            action="Iniciando pipeline",
            status="running",
            progress=0,
            metadata={},
        )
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
        _append_debug_event(
            session_id=sid,
            event_type="operation",
            stage=stage,
            operation=operation,
            status=status,
            error=error_message,
            metadata=metadata or {},
            started_at=started_at,
            ended_at=ended_at,
            duration_ms=max(0, duration_ms),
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
    _append_debug_event(
        session_id=sid,
        event_type="stage",
        stage=stage,
        action=action,
        status="running",
        progress=int(payload["progress"]),
        metadata={},
    )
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
    _append_debug_event(
        session_id=sid,
        event_type="status",
        stage="done",
        action=action,
        status="completed",
        progress=100,
        metadata={},
    )
    _finalize_debug_run(
        session_id=sid,
        status="completed",
        stage="done",
        action=action,
        progress=100,
        error=None,
    )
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
    _append_debug_event(
        session_id=sid,
        event_type="status",
        stage=str(payload.get("stage", "unknown")),
        action=str(payload.get("action", "Falha durante execução")),
        status="error",
        progress=int(payload.get("progress", 0)),
        error=error,
        metadata={},
    )
    _finalize_debug_run(
        session_id=sid,
        status="error",
        stage=str(payload.get("stage", "unknown")),
        action=str(payload.get("action", "Falha durante execução")),
        progress=int(payload.get("progress", 0)),
        error=error,
    )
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


def load_latest_debug_run(session_id: str | None = None) -> Dict[str, Any]:
    sid = (session_id or "").strip()

    def _select(cur):
        if sid:
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    started_at,
                    finished_at,
                    session_id,
                    input_preview,
                    status,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    trace_count
                FROM pipeline_debug_runs
                WHERE session_id = %s
                ORDER BY id DESC
                LIMIT 1;
                """,
                (sid,),
            )
        else:
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    started_at,
                    finished_at,
                    session_id,
                    input_preview,
                    status,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    trace_count
                FROM pipeline_debug_runs
                ORDER BY id DESC
                LIMIT 1;
                """
            )
        run_row = cur.fetchone()
        if not run_row:
            return {"ok": False, "reason": "not_found"}

        run_id = int(run_row[0])
        cur.execute(
            """
            SELECT
                id,
                created_at,
                event_type,
                stage,
                action,
                operation,
                status,
                progress,
                error,
                metadata,
                started_at,
                ended_at,
                duration_ms
            FROM pipeline_debug_events
            WHERE run_id = %s
            ORDER BY id ASC;
            """,
            (run_id,),
        )
        event_rows = cur.fetchall() or []

        events = []
        for row in event_rows:
            metadata = row[9]
            if not isinstance(metadata, dict):
                metadata = {}
            events.append(
                {
                    "id": int(row[0]),
                    "created_at": str(row[1]),
                    "event_type": str(row[2] or ""),
                    "stage": str(row[3] or ""),
                    "action": str(row[4] or ""),
                    "operation": str(row[5] or ""),
                    "status": str(row[6] or ""),
                    "progress": int(row[7] or 0),
                    "error": row[8],
                    "metadata": metadata,
                    "started_at": str(row[10]) if row[10] else None,
                    "ended_at": str(row[11]) if row[11] else None,
                    "duration_ms": int(row[12] or 0),
                }
            )

        return {
            "ok": True,
            "run": {
                "id": run_id,
                "created_at": str(run_row[1]),
                "started_at": str(run_row[2]) if run_row[2] else None,
                "finished_at": str(run_row[3]) if run_row[3] else None,
                "session_id": str(run_row[4] or ""),
                "input_preview": str(run_row[5] or ""),
                "status": str(run_row[6] or ""),
                "final_stage": str(run_row[7] or ""),
                "final_action": str(run_row[8] or ""),
                "progress": int(run_row[9] or 0),
                "error": run_row[10],
                "trace_count": int(run_row[11] or 0),
            },
            "events": events,
        }

    result = _db_execute(_select)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result


def list_debug_runs(
    session_id: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    sid = (session_id or "").strip()
    safe_limit = max(1, min(200, int(limit)))
    safe_offset = max(0, int(offset))

    def _select(cur):
        if sid:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM pipeline_debug_runs
                WHERE session_id = %s;
                """,
                (sid,),
            )
            count_row = cur.fetchone()
            total = int(count_row[0]) if count_row else 0
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    started_at,
                    finished_at,
                    session_id,
                    input_preview,
                    status,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    trace_count
                FROM pipeline_debug_runs
                WHERE session_id = %s
                ORDER BY id DESC
                LIMIT %s OFFSET %s;
                """,
                (sid, safe_limit, safe_offset),
            )
        else:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM pipeline_debug_runs;
                """
            )
            count_row = cur.fetchone()
            total = int(count_row[0]) if count_row else 0
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    started_at,
                    finished_at,
                    session_id,
                    input_preview,
                    status,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    trace_count
                FROM pipeline_debug_runs
                ORDER BY id DESC
                LIMIT %s OFFSET %s;
                """,
                (safe_limit, safe_offset),
            )

        rows = cur.fetchall() or []
        runs = []
        for row in rows:
            runs.append(
                {
                    "id": int(row[0]),
                    "created_at": str(row[1]),
                    "started_at": str(row[2]) if row[2] else None,
                    "finished_at": str(row[3]) if row[3] else None,
                    "session_id": str(row[4] or ""),
                    "input_preview": str(row[5] or ""),
                    "status": str(row[6] or ""),
                    "final_stage": str(row[7] or ""),
                    "final_action": str(row[8] or ""),
                    "progress": int(row[9] or 0),
                    "error": row[10],
                    "trace_count": int(row[11] or 0),
                }
            )

        return {
            "ok": True,
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "runs": runs,
        }

    result = _db_execute(_select)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result


def list_debug_events(
    run_id: int | None = None,
    session_id: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> Dict[str, Any]:
    sid = (session_id or "").strip()
    safe_limit = max(1, min(1000, int(limit)))
    safe_offset = max(0, int(offset))
    run_filter = int(run_id) if run_id is not None else None

    def _select(cur):
        if run_filter is not None:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM pipeline_debug_events
                WHERE run_id = %s;
                """,
                (run_filter,),
            )
            count_row = cur.fetchone()
            total = int(count_row[0]) if count_row else 0
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    run_id,
                    session_id,
                    event_type,
                    stage,
                    action,
                    operation,
                    status,
                    progress,
                    error,
                    metadata,
                    started_at,
                    ended_at,
                    duration_ms
                FROM pipeline_debug_events
                WHERE run_id = %s
                ORDER BY id ASC
                LIMIT %s OFFSET %s;
                """,
                (run_filter, safe_limit, safe_offset),
            )
        elif sid:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM pipeline_debug_events
                WHERE session_id = %s;
                """,
                (sid,),
            )
            count_row = cur.fetchone()
            total = int(count_row[0]) if count_row else 0
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    run_id,
                    session_id,
                    event_type,
                    stage,
                    action,
                    operation,
                    status,
                    progress,
                    error,
                    metadata,
                    started_at,
                    ended_at,
                    duration_ms
                FROM pipeline_debug_events
                WHERE session_id = %s
                ORDER BY id ASC
                LIMIT %s OFFSET %s;
                """,
                (sid, safe_limit, safe_offset),
            )
        else:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM pipeline_debug_events;
                """
            )
            count_row = cur.fetchone()
            total = int(count_row[0]) if count_row else 0
            cur.execute(
                """
                SELECT
                    id,
                    created_at,
                    run_id,
                    session_id,
                    event_type,
                    stage,
                    action,
                    operation,
                    status,
                    progress,
                    error,
                    metadata,
                    started_at,
                    ended_at,
                    duration_ms
                FROM pipeline_debug_events
                ORDER BY id DESC
                LIMIT %s OFFSET %s;
                """,
                (safe_limit, safe_offset),
            )

        rows = cur.fetchall() or []
        events = []
        for row in rows:
            metadata = row[11]
            if not isinstance(metadata, dict):
                metadata = {}
            events.append(
                {
                    "id": int(row[0]),
                    "created_at": str(row[1]),
                    "run_id": int(row[2]),
                    "session_id": str(row[3] or ""),
                    "event_type": str(row[4] or ""),
                    "stage": str(row[5] or ""),
                    "action": str(row[6] or ""),
                    "operation": str(row[7] or ""),
                    "status": str(row[8] or ""),
                    "progress": int(row[9] or 0),
                    "error": row[10],
                    "metadata": metadata,
                    "started_at": str(row[12]) if row[12] else None,
                    "ended_at": str(row[13]) if row[13] else None,
                    "duration_ms": int(row[14] or 0),
                }
            )

        return {
            "ok": True,
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "events": events,
        }

    result = _db_execute(_select)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result
