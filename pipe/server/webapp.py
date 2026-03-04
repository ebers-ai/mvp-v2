# app/server/webapp.py
from __future__ import annotations
import asyncio
import os
import re
import sqlite3
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from pipe.agent.graph import agent, normalize_session_id
from pipe.agent.persistence import load_latest_pipeline_state
from pipe.agent.runtime_status import (
    get_session_status,
    init_session_status,
    list_debug_events,
    list_debug_runs,
    load_latest_debug_run,
    mark_completed,
    mark_error,
)
from langchain_core.messages import HumanMessage, AIMessage  # <-- IMPORTANTE

app = FastAPI(title="Clinical Chat (LangGraph puro)")

FRONTEND_URL = "https://mvp-v2-97an.vercel.app"

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_RUNNING_PIPELINES: dict[str, asyncio.Task] = {}

_DEFAULT_AUTH_USERS = [
    {
        "external_id": "giorgio",
        "name": "Giorgio",
        "crm": None,
        "email": "giorgioo.fp3@gmail.com",
        "password": "Ebersia03*",
    },
    {
        "external_id": "felipe",
        "name": "Felipe",
        "crm": None,
        "email": "felipedata20@gmail.com",
        "password": "Sabuga1000",
    },
]


class LoginRequest(BaseModel):
    email: str
    password: str


def _is_local_sqlite_auth_enabled() -> bool:
    return (os.getenv("AUTH_LOCAL_SQLITE", "false") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _is_local_fake_auth_enabled() -> bool:
    return (os.getenv("AUTH_LOCAL_FAKE", "false") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _database_url_pipeline() -> str:
    value = (os.getenv("DATABASE_URL_PIPELINE") or "").strip()
    if not value:
        raise HTTPException(
            status_code=500,
            detail="DATABASE_URL_PIPELINE não configurada no ambiente",
        )
    return value


def _sqlite_db_path() -> Path:
    return Path(os.getenv("SQLITE_DB_PATH", "sql3.lite")).resolve()


def _ensure_sqlite_users_password_column(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(users);")
    columns = [str(row[1]) for row in cur.fetchall()]
    if "password" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN password TEXT;")
        conn.execute("UPDATE users SET password = '' WHERE password IS NULL;")


def _ensure_users_table_and_seed(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            external_id TEXT UNIQUE,
            name TEXT NOT NULL,
            crm TEXT,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            photo_url TEXT,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    cur.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS password TEXT;
        """
    )
    cur.execute(
        """
        UPDATE users
        SET password = ''
        WHERE password IS NULL;
        """
    )
    cur.execute(
        """
        ALTER TABLE users
        ALTER COLUMN password SET NOT NULL;
        """
    )
    for user in _DEFAULT_AUTH_USERS:
        cur.execute(
            """
            INSERT INTO users (external_id, name, crm, email, password, is_active)
            VALUES (%s, %s, %s, %s, %s, TRUE)
            ON CONFLICT (email) DO UPDATE SET
                external_id = EXCLUDED.external_id,
                name = EXCLUDED.name,
                crm = EXCLUDED.crm,
                password = EXCLUDED.password,
                is_active = TRUE;
            """,
            (
                user["external_id"],
                user["name"],
                user["crm"],
                user["email"],
                user["password"],
            ),
        )

def cfg(session_id: str):
    return {"configurable": {"thread_id": session_id}}


def _is_rate_limit_error(err: Exception) -> bool:
    msg = str(err).lower()
    return "rate limit" in msg or "rate_limit_exceeded" in msg or "error code: 429" in msg


def _retry_after_seconds(err: Exception, default: float) -> float:
    msg = str(err)
    match = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)s", msg, flags=re.IGNORECASE)
    if match:
        try:
            value = float(match.group(1))
            return max(0.2, min(10.0, value))
        except ValueError:
            return default
    return default

# -------- helpers --------
def _to_human_messages(text: str):
    """
    Converte o input para o que o grafo espera.
    Preferimos HumanMessage do LangChain.
    """
    if not isinstance(text, str):
        text = str(text or "")
    text = text.strip()
    return [HumanMessage(content=text)]

def _last_ai_text(messages):
    # funciona p/ HumanMessage/AIMessage ou dicts serializados
    for m in reversed(messages or []):
        if isinstance(m, AIMessage):
            return m.content or ""
        if isinstance(m, dict):
            if m.get("type") in ("ai", "assistant"):
                return m.get("content", "") or ""
            if m.get("role") in ("assistant", "ai"):
                return m.get("content", "") or ""
    return ""


# -------- endpoints --------
@app.post("/auth/login")
async def auth_login(payload: LoginRequest):
    email = (payload.email or "").strip().lower()
    password_input = str(payload.password or "")
    if not email or not password_input:
        raise HTTPException(status_code=400, detail="Campos 'email' e 'password' são obrigatórios")

    if _is_local_sqlite_auth_enabled():
        sqlite_path = _sqlite_db_path()
        if not sqlite_path.exists():
            raise HTTPException(status_code=500, detail=f"SQLite não encontrado em {sqlite_path}")
        try:
            conn = sqlite3.connect(str(sqlite_path))
            try:
                conn.row_factory = sqlite3.Row
                _ensure_sqlite_users_password_column(conn)
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT external_id, name, crm, email, photo_url, is_active, password
                    FROM users
                    WHERE lower(email) = lower(?)
                    LIMIT 1;
                    """,
                    (email,),
                )
                row = cur.fetchone()
            finally:
                conn.close()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Falha no SQLite local: {exc}") from exc

        if not row:
            raise HTTPException(status_code=401, detail="Credenciais inválidas")

        external_id = row["external_id"]
        name = row["name"]
        crm = row["crm"]
        user_email = row["email"]
        photo_url = row["photo_url"]
        is_active = row["is_active"]
        password = row["password"]
        if int(is_active or 0) != 1:
            raise HTTPException(status_code=403, detail="Usuário inativo")
        if str(password or "") != password_input:
            raise HTTPException(status_code=401, detail="Credenciais inválidas")
        return {
            "ok": True,
            "user": {
                "id": str(external_id or user_email),
                "name": str(name or ""),
                "crm": str(crm or ""),
                "email": str(user_email or ""),
                "photoDataUrl": str(photo_url or "") or None,
            },
        }

    if _is_local_fake_auth_enabled():
        for user in _DEFAULT_AUTH_USERS:
            if str(user["email"]).lower() == email and str(user["password"]) == password_input:
                return {
                    "ok": True,
                    "user": {
                        "id": str(user["external_id"]),
                        "name": str(user["name"]),
                        "crm": str(user["crm"] or ""),
                        "email": str(user["email"]),
                        "photoDataUrl": None,
                    },
                }
        raise HTTPException(status_code=401, detail="Credenciais inválidas")

    try:
        import psycopg2
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"psycopg2 indisponível: {exc}") from exc

    database_url = _database_url_pipeline()
    try:
        conn = psycopg2.connect(database_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    _ensure_users_table_and_seed(cur)
                    cur.execute(
                        """
                        SELECT external_id, name, crm, email, photo_url, is_active, password
                        FROM users
                        WHERE lower(email) = lower(%s)
                        LIMIT 1;
                        """,
                        (email,),
                    )
                    row = cur.fetchone()
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha no banco: {exc}") from exc

    if not row:
        raise HTTPException(status_code=401, detail="Credenciais inválidas")

    external_id, name, crm, email, photo_url, is_active, password = row
    if not bool(is_active):
        raise HTTPException(status_code=403, detail="Usuário inativo")
    if str(password or "") != password_input:
        raise HTTPException(status_code=401, detail="Credenciais inválidas")

    return {
        "ok": True,
        "user": {
            "id": str(external_id or email),
            "name": str(name or ""),
            "crm": str(crm or ""),
            "email": str(email or ""),
            "photoDataUrl": str(photo_url or "") or None,
        },
    }


async def _run_pipeline_background(sid: str, text: str, max_attempts: int, user_id: str | None = None) -> None:
    state_in = {
        "messages": _to_human_messages(text),
        "session_id": sid,
        "user_id": (user_id or "").strip() or None,
        "clinical_text_raw": text,
    }
    last_error: Exception | None = None
    rate_limited = False
    retry_after = 1.0

    for attempt in range(max_attempts):
        try:
            await agent.ainvoke(state_in, config=cfg(sid))
            mark_completed(sid, "Pipeline concluída")
            last_error = None
            break
        except Exception as e:
            last_error = e
            rate_limited = _is_rate_limit_error(e)
            if not rate_limited or attempt >= max_attempts - 1:
                break
            retry_after = _retry_after_seconds(e, default=min(2.0 * (attempt + 1), 5.0))
            await asyncio.sleep(retry_after)

    if last_error is not None:
        if rate_limited:
            mark_error(sid, f"Rate limit da OpenAI durante a pipeline: {last_error}")
        else:
            mark_error(sid, str(last_error))


@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    sid = normalize_session_id(body.get("session_id", "web:anon"))
    user_id = str(body.get("user_id") or "").strip() or None
    text = (body.get("input") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Campo 'input' é obrigatório")

    # (opcional) força a pipeline quando quiser
    # text = text + ("\n/pipeline_executar" if "/pipeline_executar" not in text else "")

    max_attempts = max(1, int(os.getenv("PIPELINE_RATE_LIMIT_MAX_ATTEMPTS", "3")))
    existing = _RUNNING_PIPELINES.get(sid)
    if existing and not existing.done():
        return JSONResponse(
            status_code=202,
            content={"accepted": True, "status": "already_running", "session_id": sid},
        )

    init_session_status(sid, input_preview=text)
    task = asyncio.create_task(_run_pipeline_background(sid, text, max_attempts, user_id=user_id))
    _RUNNING_PIPELINES[sid] = task
    task.add_done_callback(lambda _task, _sid=sid: _RUNNING_PIPELINES.pop(_sid, None))
    return JSONResponse(
        status_code=202,
        content={"accepted": True, "status": "started", "session_id": sid},
    )


@app.get("/threads")
async def threads(user_id: str, limit: int = 30, offset: int = 0):
    uid = str(user_id or "").strip()
    if not uid:
        raise HTTPException(status_code=400, detail="Parâmetro 'user_id' é obrigatório")
    safe_limit = max(1, min(100, int(limit)))
    safe_offset = max(0, int(offset))
    include_unassigned_fallback = False

    try:
        import psycopg2
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"psycopg2 indisponível: {exc}") from exc

    database_url = _database_url_pipeline()
    try:
        conn = psycopg2.connect(database_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    def _query_threads(only_user: bool):
                        if only_user:
                            count_sql = """
                                SELECT COUNT(*)
                                FROM (
                                    SELECT DISTINCT session_id
                                    FROM pipeline_runs
                                    WHERE user_external_id = %s
                                ) t;
                            """
                            list_sql = """
                                WITH latest AS (
                                    SELECT DISTINCT ON (pr.session_id)
                                        pr.id,
                                        pr.session_id,
                                        pr.created_at,
                                        pr.user_external_id,
                                        pr.clinical_text_raw,
                                        pr.clinical_text
                                    FROM pipeline_runs pr
                                    WHERE pr.user_external_id = %s
                                    ORDER BY pr.session_id, pr.id DESC
                                )
                                SELECT
                                    l.id,
                                    l.session_id,
                                    l.created_at,
                                    l.user_external_id,
                                    COALESCE(NULLIF(l.clinical_text_raw, ''), NULLIF(l.clinical_text, ''), 'Sem conteúdo') AS input_preview,
                                    COALESCE(stats.fhir_generated, FALSE) AS fhir_generated,
                                    COALESCE(stats.snomed_complete, FALSE) AS snomed_complete
                                FROM latest l
                                LEFT JOIN LATERAL (
                                    SELECT
                                        COUNT(*) > 0
                                        AND BOOL_OR(jsonb_typeof(pc.fhir_structured) = 'object' AND pc.fhir_structured <> '{}'::jsonb)
                                            AS fhir_generated,
                                        COUNT(*) > 0
                                        AND BOOL_AND(
                                            jsonb_typeof(pc.primary_snomed) = 'object'
                                            AND pc.primary_snomed <> '{}'::jsonb
                                            AND COALESCE(pc.error, '') = ''
                                        ) AS snomed_complete
                                    FROM pipeline_chunks pc
                                    WHERE pc.run_id = l.id
                                ) stats ON TRUE
                                ORDER BY l.created_at DESC
                                LIMIT %s OFFSET %s;
                            """
                            cur.execute(count_sql, (uid,))
                            count_row = cur.fetchone()
                            total_rows = int(count_row[0]) if count_row else 0
                            cur.execute(list_sql, (uid, safe_limit, safe_offset))
                            return total_rows, cur.fetchall() or []
                        count_sql = """
                            SELECT COUNT(*)
                            FROM (
                                SELECT DISTINCT session_id
                                FROM pipeline_runs
                                WHERE user_external_id IS NULL OR user_external_id = ''
                            ) t;
                        """
                        list_sql = """
                            WITH latest AS (
                                SELECT DISTINCT ON (pr.session_id)
                                    pr.id,
                                    pr.session_id,
                                    pr.created_at,
                                    pr.user_external_id,
                                    pr.clinical_text_raw,
                                    pr.clinical_text
                                FROM pipeline_runs pr
                                WHERE pr.user_external_id IS NULL OR pr.user_external_id = ''
                                ORDER BY pr.session_id, pr.id DESC
                            )
                            SELECT
                                l.id,
                                l.session_id,
                                l.created_at,
                                l.user_external_id,
                                COALESCE(NULLIF(l.clinical_text_raw, ''), NULLIF(l.clinical_text, ''), 'Sem conteúdo') AS input_preview,
                                COALESCE(stats.fhir_generated, FALSE) AS fhir_generated,
                                COALESCE(stats.snomed_complete, FALSE) AS snomed_complete
                            FROM latest l
                            LEFT JOIN LATERAL (
                                SELECT
                                    COUNT(*) > 0
                                    AND BOOL_OR(jsonb_typeof(pc.fhir_structured) = 'object' AND pc.fhir_structured <> '{}'::jsonb)
                                        AS fhir_generated,
                                    COUNT(*) > 0
                                    AND BOOL_AND(
                                        jsonb_typeof(pc.primary_snomed) = 'object'
                                        AND pc.primary_snomed <> '{}'::jsonb
                                        AND COALESCE(pc.error, '') = ''
                                    ) AS snomed_complete
                                FROM pipeline_chunks pc
                                WHERE pc.run_id = l.id
                            ) stats ON TRUE
                            ORDER BY l.created_at DESC
                            LIMIT %s OFFSET %s;
                        """
                        cur.execute(count_sql)
                        count_row = cur.fetchone()
                        total_rows = int(count_row[0]) if count_row else 0
                        cur.execute(list_sql, (safe_limit, safe_offset))
                        return total_rows, cur.fetchall() or []

                    total, rows = _query_threads(only_user=True)
                    include_unassigned_fallback = False
                    if total == 0:
                        fallback_total, fallback_rows = _query_threads(only_user=False)
                        if fallback_total > 0:
                            total, rows = fallback_total, fallback_rows
                            include_unassigned_fallback = True
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha no banco: {exc}") from exc

    items = []
    for row in rows:
        items.append(
            {
                "id": str(row[1]),
                "createdAt": str(row[2]),
                "firstLine": str(row[3]),
                "inputPreview": str(row[3]),
                "durationMs": 0,
                "fhirGenerated": bool(row[5]),
                "snomedComplete": bool(row[6]),
                "ownerUserId": str(row[4] or ""),
            }
        )
    return {
        "ok": True,
        "total": total,
        "limit": safe_limit,
        "offset": safe_offset,
        "includes_unassigned_fallback": include_unassigned_fallback,
        "threads": items,
    }


@app.get("/db/usage")
async def db_usage():
    tables = [
        {"name": "users", "purpose": "autenticação", "used_by": ["/auth/login"]},
        {"name": "pipeline_runs", "purpose": "estado final consolidado por run", "used_by": ["/pipeline/latest", "/threads"]},
        {"name": "pipeline_chunks", "purpose": "detalhe por chunk", "used_by": ["/pipeline/latest", "/threads"]},
        {"name": "pipeline_debug_runs", "purpose": "debug por execução", "used_by": ["/pipeline/debug/*"]},
        {"name": "pipeline_debug_events", "purpose": "debug por etapa/operação", "used_by": ["/pipeline/debug/*"]},
    ]
    try:
        import psycopg2
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"psycopg2 indisponível: {exc}") from exc

    database_url = _database_url_pipeline()
    try:
        conn = psycopg2.connect(database_url)
        try:
            with conn:
                with conn.cursor() as cur:
                    for table in tables:
                        table_name = table["name"]
                        cur.execute("SELECT to_regclass(%s);", (f"public.{table_name}",))
                        reg = cur.fetchone()
                        exists = bool(reg and reg[0])
                        table["exists"] = exists
                        if exists:
                            cur.execute(f"SELECT COUNT(*) FROM {table_name};")
                            count_row = cur.fetchone()
                            table["row_count"] = int(count_row[0]) if count_row else 0
                        else:
                            table["row_count"] = 0
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha no banco: {exc}") from exc

    return {"ok": True, "tables": tables}

@app.get("/stream")
async def stream(session_id: str, input: str):
    sid = normalize_session_id(session_id)
    # (opcional) força a pipeline
    # input = input + ("\n/pipeline_executar" if "/pipeline_executar" not in input else "")

    async def gen():
        state_in = {
            "messages": _to_human_messages(input),
            "session_id": sid,
            "clinical_text_raw": input,
        }
        async for chunk in agent.astream(state_in, config=cfg(sid)):
            yield f"data: {chunk}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/pipeline/latest")
async def pipeline_latest(session_id: str | None = None):
    sid = normalize_session_id(session_id) if session_id else None
    result = load_latest_pipeline_state(session_id=sid)
    if not result.get("ok"):
        reason = str(result.get("reason") or "unknown_error")
        if reason in {"not_found", "sqlite_db_not_found"}:
            raise HTTPException(status_code=404, detail=result)
        raise HTTPException(status_code=500, detail=result)
    return result


@app.get("/pipeline/status")
async def pipeline_status(session_id: str):
    sid = normalize_session_id(session_id)
    return get_session_status(sid)


@app.get("/pipeline/debug/latest")
async def pipeline_debug_latest(session_id: str | None = None):
    sid = normalize_session_id(session_id) if session_id else None
    result = load_latest_debug_run(session_id=sid)
    if not result.get("ok"):
        reason = str(result.get("reason") or "unknown_error")
        if reason == "not_found":
            raise HTTPException(status_code=404, detail=result)
        raise HTTPException(status_code=500, detail=result)
    return result


@app.get("/pipeline/debug/runs")
async def pipeline_debug_runs(session_id: str | None = None, limit: int = 20, offset: int = 0):
    sid = normalize_session_id(session_id) if session_id else None
    result = list_debug_runs(session_id=sid, limit=limit, offset=offset)
    if not result.get("ok"):
        raise HTTPException(status_code=500, detail=result)
    return result


@app.get("/pipeline/debug/events")
async def pipeline_debug_events(
    run_id: int | None = None,
    session_id: str | None = None,
    limit: int = 200,
    offset: int = 0,
):
    sid = normalize_session_id(session_id) if session_id else None
    result = list_debug_events(run_id=run_id, session_id=sid, limit=limit, offset=offset)
    if not result.get("ok"):
        raise HTTPException(status_code=500, detail=result)
    return result
