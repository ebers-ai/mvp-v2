from pathlib import Path
import faiss
import pandas as pd
import numpy as np

INDEX_PATH = Path("data/vectors/snomed_ivf.index")
CONCEPTS_PATH = Path("data/vectors/snomed_concepts.csv")

_FAISS_INDEX = None
_CONCEPTS_DF: pd.DataFrame | None = None


def get_faiss_index():
    """Carrega o índice FAISS sob demanda (lazy) e mantém em cache."""
    global _FAISS_INDEX
    if _FAISS_INDEX is None:
        print("[FAISS] Carregando índice SNOMED...")
        # tenta usar mmap para não jogar tudo pra RAM de uma vez
        flags = getattr(faiss, "IO_FLAG_MMAP", 0)
        _FAISS_INDEX = faiss.read_index(str(INDEX_PATH), flags)
        print("[FAISS] Índice carregado.")
    return _FAISS_INDEX


def get_concepts_df() -> pd.DataFrame:
    """Carrega o CSV de conceitos apenas uma vez."""
    global _CONCEPTS_DF
    if _CONCEPTS_DF is None:
        print("[SNOMED] Carregando conceitos...")
        _CONCEPTS_DF = pd.read_csv(CONCEPTS_PATH)
        print("[SNOMED] Conceitos carregados.")
    return _CONCEPTS_DF


def search_snomed(embeddings: np.ndarray, top_k: int = 10):
    """
    Busca no índice SNOMED usando os embeddings já calculados.
    `embeddings` deve ser shape (1, dim) ou (n, dim), dtype float32.
    """
    index = get_faiss_index()
    vecs = embeddings.astype("float32", copy=False)
    D, I = index.search(vecs, top_k)

    df = get_concepts_df()

    results: list[dict] = []
    for row_idx, (d_row, i_row) in enumerate(zip(D, I)):
        row_res = []
        for dist, idx in zip(d_row, i_row):
            if idx < 0 or idx >= len(df):
                continue
            rec = df.iloc[int(idx)]
            row_res.append(
                {
                    "conceptId": rec.get("conceptId"),
                    "term": rec.get("term"),
                    "distance": float(dist),
                }
            )
        results.append(row_res)

    # se você esperava uma lista plana, pode achatar aqui
    return results
