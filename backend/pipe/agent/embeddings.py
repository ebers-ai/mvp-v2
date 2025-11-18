# pipe/agent/embeddings.py
from pathlib import Path

import faiss
import pandas as pd
import numpy as np
from sentence_transformers import SentenceTransformer

# -------------------------------------------------
# Configuração de caminhos (opção antiga)
# -------------------------------------------------
# Este arquivo está em: backend/pipe/agent/embeddings.py
# Então parents[2] = backend
BACKEND_DIR = Path(__file__).resolve().parents[2]

INDEX_PATH = BACKEND_DIR / "data" / "vectors" / "snomed_ivf.index"
CONCEPTS_PATH = BACKEND_DIR / "data" / "vectors" / "snomed_concepts.csv"

_FAISS_INDEX = None
_CONCEPTS_DF: pd.DataFrame | None = None
_ST_MODEL: SentenceTransformer | None = None


def get_faiss_index():
    """Carrega o índice FAISS sob demanda (lazy) e mantém em cache."""
    global _FAISS_INDEX
    if _FAISS_INDEX is None:
        print(f"[FAISS] Carregando índice SNOMED em: {INDEX_PATH}")
        flags = getattr(faiss, "IO_FLAG_MMAP", 0)
        _FAISS_INDEX = faiss.read_index(str(INDEX_PATH), flags)
        print("[FAISS] Índice carregado.")
    return _FAISS_INDEX


def get_concepts_df() -> pd.DataFrame:
    """
    Carrega o CSV de conceitos apenas uma vez.

    IMPORTANTE: aqui NÃO usamos conceptId como índice.
    Mantemos o DataFrame como no código antigo, pois o índice FAISS
    foi criado com IDs = posição da linha (0..N-1), e não com conceptId.
    """
    global _CONCEPTS_DF
    if _CONCEPTS_DF is None:
        print(f"[SNOMED] Carregando conceitos de: {CONCEPTS_PATH}")
        df = pd.read_csv(CONCEPTS_PATH)
        _CONCEPTS_DF = df
        print("[SNOMED] Conceitos carregados.")
    return _CONCEPTS_DF


def get_st_model() -> SentenceTransformer:
    """Carrega o modelo SentenceTransformer usado para gerar o índice antigo."""
    global _ST_MODEL
    if _ST_MODEL is None:
        print("[Embeddings] Carregando modelo SentenceTransformer...")
        # Use aqui o MESMO modelo que você usou para gerar snomed_ivf.index
        _ST_MODEL = SentenceTransformer(
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
        )
        print("[Embeddings] Modelo carregado.")
    return _ST_MODEL


def _embed_query(text: str) -> np.ndarray:
    """
    Gera embedding de um único texto.

    Shape: (1, dim), dtype float32.

    NÃO normaliza L2 aqui, pois estamos seguindo o comportamento do
    índice antigo (como ele foi criado originalmente).
    """
    model = get_st_model()
    vec = model.encode([text], convert_to_numpy=True).astype(np.float32)
    # vec já está com shape (1, dim)
    return vec


def search_snomed_embeddings(
    embeddings: np.ndarray,
    k: int = 10,
    min_score: float | None = None,  # mantido por compat, mas NÃO usado
):
    """
    Busca no índice SNOMED usando embeddings já calculados (opção antiga).

    - embeddings: shape (1, dim) ou (n, dim), float32
    - k: top-k resultados
    - min_score: parâmetro mantido só por compatibilidade (não aplicado)
    """
    index = get_faiss_index()
    df = get_concepts_df()

    vecs = embeddings.astype("float32", copy=False)
    # NÃO normalizamos aqui, seguimos o índice original

    D, I = index.search(vecs, k)

    all_results: list[list[dict]] = []

    for d_row, i_row in zip(D, I):
        row_res: list[dict] = []
        for dist, idx in zip(d_row, i_row):
            if idx < 0 or idx >= len(df):
                continue

            rec = df.iloc[int(idx)]
            row_res.append(
                {
                    "conceptId": rec.get("conceptId"),
                    "term": rec.get("term") or rec.get("term_concat"),
                    "distance": float(dist),
                }
            )
        all_results.append(row_res)

    if len(all_results) == 1:
        return all_results[0]
    return all_results


def search_snomed_text(
    query: str,
    k: int = 10,
    min_score: float | None = None,  # ignorado, mantido por compat
):
    """
    Interface simples: recebe texto clínico/termo e faz:
    - embedding com o MESMO modelo usado no índice antigo
    - busca no FAISS
    """
    emb = _embed_query(query)
    return search_snomed_embeddings(embeddings=emb, k=k, min_score=min_score)


def search_snomed(
    query: str | np.ndarray,
    k: int = 10,
    distance_threshold: float | None = None,
):
    """
    Fachada compatível com o nome antigo `search_snomed`.

    - Se `query` for str: busca por texto clínico/termo.
    - Se `query` for np.ndarray: usa embeddings diretamente.
    - `k`: top-k resultados.
    - `distance_threshold`: ignorado (mantido só para compatibilidade).
    """
    # Por enquanto NÃO aplicamos filtro por distância, para não quebrar
    # a semântica do índice antigo (não sabemos se é L2 ou IP).
    if isinstance(query, str):
        return search_snomed_text(query, k=k, min_score=None)

    if isinstance(query, np.ndarray):
        return search_snomed_embeddings(query, k=k, min_score=None)

    raise TypeError(
        f"search_snomed esperava str ou np.ndarray, recebeu {type(query)}"
    )
