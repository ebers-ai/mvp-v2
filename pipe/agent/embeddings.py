import os
import numpy as np
import psycopg2
from psycopg2 import sql
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

load_dotenv()
# -------------------------------------------------
# Config
# -------------------------------------------------
DATABASE_URL_VECTOR = os.getenv("DATABASE_URL_VECTOR", "")
SNOMED_EMBED_MODEL = os.getenv(
    "SNOMED_EMBED_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
SNOMED_VECTOR_TABLE = os.getenv("SNOMED_VECTOR_TABLE", "snomed_vectors")

_ST_MODEL: SentenceTransformer | None = None


def _is_vector_db_enabled() -> bool:
    return (os.getenv("SNOMED_VECTOR_DB", "true") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _vector_db_connect_timeout() -> int:
    raw = (os.getenv("SNOMED_DB_CONNECT_TIMEOUT") or "5").strip()
    try:
        return max(1, min(30, int(raw)))
    except ValueError:
        return 5


def get_st_model() -> SentenceTransformer:
    global _ST_MODEL
    if _ST_MODEL is None:
        _ST_MODEL = SentenceTransformer(SNOMED_EMBED_MODEL)
    return _ST_MODEL


def _embed_query(text: str) -> np.ndarray:
    model = get_st_model()
    vec = model.encode([text], convert_to_numpy=True).astype(np.float32)
    return vec  # shape (1, 384)


def _to_pgvector_literal(embeddings: np.ndarray) -> str:
    """
    Converte um vetor numpy para o literal esperado pelo pgvector:
    '[0.1,0.2,...]'.
    """
    if embeddings.ndim == 2:
        embeddings = embeddings[0]
    vals = embeddings.astype(np.float32).tolist()
    return "[" + ",".join(f"{float(v):.8f}" for v in vals) + "]"


def search_snomed_embeddings(
    embeddings: np.ndarray,
    k: int = 10,
    distance_threshold: float | None = None,
):
    if not _is_vector_db_enabled():
        return []

    if not DATABASE_URL_VECTOR:
        raise RuntimeError("DATABASE_URL_VECTOR deve estar configurada quando SNOMED_VECTOR_DB=true")

    if embeddings.ndim == 2:
        embeddings = embeddings[0]
    
    # Esta string virá formatada como '[v1, v2, ...]'
    vector_literal = _to_pgvector_literal(embeddings)

    conn = psycopg2.connect(DATABASE_URL_VECTOR, connect_timeout=_vector_db_connect_timeout())
    cur = conn.cursor()

    if distance_threshold is None:
        cur.execute(
            sql.SQL(
            """
            SELECT concept_id
            FROM {table}
            -- ADICIONADO ::vector AQUI
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
            ).format(table=sql.Identifier(SNOMED_VECTOR_TABLE)),
            (vector_literal, k),
        )
    else:
        cur.execute(
            sql.SQL(
            """
            SELECT concept_id
            FROM {table}
            -- ADICIONADO ::vector NOS TRÊS LOCAIS ABAIXO
            WHERE (embedding <=> %s::vector) <= %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
            ).format(table=sql.Identifier(SNOMED_VECTOR_TABLE)),
            (vector_literal, distance_threshold, vector_literal, k),
        )

    rows = cur.fetchall()

    cur.close()
    conn.close()

    return [
        {
            "conceptId": r[0],
        }
        for r in rows
    ]


def search_snomed_text(
    query: str,
    k: int = 10,
    distance_threshold: float | None = None,
):
    if not _is_vector_db_enabled():
        return []

    emb = _embed_query(query)
    return search_snomed_embeddings(
        embeddings=emb,
        k=k,
        distance_threshold=distance_threshold,
    )


def search_snomed(
    query: str | np.ndarray,
    k: int = 10,
    distance_threshold: float | None = None,
):
    if not _is_vector_db_enabled():
        return []

    if isinstance(query, str):
        return search_snomed_text(query, k=k, distance_threshold=distance_threshold)

    if isinstance(query, np.ndarray):
        return search_snomed_embeddings(
            query,
            k=k,
            distance_threshold=distance_threshold,
        )

    raise TypeError(
        f"search_snomed esperava str ou np.ndarray, recebeu {type(query)}"
    )
