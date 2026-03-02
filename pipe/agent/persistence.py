from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional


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


def _is_db_live() -> bool:
    return (os.getenv("DB_LIVE", "false") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _persist_postgres(state: Dict[str, Any]) -> Dict[str, Any]:
    try:
        import psycopg2
        from psycopg2.extras import Json
    except Exception as exc:
        return {
            "ok": False,
            "mode": "live",
            "reason": "missing_psycopg2",
            "error": str(exc),
        }

    database_url = (os.getenv("DATABASE_URL_PIPELINE") or "").strip()
    if not database_url:
        return {
            "ok": False,
            "reason": "missing_database_url_pipeline",
        }

    safe_state = _to_json_safe(state)
    session_id = state.get("session_id")
    clinical_text_raw = state.get("clinical_text_raw")
    clinical_text = state.get("clinical_text")
    chunks = _to_json_safe(state.get("chunks", []))
    fhir_bundle = _to_json_safe(state.get("fhir_bundle", {}))

    try:
        conn = psycopg2.connect(database_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS pipeline_runs (
                            id BIGSERIAL PRIMARY KEY,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            session_id TEXT,
                            clinical_text_raw TEXT,
                            clinical_text TEXT,
                            chunks JSONB NOT NULL DEFAULT '[]'::jsonb,
                            fhir_bundle JSONB NOT NULL DEFAULT '{}'::jsonb,
                            full_state JSONB NOT NULL
                        );
                        """
                    )
                    cur.execute(
                        """
                        INSERT INTO pipeline_runs
                            (session_id, clinical_text_raw, clinical_text, chunks, fhir_bundle, full_state)
                        VALUES
                            (%s, %s, %s, %s, %s, %s)
                        RETURNING id;
                        """,
                        (
                            session_id,
                            clinical_text_raw,
                            clinical_text,
                            Json(chunks),
                            Json(fhir_bundle),
                            Json(safe_state),
                        ),
                    )
                    row = cur.fetchone()
                    inserted_id = int(row[0]) if row else None
        finally:
            conn.close()

        return {
            "ok": True,
            "mode": "live",
            "table": "pipeline_runs",
            "id": inserted_id,
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "live",
            "reason": "db_error",
            "error": str(exc),
        }


def _persist_sqlite(state: Dict[str, Any]) -> Dict[str, Any]:
    safe_state = _to_json_safe(state)
    session_id = state.get("session_id")
    clinical_text_raw = state.get("clinical_text_raw")
    clinical_text = state.get("clinical_text")
    chunks = _to_json_safe(state.get("chunks", []))
    fhir_bundle = _to_json_safe(state.get("fhir_bundle", {}))

    sqlite_path = Path(os.getenv("SQLITE_DB_PATH", "sql3.lite")).resolve()

    try:
        conn = sqlite3.connect(str(sqlite_path))
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pipeline_runs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        session_id TEXT,
                        clinical_text_raw TEXT,
                        clinical_text TEXT,
                        chunks TEXT NOT NULL DEFAULT '[]',
                        fhir_bundle TEXT NOT NULL DEFAULT '{}',
                        full_state TEXT NOT NULL
                    );
                    """
                )
                cur = conn.execute(
                    """
                    INSERT INTO pipeline_runs
                        (session_id, clinical_text_raw, clinical_text, chunks, fhir_bundle, full_state)
                    VALUES
                        (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        session_id,
                        clinical_text_raw,
                        clinical_text,
                        json.dumps(chunks, ensure_ascii=False),
                        json.dumps(fhir_bundle, ensure_ascii=False),
                        json.dumps(safe_state, ensure_ascii=False),
                    ),
                )
                inserted_id = int(cur.lastrowid)
        finally:
            conn.close()

        return {
            "ok": True,
            "mode": "local",
            "table": "pipeline_runs",
            "id": inserted_id,
            "db_path": str(sqlite_path),
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "local",
            "reason": "db_error",
            "error": str(exc),
            "db_path": str(sqlite_path),
        }


def persist_pipeline_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Persiste estado final da pipeline.
    - DB_LIVE=true: usa Postgres (DATABASE_URL_PIPELINE)
    - DB_LIVE=false: usa SQLite local (sql3.lite, ou SQLITE_DB_PATH)
    """
    if _is_db_live():
        return _persist_postgres(state)
    return _persist_sqlite(state)


def _load_latest_postgres(session_id: Optional[str]) -> Dict[str, Any]:
    try:
        import psycopg2
    except Exception as exc:
        return {
            "ok": False,
            "mode": "live",
            "reason": "missing_psycopg2",
            "error": str(exc),
        }

    database_url = (os.getenv("DATABASE_URL_PIPELINE") or "").strip()
    if not database_url:
        return {
            "ok": False,
            "mode": "live",
            "reason": "missing_database_url_pipeline",
        }

    try:
        conn = psycopg2.connect(database_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    if session_id:
                        cur.execute(
                            """
                            SELECT id, created_at, full_state
                            FROM pipeline_runs
                            WHERE session_id = %s
                            ORDER BY id DESC
                            LIMIT 1;
                            """,
                            (session_id,),
                        )
                    else:
                        cur.execute(
                            """
                            SELECT id, created_at, full_state
                            FROM pipeline_runs
                            ORDER BY id DESC
                            LIMIT 1;
                            """
                        )
                    row = cur.fetchone()
        finally:
            conn.close()

        if not row:
            return {"ok": False, "mode": "live", "reason": "not_found"}

        full_state = row[2]
        if isinstance(full_state, str):
            full_state = json.loads(full_state)

        return {
            "ok": True,
            "mode": "live",
            "id": int(row[0]),
            "created_at": str(row[1]),
            "state": full_state,
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "live",
            "reason": "db_error",
            "error": str(exc),
        }


def _load_latest_sqlite(session_id: Optional[str]) -> Dict[str, Any]:
    sqlite_path = Path(os.getenv("SQLITE_DB_PATH", "sql3.lite")).resolve()
    if not sqlite_path.exists():
        return {
            "ok": False,
            "mode": "local",
            "reason": "sqlite_db_not_found",
            "db_path": str(sqlite_path),
        }

    try:
        conn = sqlite3.connect(str(sqlite_path))
        try:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            if session_id:
                cur.execute(
                    """
                    SELECT id, created_at, full_state
                    FROM pipeline_runs
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (session_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT id, created_at, full_state
                    FROM pipeline_runs
                    ORDER BY id DESC
                    LIMIT 1;
                    """
                )
            row = cur.fetchone()
        finally:
            conn.close()

        if not row:
            return {
                "ok": False,
                "mode": "local",
                "reason": "not_found",
                "db_path": str(sqlite_path),
            }

        full_state = row["full_state"] or "{}"
        if isinstance(full_state, str):
            full_state = json.loads(full_state)

        return {
            "ok": True,
            "mode": "local",
            "id": int(row["id"]),
            "created_at": str(row["created_at"]),
            "state": full_state,
            "db_path": str(sqlite_path),
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "local",
            "reason": "db_error",
            "error": str(exc),
            "db_path": str(sqlite_path),
        }


def load_latest_pipeline_state(session_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Carrega o último estado persistido da pipeline.
    - DB_LIVE=true: Postgres
    - DB_LIVE=false: SQLite local
    """
    if _is_db_live():
        return _load_latest_postgres(session_id=session_id)
    return _load_latest_sqlite(session_id=session_id)
