import os
import numpy as np
import psycopg2
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

load_dotenv()
# -------------------------------------------------
# Config
# -------------------------------------------------
DATABASE_URL_VECTOR = os.environ["DATABASE_URL_VECTOR"]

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
    if embeddings.ndim == 2:
        embeddings = embeddings[0]
    
    # Esta string virá formatada como '[v1, v2, ...]'
    vector_literal = _to_pgvector_literal(embeddings)

    conn = psycopg2.connect(DATABASE_URL_VECTOR)
    cur = conn.cursor()

    if distance_threshold is None:
        cur.execute(
            """
            SELECT concept_id
            FROM snomed_vectors
            -- ADICIONADO ::vector AQUI
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (vector_literal, k),
        )
    else:
        cur.execute(
            """
            SELECT concept_id
            FROM snomed_vectors
            -- ADICIONADO ::vector NOS TRÊS LOCAIS ABAIXO
            WHERE (embedding <=> %s::vector) <= %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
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
