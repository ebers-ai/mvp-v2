import csv
import faiss
import psycopg2
from pathlib import Path
from io import StringIO

# ---------------------------
# CONFIG
# ---------------------------
BACKEND_DIR = Path(__file__).resolve().parents[1]

FAISS_INDEX_PATH = BACKEND_DIR / "data" / "vectors" / "snomed_ivf.index"
CSV_PATH = BACKEND_DIR / "data" / "vectors" / "snomed_concepts.csv"

DATABASE_URL = "postgres://postgres:WOKsTqEC-XnrM8BqyWSeR.k227sq-UQE@interchange.proxy.rlwy.net:29985/railway"

BATCH_SIZE = 10000  # só para leitura do FAISS

# ---------------------------
# LOAD FAISS
# ---------------------------
print("[1/4] Carregando índice FAISS...")
index = faiss.read_index(str(FAISS_INDEX_PATH))
ntotal = index.ntotal
print(f"[OK] FAISS carregado com {ntotal} vetores")

# ---------------------------
# LOAD CONCEPT IDS
# ---------------------------
print("[2/4] Lendo conceptIds do CSV...")
concept_ids = []

with open(CSV_PATH, newline="", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        concept_ids.append(int(row["conceptId"]))

assert len(concept_ids) == ntotal
print("[OK] CSV alinhado com FAISS")

# ---------------------------
# CONNECT DB
# ---------------------------
print("[3/4] Conectando ao Postgres...")
conn = psycopg2.connect(DATABASE_URL)
cur = conn.cursor()

# ---------------------------
# BULK COPY
# ---------------------------
print("[4/4] Inserindo vetores com COPY (rápido)...")

buffer = StringIO()

for start in range(0, ntotal, BATCH_SIZE):
    end = min(start + BATCH_SIZE, ntotal)
    vectors = index.reconstruct_n(start, end - start)

    for i in range(start, end):
        vec = vectors[i - start]
        buffer.write(
            f"{concept_ids[i]}\t{vec.tolist()}\n"
        )

    buffer.seek(0)

    cur.copy_from(
        buffer,
        "snomed_vectors",
        columns=("concept_id", "embedding"),
    )

    conn.commit()
    buffer.truncate(0)
    buffer.seek(0)

    print(f"  -> Inseridos {end}/{ntotal}")

cur.close()
conn.close()
print("🎉 Ingestão concluída com COPY")
