from __future__ import annotations

import os
from typing import Any

"""Codificação SNOMED CT por similaridade de embedding - porta reduzida de
pipe/agent/embeddings.py (usado por pipe/agent/workflow.py na pipeline legada).
Microsserviços não podem importar pipe.agent (ver
tests/test_services_runner.py:test_new_services_do_not_import_legacy_agent),
então esta é uma cópia, não um import direto - mesmo motivo por trás de
pipe/ai_extraction/agent/context_lexicon.py.

Mesmo modelo, mesma tabela pgvector, mesma métrica de distância do original,
com duas correções em relação à cópia anterior: o modelo agora é cacheado num
singleton por processo (antes recarregava a cada chamada - custo de segundos
por entidade), e a distância/termo do candidato agora são selecionados e
devolvidos, não descartados.
"""

_SNOMED_ENABLED_VALUES = {"1", "true", "yes", "on"}
_ST_MODEL: Any = None


def is_vector_search_configured() -> bool:
    """Checa as duas condições que search_snomed exige pra fazer uma busca de
    verdade - usado pelo nó do grafo pra distinguir "busca desligada" de
    "buscou e não achou candidato", que hoje colapsam no mesmo motivo
    genérico."""
    enabled = os.getenv("SNOMED_VECTOR_DB", "false").strip().lower() in _SNOMED_ENABLED_VALUES
    if not enabled:
        return False
    return bool(os.getenv("DATABASE_URL_VECTOR", "").strip())


def _primary_term(term_concat: str) -> str:
    """O loader (scripts/build_snomed_pgvector.py) concatena termo(s) FSN
    seguidos dos sinônimos com ". " - o primeiro segmento é sempre um termo
    FSN quando existe algum, ou o único termo disponível caso contrário."""
    if not term_concat:
        return ""
    first, _, _ = term_concat.partition(". ")
    return first.strip()


def _get_st_model(model_name: str):
    global _ST_MODEL
    if _ST_MODEL is None:
        from sentence_transformers import SentenceTransformer

        _ST_MODEL = SentenceTransformer(model_name)
    return _ST_MODEL


def search_snomed(concept: str) -> list[dict[str, Any]]:
    if not is_vector_search_configured():
        return []
    try:
        import numpy as np
        import psycopg2
        from psycopg2 import sql
    except Exception:
        return []
    try:
        model_name = os.getenv("SNOMED_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
        table = os.getenv("SNOMED_VECTOR_TABLE", "snomed_vectors")
        model = _get_st_model(model_name)
        emb = model.encode([concept], convert_to_numpy=True).astype(np.float32)[0]
        vector_literal = "[" + ",".join(f"{float(v):.8f}" for v in emb.tolist()) + "]"
        conn = psycopg2.connect(os.getenv("DATABASE_URL_VECTOR", "").strip(), connect_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute(
                sql.SQL(
                    "SELECT concept_id, term_concat, embedding <=> %s::vector AS distance "
                    "FROM {table} ORDER BY embedding <=> %s::vector LIMIT 1"
                ).format(table=sql.Identifier(table)),
                (vector_literal, vector_literal),
            )
            rows = cur.fetchall()
            return [
                {
                    "conceptId": row[0],
                    "term": _primary_term(row[1] or ""),
                    "matched_term": row[1] or "",
                    "distance": float(row[2]) if row[2] is not None else None,
                }
                for row in rows
            ]
        finally:
            conn.close()
    except Exception:
        return []
