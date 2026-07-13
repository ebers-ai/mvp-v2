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
    "assertion_detection",
    "snomed",
    "fhir",
]

_STATUS_BY_SESSION: Dict[str, Dict[str, Any]] = {}
_TRACE_BY_SESSION: Dict[str, list[Dict[str, Any]]] = {}
_RUN_ID_BY_SESSION: Dict[str, int] = {}
_RUN_META_BY_SESSION: Dict[str, Dict[str, str]] = {}
_LOCK = Lock()
_DEBUG_SCHEMA_READY = False
_LAST_DB_ERROR: str | None = None
_DEBUG_DB_DISABLED_UNTIL = 0.0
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


def _debug_db_enabled() -> bool:
    return (os.getenv("PIPELINE_DEBUG_DB", "true") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _debug_db_connect_timeout() -> int:
    raw = (os.getenv("PIPELINE_DEBUG_DB_CONNECT_TIMEOUT") or "2").strip()
    try:
        return max(1, min(10, int(raw)))
    except ValueError:
        return 2


def _debug_db_cooldown_seconds() -> float:
    raw = (os.getenv("PIPELINE_DEBUG_DB_COOLDOWN_SECONDS") or "60").strip()
    try:
        return max(0.0, min(600.0, float(raw)))
    except ValueError:
        return 60.0


def _to_json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_to_json_safe(v) for v in value]
    return str(value)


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
            thread_id TEXT,
            user_external_id TEXT,
            input_preview TEXT,
            status TEXT NOT NULL DEFAULT 'running',
            final_stage TEXT,
            final_action TEXT,
            progress INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            trace_count INTEGER NOT NULL DEFAULT 0,
            result_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb
        );
        """
    )
    cur.execute(
        """
        ALTER TABLE pipeline_debug_runs
        ADD COLUMN IF NOT EXISTS thread_id TEXT;
        """
    )
    cur.execute(
        """
        ALTER TABLE pipeline_debug_runs
        ADD COLUMN IF NOT EXISTS user_external_id TEXT;
        """
    )
    cur.execute(
        """
        ALTER TABLE pipeline_debug_runs
        ADD COLUMN IF NOT EXISTS result_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb;
        """
    )
    cur.execute(
        """
        UPDATE pipeline_debug_runs
        SET thread_id = session_id
        WHERE thread_id IS NULL OR thread_id = '';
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
        CREATE INDEX IF NOT EXISTS idx_pipeline_debug_runs_user_thread
        ON pipeline_debug_runs (user_external_id, thread_id, id DESC);
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_debug_events (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            run_id BIGINT NOT NULL REFERENCES pipeline_debug_runs(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL,
            thread_id TEXT,
            user_external_id TEXT,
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
        ALTER TABLE pipeline_debug_events
        ADD COLUMN IF NOT EXISTS thread_id TEXT;
        """
    )
    cur.execute(
        """
        ALTER TABLE pipeline_debug_events
        ADD COLUMN IF NOT EXISTS user_external_id TEXT;
        """
    )
    cur.execute(
        """
        UPDATE pipeline_debug_events e
        SET
            thread_id = COALESCE(r.thread_id, r.session_id),
            user_external_id = r.user_external_id
        FROM pipeline_debug_runs r
        WHERE e.run_id = r.id
          AND ((e.thread_id IS NULL OR e.thread_id = '') OR e.user_external_id IS NULL);
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_pipeline_debug_events_run_id
        ON pipeline_debug_events (run_id, id ASC);
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_pipeline_debug_events_thread_id
        ON pipeline_debug_events (thread_id, id ASC);
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS thread_user_preferences (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            user_external_id TEXT NOT NULL,
            thread_id TEXT NOT NULL,
            is_favorite BOOLEAN NOT NULL DEFAULT FALSE,
            UNIQUE(user_external_id, thread_id)
        );
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_thread_user_preferences_user_fav
        ON thread_user_preferences (user_external_id, is_favorite, updated_at DESC);
        """
    )


def _db_execute(fn: Callable[[Any], Any]) -> Any:
    global _DEBUG_SCHEMA_READY, _LAST_DB_ERROR, _DEBUG_DB_DISABLED_UNTIL
    if not _debug_db_enabled():
        _LAST_DB_ERROR = "PIPELINE_DEBUG_DB desabilitado"
        return None

    now = time.monotonic()
    if now < _DEBUG_DB_DISABLED_UNTIL:
        _LAST_DB_ERROR = "debug DB temporariamente indisponível"
        return None

    db_url = _db_url()
    if not db_url:
        _LAST_DB_ERROR = "DATABASE_URL_PIPELINE/DATABASE_PUBLIC_URL não configurada"
        print(f"[pipeline-debug-db] {_LAST_DB_ERROR}")
        return None
    try:
        import psycopg2

        conn = psycopg2.connect(db_url, connect_timeout=_debug_db_connect_timeout())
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
        cooldown = _debug_db_cooldown_seconds()
        if cooldown > 0:
            _DEBUG_DB_DISABLED_UNTIL = time.monotonic() + cooldown
        print(f"[pipeline-debug-db] {_LAST_DB_ERROR}")
        return None


def _create_debug_run(
    session_id: str,
    thread_id: str,
    user_external_id: str | None = None,
    input_preview: str | None = None,
) -> int | None:
    def _insert(cur):
        cur.execute(
            """
            INSERT INTO pipeline_debug_runs (session_id, thread_id, user_external_id, input_preview, status, progress)
            VALUES (%s, %s, %s, %s, 'running', 0)
            RETURNING id;
            """,
            (session_id, thread_id, user_external_id, input_preview),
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
        run_meta = dict(_RUN_META_BY_SESSION.get(session_id) or {})
    if not run_id:
        return

    def _insert(cur):
        from psycopg2.extras import Json

        cur.execute(
            """
            INSERT INTO pipeline_debug_events (
                run_id, session_id, thread_id, user_external_id, event_type, stage, action, operation, status, progress, error,
                metadata, started_at, ended_at, duration_ms
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """,
            (
                run_id,
                session_id,
                run_meta.get("thread_id"),
                run_meta.get("user_external_id"),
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


def init_session_status(
    session_id: str,
    input_preview: str | None = None,
    user_external_id: str | None = None,
    thread_id: str | None = None,
) -> Dict[str, Any]:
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
        _RUN_META_BY_SESSION.pop(session_id, None)
    thread = (thread_id or session_id or "").strip()
    user = (user_external_id or "").strip() or None
    run_id = _create_debug_run(
        session_id=session_id,
        thread_id=thread,
        user_external_id=user,
        input_preview=input_preview,
    )
    if run_id:
        with _LOCK:
            _RUN_ID_BY_SESSION[session_id] = int(run_id)
            _RUN_META_BY_SESSION[session_id] = {
                "thread_id": thread,
                "user_external_id": user or "",
            }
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


def save_run_result(session_id: str | None, result_payload: Dict[str, Any]) -> None:
    sid = (session_id or "").strip()
    if not sid:
        return
    with _LOCK:
        run_id = _RUN_ID_BY_SESSION.get(sid)
    if not run_id:
        return

    safe_payload = _to_json_safe(result_payload if isinstance(result_payload, dict) else {})

    def _update(cur):
        from psycopg2.extras import Json

        cur.execute(
            """
            UPDATE pipeline_debug_runs
            SET updated_at = NOW(), result_jsonb = %s
            WHERE id = %s;
            """,
            (Json(safe_payload), run_id),
        )

    _db_execute(_update)


def list_threads_by_user(
    user_external_id: str,
    limit: int = 30,
    offset: int = 0,
    favorites_only: bool = False,
) -> Dict[str, Any]:
    uid = (user_external_id or "").strip()
    if not uid:
        return {"ok": False, "reason": "missing_user_external_id"}
    safe_limit = max(1, min(100, int(limit)))
    safe_offset = max(0, int(offset))

    only_favorites = bool(favorites_only)

    def _select(cur):
        cur.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (COALESCE(NULLIF(thread_id, ''), session_id))
                    COALESCE(NULLIF(thread_id, ''), session_id) AS thread_id,
                    user_external_id
                FROM pipeline_debug_runs
                WHERE user_external_id = %s
                ORDER BY COALESCE(NULLIF(thread_id, ''), session_id), id DESC
            )
            SELECT COUNT(*)
            FROM latest l
            LEFT JOIN thread_user_preferences p
              ON p.user_external_id = l.user_external_id
             AND p.thread_id = l.thread_id
            WHERE (%s = FALSE OR COALESCE(p.is_favorite, FALSE) = TRUE);
            """,
            (uid, only_favorites),
        )
        count_row = cur.fetchone()
        total = int(count_row[0]) if count_row else 0
        cur.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (COALESCE(NULLIF(thread_id, ''), session_id))
                    id,
                    COALESCE(NULLIF(thread_id, ''), session_id) AS thread_id,
                    session_id,
                    user_external_id,
                    created_at,
                    started_at,
                    finished_at,
                    status,
                    input_preview,
                    final_stage,
                    final_action,
                    progress,
                    error
                FROM pipeline_debug_runs
                WHERE user_external_id = %s
                ORDER BY COALESCE(NULLIF(thread_id, ''), session_id), id DESC
            )
            SELECT
                l.id,
                l.thread_id,
                l.session_id,
                l.user_external_id,
                l.created_at,
                l.started_at,
                l.finished_at,
                l.status,
                l.input_preview,
                l.final_stage,
                l.final_action,
                l.progress,
                l.error,
                COALESCE(p.is_favorite, FALSE) AS is_favorite
            FROM latest l
            LEFT JOIN thread_user_preferences p
              ON p.user_external_id = l.user_external_id
             AND p.thread_id = l.thread_id
            WHERE (%s = FALSE OR COALESCE(p.is_favorite, FALSE) = TRUE)
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s;
            """,
            (uid, only_favorites, safe_limit, safe_offset),
        )
        rows = cur.fetchall() or []
        threads = []
        for row in rows:
            threads.append(
                {
                    "thread_id": str(row[1] or ""),
                    "session_id": str(row[2] or ""),
                    "user_external_id": str(row[3] or ""),
                    "created_at": str(row[4]),
                    "started_at": str(row[5]) if row[5] else None,
                    "finished_at": str(row[6]) if row[6] else None,
                    "status": str(row[7] or ""),
                    "input_preview": str(row[8] or ""),
                    "final_stage": str(row[9] or ""),
                    "final_action": str(row[10] or ""),
                    "progress": int(row[11] or 0),
                    "error": row[12],
                    "is_favorite": bool(row[13]),
                }
            )
        return {
            "ok": True,
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
            "threads": threads,
        }

    result = _db_execute(_select)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result


def set_thread_favorite(user_external_id: str, thread_id: str, is_favorite: bool) -> Dict[str, Any]:
    uid = (user_external_id or "").strip()
    tid = (thread_id or "").strip()
    if not uid:
        return {"ok": False, "reason": "missing_user_external_id"}
    if not tid:
        return {"ok": False, "reason": "missing_thread_id"}

    def _upsert(cur):
        cur.execute(
            """
            SELECT 1
            FROM pipeline_debug_runs
            WHERE user_external_id = %s
              AND COALESCE(NULLIF(thread_id, ''), session_id) = %s
            LIMIT 1;
            """,
            (uid, tid),
        )
        if not cur.fetchone():
            return {"ok": False, "reason": "not_found"}

        if is_favorite:
            cur.execute(
                """
                INSERT INTO thread_user_preferences (user_external_id, thread_id, is_favorite, updated_at)
                VALUES (%s, %s, TRUE, NOW())
                ON CONFLICT (user_external_id, thread_id)
                DO UPDATE SET is_favorite = TRUE, updated_at = NOW();
                """,
                (uid, tid),
            )
        else:
            cur.execute(
                """
                DELETE FROM thread_user_preferences
                WHERE user_external_id = %s AND thread_id = %s;
                """,
                (uid, tid),
            )

        return {"ok": True, "thread_id": tid, "is_favorite": bool(is_favorite)}

    result = _db_execute(_upsert)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result


def delete_thread_by_user(user_external_id: str, thread_id: str) -> Dict[str, Any]:
    uid = (user_external_id or "").strip()
    tid = (thread_id or "").strip()
    if not uid:
        return {"ok": False, "reason": "missing_user_external_id"}
    if not tid:
        return {"ok": False, "reason": "missing_thread_id"}

    def _delete(cur):
        cur.execute(
            """
            SELECT id, session_id
            FROM pipeline_debug_runs
            WHERE user_external_id = %s
              AND COALESCE(NULLIF(thread_id, ''), session_id) = %s;
            """,
            (uid, tid),
        )
        rows = cur.fetchall() or []
        if not rows:
            return {"ok": False, "reason": "not_found"}

        run_ids = [int(row[0]) for row in rows]
        session_ids = sorted({str(row[1] or "") for row in rows if str(row[1] or "").strip()})

        cur.execute(
            """
            DELETE FROM thread_user_preferences
            WHERE user_external_id = %s AND thread_id = %s;
            """,
            (uid, tid),
        )
        cur.execute(
            """
            DELETE FROM pipeline_debug_events
            WHERE run_id = ANY(%s);
            """,
            (run_ids,),
        )
        deleted_events = int(cur.rowcount or 0)
        cur.execute(
            """
            DELETE FROM pipeline_debug_runs
            WHERE id = ANY(%s);
            """,
            (run_ids,),
        )
        deleted_debug_runs = int(cur.rowcount or 0)

        deleted_pipeline_runs = 0
        if session_ids:
            cur.execute("SELECT to_regclass('public.pipeline_runs');")
            has_pipeline_runs = cur.fetchone()
            if has_pipeline_runs and has_pipeline_runs[0]:
                cur.execute(
                    """
                    DELETE FROM pipeline_runs
                    WHERE user_external_id = %s
                      AND session_id = ANY(%s);
                    """,
                    (uid, session_ids),
                )
                deleted_pipeline_runs = int(cur.rowcount or 0)

        return {
            "ok": True,
            "thread_id": tid,
            "deleted_debug_events": deleted_events,
            "deleted_debug_runs": deleted_debug_runs,
            "deleted_pipeline_runs": deleted_pipeline_runs,
        }

    result = _db_execute(_delete)
    if not isinstance(result, dict):
        return {"ok": False, "reason": "db_unavailable", "error": _LAST_DB_ERROR}
    return result


def load_thread_details(thread_id: str, user_external_id: str | None = None) -> Dict[str, Any]:
    tid = (thread_id or "").strip()
    uid = (user_external_id or "").strip()
    if not tid:
        return {"ok": False, "reason": "missing_thread_id"}

    def _select(cur):
        if uid:
            cur.execute(
                """
                SELECT
                    id,
                    COALESCE(NULLIF(thread_id, ''), session_id) AS thread_id,
                    session_id,
                    user_external_id,
                    created_at,
                    started_at,
                    finished_at,
                    status,
                    input_preview,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    result_jsonb
                FROM pipeline_debug_runs
                WHERE COALESCE(NULLIF(thread_id, ''), session_id) = %s
                  AND user_external_id = %s
                ORDER BY id DESC
                LIMIT 1;
                """,
                (tid, uid),
            )
        else:
            cur.execute(
                """
                SELECT
                    id,
                    COALESCE(NULLIF(thread_id, ''), session_id) AS thread_id,
                    session_id,
                    user_external_id,
                    created_at,
                    started_at,
                    finished_at,
                    status,
                    input_preview,
                    final_stage,
                    final_action,
                    progress,
                    error,
                    result_jsonb
                FROM pipeline_debug_runs
                WHERE COALESCE(NULLIF(thread_id, ''), session_id) = %s
                ORDER BY id DESC
                LIMIT 1;
                """,
                (tid,),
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

        result_jsonb = run_row[13]
        if not isinstance(result_jsonb, dict):
            result_jsonb = {}
        return {
            "ok": True,
            "thread": {
                "thread_id": str(run_row[1] or ""),
                "session_id": str(run_row[2] or ""),
                "user_external_id": str(run_row[3] or ""),
                "created_at": str(run_row[4]),
                "started_at": str(run_row[5]) if run_row[5] else None,
                "finished_at": str(run_row[6]) if run_row[6] else None,
                "status": str(run_row[7] or ""),
                "input_preview": str(run_row[8] or ""),
                "final_stage": str(run_row[9] or ""),
                "final_action": str(run_row[10] or ""),
                "progress": int(run_row[11] or 0),
                "error": run_row[12],
                "result": result_jsonb,
            },
            "events": events,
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
