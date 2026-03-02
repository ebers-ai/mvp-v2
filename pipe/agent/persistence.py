from __future__ import annotations

import json
import os
from typing import Any, Dict

import psycopg2
from psycopg2.extras import Json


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


def persist_pipeline_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Persiste o estado final da pipeline em Postgres (DATABASE_URL_PIPELINE).
    Não lança exceção: retorna payload de status para o caller registrar no estado.
    """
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
            "table": "pipeline_runs",
            "id": inserted_id,
        }
    except Exception as exc:
        return {
            "ok": False,
            "reason": "db_error",
            "error": str(exc),
        }

