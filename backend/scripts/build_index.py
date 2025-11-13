# -------------------------------
# 1. Pré-processamento do SNOMED CT + criação do índice FAISS (OpenAI embeddings)
# -------------------------------
import os
import math
import time
import numpy as np
import pandas as pd
import faiss

from typing import List
from openai import OpenAI
client = OpenAI()  # requer OPENAI_API_KEY

EMBED_MODEL = os.getenv("EMB_MODEL", "text-embedding-3-large")  # 3072D (ou "text-embedding-3-small" = 1536D)

# ---------- Funções utilitárias ----------
def embed_texts(texts: List[str], model: str = MODEL_EMB, batch_size: int = 256, sleep_s: float = 0.0) -> np.ndarray:
    """
    Gera embeddings em batches via OpenAI e retorna float32 np.ndarray [N, D].
    """
    out = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i+batch_size]
        # chamada à API
        resp = client.embeddings.create(model=model, input=batch)
        # extrai em ordem
        vecs = [item.embedding for item in resp.data]
        arr = np.array(vecs, dtype=np.float32)
        out.append(arr)
        if sleep_s > 0:
            time.sleep(sleep_s)
    return np.vstack(out) if out else np.zeros((0, 3072), dtype=np.float32)

def to_int64(series: pd.Series) -> np.ndarray:
    # conceptId do SNOMED é string numérica; convertemos para int64 para FAISS IDs.
    return series.astype(np.int64).to_numpy()

# ---------- Carregamento e preparação ----------
print("🔹 Carregando descrições ativas do SNOMED...")
desc = pd.read_csv(
    "../data/releases/SnomedCT_InternationalRF2_PRODUCTION_20250801T120000Z-20251102T150557Z-1-001/"
    "SnomedCT_InternationalRF2_PRODUCTION_20250801T120000Z/Snapshot/Terminology/"
    "sct2_Description_Snapshot-en_INT_20250801.txt",
    sep="\t", dtype=str
)
desc["active"] = desc["active"].astype(int)
desc = desc[desc["active"] == 1]

print(f"✅ Descrições ativas carregadas: {len(desc)} linhas")

# Dica: FSN primeiro, depois sinônimos, melhora a “âncora” semântica
# Se tiver a coluna 'typeId' (FSN vs Synonym), poderíamos ordenar — aqui apenas concatenamos.
print("🔹 Agrupando termos por conceito (FSN/sinônimos no mesmo texto)...")
concept_groups = (
    desc.groupby("conceptId")["term"]
    .apply(lambda x: ". ".join(str(t) for t in dict.fromkeys([t for t in x if pd.notna(t)])))  # remove duplicatas mantendo ordem
    .reset_index()
    .rename(columns={"term": "term_concat"})
)

N = len(concept_groups)
print(f"✅ Total de conceitos únicos: {N}")

# ---------- Dimensão por modelo ----------
# text-embedding-3-large -> 3072 | text-embedding-3-small -> 1536
dimension = 3072 if "3-large" in MODEL_EMB else (1536 if "3-small" in MODEL_EMB else 3072)

# ---------- Índice FAISS: IVF + Inner Product (cosine com normalize_L2) ----------
nlist = max(100, int(math.sqrt(N)))  # heurística inicial
print(f"🔹 Criando índice IVF (nlist={nlist}, dim={dimension}) com métrica Inner Product (cosine)...")
quantizer = faiss.IndexFlatIP(dimension)
index_ivf = faiss.IndexIVFFlat(quantizer, dimension, nlist, faiss.METRIC_INNER_PRODUCT)

# ---------- Treino do índice ----------
print("🔹 Treinando índice com amostra de termos...")
sample_size = min(5000, N)
sample_terms = concept_groups["term_concat"].sample(n=sample_size, random_state=42).tolist()
sample_emb = embed_texts(sample_terms, model=MODEL_EMB, batch_size=128)
# Normalização L2 para usar IP como cosine
faiss.normalize_L2(sample_emb)
index_ivf.train(sample_emb)
print("✅ Índice treinado com sucesso")

# ---------- Adição em batches (com IDs = conceptId) ----------
print("🔹 Gerando embeddings e adicionando vetores ao índice em batches...")
batch_size = 128
total_batches = (N + batch_size - 1) // batch_size
concept_ids_np = to_int64(concept_groups["conceptId"])

for b in range(0, N, batch_size):
    sl = slice(b, b + batch_size)
    batch_terms = concept_groups["term_concat"].iloc[sl].tolist()
    # Embeddings
    batch_emb = embed_texts(batch_terms, model=MODEL_EMB, batch_size=128)
    # Normalize para cosine
    faiss.normalize_L2(batch_emb)
    # IDs dos vetores = conceptId
    batch_ids = concept_ids_np[sl]
    index_ivf.add_with_ids(batch_emb, batch_ids)
    print(f"📌 Processado batch {b//batch_size + 1} / {total_batches} (itens {b}–{min(b+batch_size, N)-1})")

# Ajuste de recall x latência
index_ivf.nprobe = 16
print(f"🔧 nprobe definido para {index_ivf.nprobe}")

# ---------- Persistência ----------
print("🔹 Salvando índice e metadados...")
vectors_dir = "../data/vectors"
os.makedirs(vectors_dir, exist_ok=True)

faiss.write_index(index_ivf, os.path.join(vectors_dir, "snomed_ivf_ip.index"))
# Salve o mapeamento e texto agregado para auditoria/depuração
concept_groups.to_csv(os.path.join(vectors_dir, "snomed_concepts.csv"), index=False)

# (Opcional) salvar config do índice para reuso
with open(os.path.join(vectors_dir, "snomed_index_config.txt"), "w", encoding="utf-8") as f:
    f.write(f"model={MODEL_EMB}\n")
    f.write(f"dimension={dimension}\n")
    f.write(f"nlist={nlist}\n")
    f.write(f"nprobe={index_ivf.nprobe}\n")
    f.write(f"N={N}\n")

print("✅ Índice e conceitos salvos com sucesso!")
