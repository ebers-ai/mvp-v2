import os
import numpy as np
import psycopg2
from sentence_transformers import SentenceTransformer

# -------------------------------------------------
# Config
# -------------------------------------------------
DATABASE_URL = os.environ["DATABASE_URL"]

_ST_MODEL: SentenceTransformer | None = None


def get_st_model() -> SentenceTransformer:
    global _ST_MODEL
    if _ST_MODEL is None:
        _ST_MODEL = SentenceTransformer(
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
        )
    return _ST_MODEL


def _embed_query(text: str) -> np.ndarray:
    model = get_st_model()
    vec = model.encode([text], convert_to_numpy=True).astype(np.float32)
    return vec  # shape (1, 384)


def search_snomed_embeddings(
    embeddings: np.ndarray,
    k: int = 10,
    distance_threshold: float | None = None,
):
    if embeddings.ndim == 2:
        embeddings = embeddings[0]

    conn = psycopg2.connect(DATABASE_URL)
    cur = conn.cursor()

    if distance_threshold is None:
        cur.execute(
            """
            SELECT concept_id
            FROM snomed_vectors
            ORDER BY embedding <=> %s
            LIMIT %s
            """,
            (embeddings.tolist(), k),
        )
    else:
        cur.execute(
            """
            SELECT concept_id
            FROM snomed_vectors
            WHERE (embedding <=> %s) <= %s
            ORDER BY embedding <=> %s
            LIMIT %s
            """,
            (embeddings.tolist(), distance_threshold, embeddings.tolist(), k),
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
