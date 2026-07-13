# SNOMED vector DB

Este fluxo carrega o snapshot RF2 do SNOMED CT direto no Postgres/pgvector usado
pelo linker em `pipe/agent/embeddings.py`.

## Fonte

Baixe a release RF2 do SNOMED CT e deixe o arquivo de descricoes em um destes
caminhos:

```text
data/releases/.../Snapshot/Terminology/sct2_Description_Snapshot-*.txt
```

ou informe o caminho explicitamente com `--description-file`.

## Configuracao

No `.env`, ligue a busca e aponte para o banco vetorial:

```bash
SNOMED_VECTOR_DB=true
DATABASE_URL_VECTOR=postgresql://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require
SNOMED_VECTOR_TABLE=snomed_vectors
SNOMED_EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

O modelo acima gera embeddings 384D, que e o mesmo padrao usado em runtime.

## Carga

Smoke test com poucos conceitos:

```bash
python scripts/build_snomed_pgvector.py --limit 100 --skip-index
```

Carga completa:

```bash
python scripts/build_snomed_pgvector.py --reset
```

Se a release nao estiver em `data/releases`, use:

```bash
python scripts/build_snomed_pgvector.py \
  --description-file /caminho/para/sct2_Description_Snapshot-en_INT_YYYYMMDD.txt \
  --reset
```

O script cria a extensao `vector`, a tabela `snomed_vectors`, faz upsert dos
conceitos ativos e tenta criar um indice cosine HNSW. Se HNSW nao estiver
disponivel, tenta IVFFlat.
