"""Build SNOMED CT embeddings directly into a pgvector table.

This script matches the runtime linker in pipe.agent.embeddings: by default it
uses sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2, which produces
384-dimensional vectors.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit, urlunsplit


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_TABLE = "snomed_vectors"
FSN_TYPE_ID = "900000000000003001"

psycopg2: Any = None
sql: Any = None
execute_values: Any = None
SentenceTransformer: Any = None

csv.field_size_limit(sys.maxsize)


def load_env_file() -> None:
    try:
        from dotenv import load_dotenv
    except ModuleNotFoundError:
        return
    load_dotenv()


def import_runtime_deps() -> None:
    global SentenceTransformer, execute_values, psycopg2, sql
    try:
        import psycopg2 as psycopg2_module
        from psycopg2 import sql as sql_module
        from psycopg2.extras import execute_values as execute_values_func
        from sentence_transformers import SentenceTransformer as sentence_transformer_class
    except ModuleNotFoundError as exc:
        missing = exc.name or "dependency"
        raise RuntimeError(
            f"Missing dependency '{missing}'. Install project dependencies with: "
            "pip install -r requirements.txt"
        ) from exc

    psycopg2 = psycopg2_module
    sql = sql_module
    execute_values = execute_values_func
    SentenceTransformer = sentence_transformer_class


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _connect_timeout(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return min(parsed, 60)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Embed active SNOMED CT RF2 descriptions into a pgvector table."
    )
    parser.add_argument(
        "--description-file",
        type=Path,
        default=os.getenv("SNOMED_DESCRIPTION_FILE"),
        help=(
            "Path to sct2_Description_Snapshot-*.txt. "
            "Defaults to SNOMED_DESCRIPTION_FILE or auto-discovery under data/releases."
        ),
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL_VECTOR"),
        help="Vector database URL. Defaults to DATABASE_URL_VECTOR.",
    )
    parser.add_argument(
        "--table",
        default=os.getenv("SNOMED_VECTOR_TABLE", DEFAULT_TABLE),
        help=f"pgvector table name. Defaults to {DEFAULT_TABLE}.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("SNOMED_EMBED_MODEL", DEFAULT_MODEL),
        help=f"SentenceTransformer model. Defaults to {DEFAULT_MODEL}.",
    )
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=int(os.getenv("SNOMED_EMBED_BATCH_SIZE", "128")),
        help="Number of concepts encoded and inserted per batch.",
    )
    parser.add_argument(
        "--workers",
        type=_positive_int,
        default=int(os.getenv("SNOMED_EMBED_WORKERS", "1")),
        help="Number of CPU workers for embedding generation. Defaults to 1.",
    )
    parser.add_argument(
        "--limit",
        type=_positive_int,
        help="Optional concept limit for smoke tests.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate the target table before inserting embeddings.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip concepts already stored with the same embedding model and metadata.",
    )
    parser.add_argument(
        "--skip-index",
        action="store_true",
        help="Skip pgvector index creation.",
    )
    parser.add_argument(
        "--connect-timeout",
        type=_connect_timeout,
        default=int(os.getenv("SNOMED_DB_CONNECT_TIMEOUT", "5")),
        help="Postgres connection timeout in seconds. Defaults to SNOMED_DB_CONNECT_TIMEOUT or 5.",
    )
    return parser.parse_args()


def discover_description_file() -> Path | None:
    releases_dir = PROJECT_ROOT / "data" / "releases"
    patterns = [
        "SnomedCT_*RF2_*/**/Snapshot/Terminology/sct2_Description_Snapshot-*.txt",
        "**/sct2_Description_Snapshot-*.txt",
    ]
    for pattern in patterns:
        matches = sorted(releases_dir.glob(pattern))
        if matches:
            return matches[-1]
    return None


def resolve_description_file(path: Path | str | None) -> Path:
    candidate = Path(path).expanduser() if path else discover_description_file()
    if candidate is None:
        raise FileNotFoundError(
            "SNOMED RF2 description snapshot not found. Put the release under "
            "data/releases or pass --description-file."
        )
    candidate = candidate.resolve()
    if not candidate.exists():
        raise FileNotFoundError(f"SNOMED description file not found: {candidate}")
    return candidate


def redact_url(url: str) -> str:
    parts = urlsplit(url)
    if not parts.netloc or "@" not in parts.netloc:
        return url
    host = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit((parts.scheme, f"***:***@{host}", parts.path, parts.query, parts.fragment))


def load_active_concepts(description_file: Path, limit: int | None = None) -> list[tuple[int, str]]:
    concepts: dict[str, dict[str, list[str]]] = {}

    with description_file.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"active", "conceptId", "term", "typeId"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"RF2 description file is missing columns: {sorted(missing)}")

        for row in reader:
            if row.get("active") != "1":
                continue
            concept_id = (row.get("conceptId") or "").strip()
            term = (row.get("term") or "").strip()
            if not concept_id or not term:
                continue

            entry = concepts.setdefault(concept_id, {"fsn": [], "synonym": []})
            bucket = "fsn" if row.get("typeId") == FSN_TYPE_ID else "synonym"
            entry[bucket].append(term)

    rows: list[tuple[int, str]] = []
    for concept_id, entry in concepts.items():
        seen: set[str] = set()
        ordered_terms: list[str] = []
        for term in entry["fsn"] + entry["synonym"]:
            normalized = term.casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            ordered_terms.append(term)
        if ordered_terms:
            rows.append((int(concept_id), ". ".join(ordered_terms)))

    rows.sort(key=lambda item: item[0])
    return rows[:limit] if limit else rows


def batched(rows: list[tuple[int, str]], batch_size: int) -> Iterable[list[tuple[int, str]]]:
    for start in range(0, len(rows), batch_size):
        yield rows[start : start + batch_size]


def vector_literal(vector: Any) -> str:
    values = vector.astype("float32").tolist()
    return "[" + ",".join(f"{float(value):.8f}" for value in values) + "]"


def safe_index_name(table: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", table).strip("_") or "snomed_vectors"
    return f"{cleaned[:45]}_embedding_cosine_idx"


def ensure_table(conn, table: str, dimension: int, reset: bool) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {table} (
                    concept_id BIGINT PRIMARY KEY,
                    term_concat TEXT NOT NULL,
                    embedding vector({dimension}) NOT NULL,
                    embedding_model TEXT NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            ).format(
                table=sql.Identifier(table),
                dimension=sql.SQL(str(dimension)),
            )
        )
        cur.execute(
            sql.SQL("ALTER TABLE {table} ADD COLUMN IF NOT EXISTS term_concat TEXT").format(
                table=sql.Identifier(table)
            )
        )
        cur.execute(
            sql.SQL("ALTER TABLE {table} ADD COLUMN IF NOT EXISTS embedding_model TEXT").format(
                table=sql.Identifier(table)
            )
        )
        cur.execute(
            sql.SQL(
                "ALTER TABLE {table} ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
            ).format(table=sql.Identifier(table))
        )
        if reset:
            cur.execute(sql.SQL("TRUNCATE TABLE {table}").format(table=sql.Identifier(table)))
    conn.commit()


def upsert_batch(conn, table: str, batch: list[tuple[int, str]], embeddings: Any, model_name: str) -> None:
    records = [
        (concept_id, term_concat, vector_literal(vector), model_name)
        for (concept_id, term_concat), vector in zip(batch, embeddings, strict=True)
    ]
    statement = sql.SQL(
        """
        INSERT INTO {table} (concept_id, term_concat, embedding, embedding_model, updated_at)
        VALUES %s
        ON CONFLICT (concept_id) DO UPDATE SET
            term_concat = EXCLUDED.term_concat,
            embedding = EXCLUDED.embedding,
            embedding_model = EXCLUDED.embedding_model,
            updated_at = now()
        """
    ).format(table=sql.Identifier(table))
    with conn.cursor() as cur:
        execute_values(
            cur,
            statement.as_string(conn),
            records,
            template="(%s, %s, %s::vector, %s, now())",
            page_size=len(records),
        )
    conn.commit()


def create_index(conn, table: str) -> None:
    index_name = safe_index_name(table)
    try:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL(
                    "CREATE INDEX IF NOT EXISTS {index} ON {table} USING hnsw (embedding vector_cosine_ops)"
                ).format(
                    index=sql.Identifier(index_name),
                    table=sql.Identifier(table),
                )
            )
            cur.execute(sql.SQL("ANALYZE {table}").format(table=sql.Identifier(table)))
        conn.commit()
    except psycopg2.Error as exc:
        conn.rollback()
        print(f"[warn] Could not create HNSW index: {exc.pgerror or exc}")
        print("[warn] Trying IVFFlat fallback.")
        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        """
                        CREATE INDEX IF NOT EXISTS {index}
                        ON {table}
                        USING ivfflat (embedding vector_cosine_ops)
                        WITH (lists = 100)
                        """
                    ).format(
                        index=sql.Identifier(index_name),
                        table=sql.Identifier(table),
                    )
                )
                cur.execute(sql.SQL("ANALYZE {table}").format(table=sql.Identifier(table)))
            conn.commit()
        except psycopg2.Error as fallback_exc:
            conn.rollback()
            print(f"[warn] Could not create IVFFlat index: {fallback_exc.pgerror or fallback_exc}")
            print("[warn] Data was loaded. You can create a pgvector index manually later.")


def load_completed_concept_ids(conn, table: str, model_name: str) -> set[int]:
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                """
                SELECT concept_id
                FROM {table}
                WHERE embedding_model = %s
                  AND term_concat IS NOT NULL
                """
            ).format(table=sql.Identifier(table)),
            (model_name,),
        )
        return {int(row[0]) for row in cur.fetchall()}


def main() -> int:
    load_env_file()
    args = parse_args()

    if not args.database_url:
        raise RuntimeError("DATABASE_URL_VECTOR is required, or pass --database-url.")

    description_file = resolve_description_file(args.description_file)
    print(f"[1/5] Loading active SNOMED concepts from {description_file}", flush=True)
    rows = load_active_concepts(description_file, limit=args.limit)
    print(f"[ok] Loaded {len(rows)} concepts", flush=True)

    import_runtime_deps()

    print(f"[2/5] Loading embedding model: {args.model}", flush=True)
    model = SentenceTransformer(args.model)
    probe = model.encode(["clinical finding"], convert_to_numpy=True, normalize_embeddings=True)
    dimension = int(probe.shape[1])
    print(f"[ok] Embedding dimension: {dimension}", flush=True)

    pool = None
    conn = None
    print(f"[3/5] Connecting to vector database: {redact_url(args.database_url)}", flush=True)
    try:
        conn = psycopg2.connect(args.database_url, connect_timeout=args.connect_timeout)
        ensure_table(conn, args.table, dimension=dimension, reset=args.reset)
        if args.resume and not args.reset:
            completed_ids = load_completed_concept_ids(conn, args.table, args.model)
            if completed_ids:
                original_count = len(rows)
                rows = [row for row in rows if row[0] not in completed_ids]
                skipped = original_count - len(rows)
                print(f"[resume] Skipping {skipped}/{original_count} concepts already stored", flush=True)

        if args.workers > 1 and rows:
            print(f"[4/5] Starting {args.workers} CPU embedding workers", flush=True)
            pool = model.start_multi_process_pool(target_devices=["cpu"] * args.workers)

        print(f"[4/5] Encoding and upserting into {args.table}", flush=True)
        processed = 0
        total = len(rows)
        for batch in batched(rows, args.batch_size):
            texts = [term_concat for _, term_concat in batch]
            if pool is None:
                embeddings = model.encode(
                    texts,
                    batch_size=args.batch_size,
                    convert_to_numpy=True,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            else:
                embeddings = model.encode_multi_process(
                    texts,
                    pool,
                    batch_size=min(args.batch_size, 512),
                    chunk_size=max(1, len(texts) // args.workers),
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            embeddings = embeddings.astype("float32")
            upsert_batch(conn, args.table, batch, embeddings, args.model)
            processed += len(batch)
            print(f"  -> {processed}/{total}", flush=True)

        if args.skip_index:
            print("[5/5] Skipping index creation", flush=True)
        else:
            print("[5/5] Creating pgvector cosine index", flush=True)
            create_index(conn, args.table)

    finally:
        if conn is not None:
            conn.close()
        if pool is not None:
            model.stop_multi_process_pool(pool)

    print("[done] SNOMED embeddings are ready.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
