from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Tuple


DEFAULT_USERS: List[Tuple[str, str, str, str]] = [
    ("ana", "Dra. Ana Beatriz Silva", "CRM-SP 123456", "ana.silva@hospital.com"),
    ("bruno", "Dr. Bruno Carvalho", "CRM-RJ 334455", "bruno.carvalho@hospital.com"),
    ("luiza", "Dra. Luiza Prado", "CRM-MG 778899", "luiza.prado@hospital.com"),
]


def _parse_json(value: Any, default: Any) -> Any:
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


def _chunks_from_sources(full_state: Any, chunks_column: Any) -> List[Dict[str, Any]]:
    state = _parse_json(full_state, {})
    from_state = state.get("chunks") if isinstance(state, dict) else None
    chunks = _parse_json(from_state, [])
    if isinstance(chunks, list) and chunks:
        return [c for c in chunks if isinstance(c, dict)]

    from_column = _parse_json(chunks_column, [])
    if isinstance(from_column, list):
        return [c for c in from_column if isinstance(c, dict)]

    return []


def _ensure_chunks_empty_in_state(full_state: Any) -> str:
    state = _parse_json(full_state, {})
    if not isinstance(state, dict):
        state = {}
    state["chunks"] = []
    return json.dumps(state, ensure_ascii=False)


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


def _sqlite_has_column(conn: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    cur = conn.cursor()
    cur.execute(f"PRAGMA table_info({table_name});")
    return any(str(row[1]) == column_name for row in cur.fetchall())


def migrate_sqlite(sqlite_path: Path) -> None:
    conn = sqlite3.connect(str(sqlite_path))
    conn.row_factory = sqlite3.Row

    inserted_chunks = 0
    updated_states = 0

    try:
        with conn:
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

            for external_id, name, crm, email in DEFAULT_USERS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO users (external_id, name, crm, email)
                    VALUES (?, ?, ?, ?);
                    """,
                    (external_id, name, crm, email),
                )

            has_chunks_column = _sqlite_has_column(conn, "pipeline_runs", "chunks")

            select_sql = (
                "SELECT id, full_state, chunks FROM pipeline_runs"
                if has_chunks_column
                else "SELECT id, full_state, NULL as chunks FROM pipeline_runs"
            )
            runs = conn.execute(select_sql).fetchall()

            for run in runs:
                run_id = int(run["id"])
                exists = conn.execute(
                    "SELECT 1 FROM pipeline_chunks WHERE run_id = ? LIMIT 1;",
                    (run_id,),
                ).fetchone()
                if exists:
                    continue

                chunks = _chunks_from_sources(run["full_state"], run["chunks"])
                if not chunks:
                    continue

                for chunk in chunks:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO pipeline_chunks (
                            run_id, chunk_id, paragrafo, raw, anon, normalized,
                            clinical_category, concepts_text, fhir_structured,
                            primary_snomed, status, error
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            run_id,
                            int(chunk.get("id", 0) or 0),
                            chunk.get("paragrafo"),
                            str(chunk.get("raw", "")),
                            str(chunk.get("anon", "")),
                            str(chunk.get("normalized", "")),
                            str(chunk.get("clinical_category", "")),
                            str(chunk.get("concepts_text", "")),
                            json.dumps(chunk.get("fhir_structured", {}), ensure_ascii=False),
                            json.dumps(chunk.get("primary_snomed", {}), ensure_ascii=False),
                            str(chunk.get("status", "")),
                            chunk.get("error"),
                        ),
                    )
                    inserted_chunks += 1

                conn.execute(
                    "UPDATE pipeline_runs SET full_state = ? WHERE id = ?;",
                    (_ensure_chunks_empty_in_state(run["full_state"]), run_id),
                )
                updated_states += 1

                if has_chunks_column:
                    conn.execute(
                        "UPDATE pipeline_runs SET chunks = '[]' WHERE id = ?;",
                        (run_id,),
                    )

        users_count = conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0]
        chunks_count = conn.execute("SELECT COUNT(*) FROM pipeline_chunks;").fetchone()[0]

        print(f"[ok] sqlite migration concluida: {sqlite_path}")
        print(f"[ok] users total: {users_count}")
        print(f"[ok] pipeline_chunks total: {chunks_count}")
        print(f"[ok] backfill inseridos: {inserted_chunks}")
        print(f"[ok] pipeline_runs atualizados (full_state chunks=[]): {updated_states}")
    finally:
        conn.close()


def _postgres_chunks_from_row(row: Any, has_chunks_col: bool) -> Tuple[Any, Any, Any]:
    run_id = row[0]
    full_state = row[1]
    chunks_col = row[2] if has_chunks_col else None
    return run_id, full_state, chunks_col


def migrate_postgres(database_url: str) -> None:
    try:
        import psycopg2
        from psycopg2.extras import Json
    except Exception as exc:
        raise RuntimeError(f"psycopg2 indisponivel: {exc}") from exc

    inserted_chunks = 0
    updated_states = 0

    conn = psycopg2.connect(database_url)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT pg_catalog.format_type(a.atttypid, a.atttypmod)
                    FROM pg_catalog.pg_attribute a
                    JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = current_schema()
                      AND c.relname = 'pipeline_runs'
                      AND a.attname = 'id'
                      AND a.attnum > 0
                      AND NOT a.attisdropped
                    LIMIT 1;
                    """
                )
                row = cur.fetchone()
                if not row or not row[0]:
                    raise RuntimeError("Nao foi possivel identificar o tipo de pipeline_runs.id")
                run_id_sql_type = str(row[0]).strip().upper()

                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS pipeline_chunks (
                        id BIGSERIAL PRIMARY KEY,
                        run_id {run_id_sql_type} NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
                        chunk_id INTEGER NOT NULL,
                        paragrafo TEXT,
                        raw TEXT,
                        anon TEXT,
                        normalized TEXT,
                        clinical_category TEXT,
                        concepts_text TEXT,
                        fhir_structured JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                        primary_snomed JSONB NOT NULL DEFAULT '{{}}'::jsonb,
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

                for external_id, name, crm, email in DEFAULT_USERS:
                    cur.execute(
                        """
                        INSERT INTO users (external_id, name, crm, email)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (email) DO NOTHING;
                        """,
                        (external_id, name, crm, email),
                    )

                cur.execute(
                    """
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_name='pipeline_runs' AND column_name='chunks'
                    LIMIT 1;
                    """
                )
                has_chunks_col = cur.fetchone() is not None

                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'pipeline_runs';
                    """
                )
                pipeline_runs_columns = {str(r[0]) for r in cur.fetchall()}
                state_col = None
                for candidate in ("full_state", "state", "state_json", "payload", "data"):
                    if candidate in pipeline_runs_columns:
                        state_col = candidate
                        break

                if state_col and has_chunks_col:
                    cur.execute(f"SELECT id, {state_col}, chunks FROM pipeline_runs;")
                elif state_col:
                    cur.execute(f"SELECT id, {state_col}, NULL::jsonb FROM pipeline_runs;")
                else:
                    cur.execute("SELECT id, NULL::jsonb, NULL::jsonb FROM pipeline_runs;")
                rows = cur.fetchall()

                for row in rows:
                    run_id, full_state, chunks_col = _postgres_chunks_from_row(row, has_chunks_col)
                    cur.execute("SELECT 1 FROM pipeline_chunks WHERE run_id=%s LIMIT 1;", (run_id,))
                    if cur.fetchone():
                        continue

                    chunks = _chunks_from_sources(full_state, chunks_col)
                    if not chunks:
                        continue

                    for chunk in chunks:
                        cur.execute(
                            """
                            INSERT INTO pipeline_chunks (
                                run_id, chunk_id, paragrafo, raw, anon, normalized,
                                clinical_category, concepts_text, fhir_structured,
                                primary_snomed, status, error
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (run_id, chunk_id) DO NOTHING;
                            """,
                            (
                                run_id,
                                int(chunk.get("id", 0) or 0),
                                chunk.get("paragrafo"),
                                str(chunk.get("raw", "")),
                                str(chunk.get("anon", "")),
                                str(chunk.get("normalized", "")),
                                str(chunk.get("clinical_category", "")),
                                str(chunk.get("concepts_text", "")),
                                Json(chunk.get("fhir_structured", {})),
                                Json(chunk.get("primary_snomed", {})),
                                str(chunk.get("status", "")),
                                chunk.get("error"),
                            ),
                        )
                        inserted_chunks += 1

                    if state_col:
                        cur.execute(
                            f"UPDATE pipeline_runs SET {state_col}=%s WHERE id=%s;",
                            (Json(_parse_json(_ensure_chunks_empty_in_state(full_state), {})), run_id),
                        )
                        updated_states += 1

                    if has_chunks_col:
                        cur.execute("UPDATE pipeline_runs SET chunks='[]'::jsonb WHERE id=%s;", (run_id,))

                cur.execute("SELECT COUNT(*) FROM users;")
                users_count = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM pipeline_chunks;")
                chunks_count = int(cur.fetchone()[0])

        print("[ok] postgres migration concluida")
        print(f"[ok] tipo detectado de pipeline_runs.id: {run_id_sql_type}")
        print(f"[ok] coluna de estado detectada: {state_col or 'nenhuma'}")
        print(f"[ok] users total: {users_count}")
        print(f"[ok] pipeline_chunks total: {chunks_count}")
        print(f"[ok] backfill inseridos: {inserted_chunks}")
        print(f"[ok] pipeline_runs atualizados (full_state chunks=[]): {updated_states}")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migra schema da pipeline para tabelas normalizadas.")
    parser.add_argument("--mode", choices=["auto", "sqlite", "postgres"], default="auto")
    parser.add_argument("--sqlite-path", default=os.getenv("SQLITE_DB_PATH", "sql3.lite"))
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL_PIPELINE", ""))
    args = parser.parse_args()

    mode = args.mode
    if mode == "auto":
        live = (os.getenv("DB_LIVE", "false") or "").strip().lower() in {"1", "true", "yes", "on"}
        mode = "postgres" if live else "sqlite"

    if mode == "sqlite":
        sqlite_path = Path(args.sqlite_path).resolve()
        if not sqlite_path.exists():
            raise SystemExit(f"SQLite DB nao encontrada: {sqlite_path}")
        migrate_sqlite(sqlite_path)
        return

    database_url = (args.database_url or "").strip()
    if not database_url:
        raise SystemExit("DATABASE_URL_PIPELINE nao definido para migracao postgres.")
    migrate_postgres(database_url)


if __name__ == "__main__":
    main()
