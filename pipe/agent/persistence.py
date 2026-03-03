from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional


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
    chunks = _to_json_safe(state.get("chunks", []))
    # Mantém o estado final sem os chunks pesados; os chunks vão para tabela dedicada.
    safe_state_without_chunks = dict(safe_state)
    safe_state_without_chunks["chunks"] = []
    session_id = state.get("session_id")
    clinical_text_raw = state.get("clinical_text_raw")
    clinical_text = state.get("clinical_text")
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
                            fhir_bundle JSONB NOT NULL DEFAULT '{}'::jsonb,
                            full_state JSONB NOT NULL
                        );
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS pipeline_chunks (
                            id BIGSERIAL PRIMARY KEY,
                            run_id BIGINT NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
                            chunk_id INTEGER NOT NULL,
                            paragrafo TEXT,
                            raw TEXT,
                            anon TEXT,
                            normalized TEXT,
                            clinical_category TEXT,
                            concepts_text TEXT,
                            fhir_structured JSONB NOT NULL DEFAULT '{}'::jsonb,
                            primary_snomed JSONB NOT NULL DEFAULT '{}'::jsonb,
                            status TEXT,
                            error TEXT,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            UNIQUE (run_id, chunk_id)
                        );
                        """
                    )
                    cur.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_pipeline_chunks_run_id
                        ON pipeline_chunks (run_id);
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS users (
                            id BIGSERIAL PRIMARY KEY,
                            external_id TEXT UNIQUE,
                            name TEXT NOT NULL,
                            crm TEXT,
                            email TEXT UNIQUE NOT NULL,
                            photo_url TEXT,
                            is_active BOOLEAN NOT NULL DEFAULT TRUE,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                        """
                    )
                    cur.execute(
                        """
                        DELETE FROM users
                        WHERE email NOT IN (%s, %s);
                        """,
                        ("giorgioo.fp3@gmail.com", "felipedata20@gmail.com"),
                    )
                    cur.execute(
                        """
                        INSERT INTO users (external_id, name, crm, email)
                        VALUES
                            ('giorgio', 'Giorgio', NULL, 'giorgioo.fp3@gmail.com'),
                            ('felipe', 'Felipe', NULL, 'felipedata20@gmail.com')
                        ON CONFLICT (email) DO NOTHING;
                        """
                    )
                    cur.execute(
                        """
                        INSERT INTO pipeline_runs
                            (session_id, clinical_text_raw, clinical_text, fhir_bundle, full_state)
                        VALUES
                            (%s, %s, %s, %s, %s)
                        RETURNING id;
                        """,
                        (
                            session_id,
                            clinical_text_raw,
                            clinical_text,
                            Json(fhir_bundle),
                            Json(safe_state_without_chunks),
                        ),
                    )
                    row = cur.fetchone()
                    inserted_id = int(row[0]) if row else None
                    if inserted_id is not None:
                        for chunk in chunks if isinstance(chunks, list) else []:
                            chunk_dict = chunk if isinstance(chunk, dict) else {}
                            cur.execute(
                                """
                                INSERT INTO pipeline_chunks (
                                    run_id, chunk_id, paragrafo, raw, anon, normalized,
                                    clinical_category, concepts_text, fhir_structured,
                                    primary_snomed, status, error
                                ) VALUES (
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                                )
                                ON CONFLICT (run_id, chunk_id) DO NOTHING;
                                """,
                                (
                                    inserted_id,
                                    int(chunk_dict.get("id", 0) or 0),
                                    chunk_dict.get("paragrafo"),
                                    str(chunk_dict.get("raw", "")),
                                    str(chunk_dict.get("anon", "")),
                                    str(chunk_dict.get("normalized", "")),
                                    str(chunk_dict.get("clinical_category", "")),
                                    str(chunk_dict.get("concepts_text", "")),
                                    Json(_to_json_safe(chunk_dict.get("fhir_structured", {}))),
                                    Json(_to_json_safe(chunk_dict.get("primary_snomed", {}))),
                                    str(chunk_dict.get("status", "")),
                                    chunk_dict.get("error"),
                                ),
                            )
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
    chunks = _to_json_safe(state.get("chunks", []))
    # Mantém o estado final sem os chunks pesados; os chunks vão para tabela dedicada.
    safe_state_without_chunks = dict(safe_state)
    safe_state_without_chunks["chunks"] = []
    session_id = state.get("session_id")
    clinical_text_raw = state.get("clinical_text_raw")
    clinical_text = state.get("clinical_text")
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
                        fhir_bundle TEXT NOT NULL DEFAULT '{}',
                        full_state TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pipeline_chunks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        run_id INTEGER NOT NULL,
                        chunk_id INTEGER NOT NULL,
                        paragrafo TEXT,
                        raw TEXT,
                        anon TEXT,
                        normalized TEXT,
                        clinical_category TEXT,
                        concepts_text TEXT,
                        fhir_structured TEXT NOT NULL DEFAULT '{}',
                        primary_snomed TEXT NOT NULL DEFAULT '{}',
                        status TEXT,
                        error TEXT,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(run_id, chunk_id),
                        FOREIGN KEY(run_id) REFERENCES pipeline_runs(id) ON DELETE CASCADE
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_pipeline_chunks_run_id
                    ON pipeline_chunks (run_id);
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        external_id TEXT UNIQUE,
                        name TEXT NOT NULL,
                        crm TEXT,
                        email TEXT UNIQUE NOT NULL,
                        photo_url TEXT,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                conn.execute(
                    """
                    DELETE FROM users
                    WHERE email NOT IN (?, ?);
                    """,
                    ("giorgioo.fp3@gmail.com", "felipedata20@gmail.com"),
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO users (external_id, name, crm, email) VALUES
                        ('giorgio', 'Giorgio', NULL, 'giorgioo.fp3@gmail.com'),
                        ('felipe', 'Felipe', NULL, 'felipedata20@gmail.com');
                    """
                )
                cur = conn.execute(
                    """
                    INSERT INTO pipeline_runs
                        (session_id, clinical_text_raw, clinical_text, fhir_bundle, full_state)
                    VALUES
                        (?, ?, ?, ?, ?);
                    """,
                    (
                        session_id,
                        clinical_text_raw,
                        clinical_text,
                        json.dumps(fhir_bundle, ensure_ascii=False),
                        json.dumps(safe_state_without_chunks, ensure_ascii=False),
                    ),
                )
                inserted_id = int(cur.lastrowid)
                for chunk in chunks if isinstance(chunks, list) else []:
                    chunk_dict = chunk if isinstance(chunk, dict) else {}
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO pipeline_chunks (
                            run_id, chunk_id, paragrafo, raw, anon, normalized,
                            clinical_category, concepts_text, fhir_structured,
                            primary_snomed, status, error
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            inserted_id,
                            int(chunk_dict.get("id", 0) or 0),
                            chunk_dict.get("paragrafo"),
                            str(chunk_dict.get("raw", "")),
                            str(chunk_dict.get("anon", "")),
                            str(chunk_dict.get("normalized", "")),
                            str(chunk_dict.get("clinical_category", "")),
                            str(chunk_dict.get("concepts_text", "")),
                            json.dumps(_to_json_safe(chunk_dict.get("fhir_structured", {})), ensure_ascii=False),
                            json.dumps(_to_json_safe(chunk_dict.get("primary_snomed", {})), ensure_ascii=False),
                            str(chunk_dict.get("status", "")),
                            chunk_dict.get("error"),
                        ),
                    )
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
                    chunks_rows = []
                    if row:
                        try:
                            cur.execute(
                                """
                                SELECT
                                    chunk_id,
                                    paragrafo,
                                    raw,
                                    anon,
                                    normalized,
                                    clinical_category,
                                    concepts_text,
                                    fhir_structured,
                                    primary_snomed,
                                    status,
                                    error
                                FROM pipeline_chunks
                                WHERE run_id = %s
                                ORDER BY chunk_id ASC;
                                """,
                                (int(row[0]),),
                            )
                            chunks_rows = cur.fetchall()
                        except Exception:
                            # Compatibilidade com banco legado sem tabela pipeline_chunks.
                            chunks_rows = []
        finally:
            conn.close()

        if not row:
            return {"ok": False, "mode": "live", "reason": "not_found"}

        full_state = row[2]
        if isinstance(full_state, str):
            full_state = json.loads(full_state)
        if not isinstance(full_state, dict):
            full_state = {}
        chunks_from_table = _rows_to_chunks(chunks_rows)
        legacy_chunks = full_state.get("chunks")
        if chunks_from_table:
            full_state["chunks"] = chunks_from_table
        elif isinstance(legacy_chunks, list):
            full_state["chunks"] = legacy_chunks
        else:
            full_state["chunks"] = []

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
            chunks_rows: List[sqlite3.Row] = []
            if row and _sqlite_table_exists(conn, "pipeline_chunks"):
                cur.execute(
                    """
                    SELECT
                        chunk_id,
                        paragrafo,
                        raw,
                        anon,
                        normalized,
                        clinical_category,
                        concepts_text,
                        fhir_structured,
                        primary_snomed,
                        status,
                        error
                    FROM pipeline_chunks
                    WHERE run_id = ?
                    ORDER BY chunk_id ASC;
                    """,
                    (int(row["id"]),),
                )
                chunks_rows = cur.fetchall()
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
        if not isinstance(full_state, dict):
            full_state = {}
        chunks_from_table = _rows_to_chunks(chunks_rows)
        legacy_chunks = full_state.get("chunks")
        if chunks_from_table:
            full_state["chunks"] = chunks_from_table
        elif isinstance(legacy_chunks, list):
            full_state["chunks"] = legacy_chunks
        else:
            full_state["chunks"] = []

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


def _sqlite_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        LIMIT 1;
        """,
        (table_name,),
    )
    return cur.fetchone() is not None


def _to_dict_row(row: Any) -> Dict[str, Any]:
    if isinstance(row, sqlite3.Row):
        return dict(row)
    if isinstance(row, dict):
        return row
    if isinstance(row, (list, tuple)):
        return {
            "chunk_id": row[0] if len(row) > 0 else 0,
            "paragrafo": row[1] if len(row) > 1 else "",
            "raw": row[2] if len(row) > 2 else "",
            "anon": row[3] if len(row) > 3 else "",
            "normalized": row[4] if len(row) > 4 else "",
            "clinical_category": row[5] if len(row) > 5 else "",
            "concepts_text": row[6] if len(row) > 6 else "",
            "fhir_structured": row[7] if len(row) > 7 else {},
            "primary_snomed": row[8] if len(row) > 8 else {},
            "status": row[9] if len(row) > 9 else "",
            "error": row[10] if len(row) > 10 else None,
        }
    return {}


def _parse_json_or_default(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return default
    return default


def _rows_to_chunks(rows: List[Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    for row in rows or []:
        item = _to_dict_row(row)
        chunks.append(
            {
                "id": int(item.get("chunk_id", 0) or 0),
                "paragrafo": str(item.get("paragrafo", "") or ""),
                "raw": str(item.get("raw", "") or ""),
                "anon": str(item.get("anon", "") or ""),
                "normalized": str(item.get("normalized", "") or ""),
                "clinical_category": str(item.get("clinical_category", "") or ""),
                "concepts_text": str(item.get("concepts_text", "") or ""),
                "fhir_structured": _parse_json_or_default(item.get("fhir_structured"), {}),
                "primary_snomed": _parse_json_or_default(item.get("primary_snomed"), {}),
                "status": str(item.get("status", "") or ""),
                "error": item.get("error"),
            }
        )
    return chunks
