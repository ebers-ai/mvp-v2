from __future__ import annotations

import os
import re
import unicodedata
from typing import Any

from langchain_core.messages import HumanMessage

from .prompts import INTL_CLINICAL_TERMS_PROMPT_TEMPLATE


MEDICAL_DICT = {
    "HDA": "História da Doença Atual",
    "HMA": "História da Moléstia Atual",
    "ACV": "Aparelho Cardiovascular",
    "AR": "Aparelho Respiratório",
    "ABD": "Abdome",
    "MV+": "Murmúrio Vesicular presente",
    "RA": "Ruídos Adventícios",
    "SS": "Sem Sopro",
    "O": "Objetivo",
    "S": "Subjetivo",
    "A": "Avaliação",
    "P": "Plano",
}

KNOWN_CLINICAL_TERMS = [
    "dor abdominal",
    "dor epigástrica",
    "febre",
    "vômitos",
    "vomitos",
    "náusea",
    "nausea",
    "edema",
    "diarreia",
    "dispneia",
    "tosse",
    "hipertensão",
    "hipertensao",
    "diabetes",
    "creatinina",
    "hemoglobina",
    "leucócitos",
    "leucocitos",
]


def _llm():
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")), temperature=0.0, api_key=api_key)


def _strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _find_span_offsets(text: str, span: str) -> tuple[int, int] | None:
    if not text or not span:
        return None
    direct = text.find(span)
    if direct >= 0:
        return direct, direct + len(span)
    lowered = text.lower().find(span.lower())
    if lowered >= 0:
        return lowered, lowered + len(span)
    haystack = _strip_accents(text).lower()
    needle = _strip_accents(span).lower()
    folded = haystack.find(needle)
    if folded >= 0:
        return folded, folded + len(span)
    return None


def expand_medical_terms(text: str) -> dict[str, Any]:
    original = str(text or "")
    normalized = original
    alternatives: list[str] = []
    confidence = 0.75
    for short, long in sorted(MEDICAL_DICT.items(), key=lambda item: len(item[0]), reverse=True):
        pattern = r"(?<!\w)" + re.escape(short) + r"(?!\w)"
        if re.search(pattern, normalized):
            normalized = re.sub(pattern, long, normalized)
            confidence = 0.9
            alternatives.append(long)
    return {
        "original_text": original,
        "normalized_text": normalized,
        "expanded_abbreviations": alternatives,
        "confidence": confidence,
        "alternatives": [],
    }


def _parse_concept_line(line: str) -> tuple[str, str | None]:
    line = re.sub(r"^\s*\d+[\.\)\-\s]+", "", str(line or "")).strip()
    if not line:
        return "", None
    if "|" not in line:
        return line.strip(), None
    concept, source = line.split("|", 1)
    return concept.strip().strip("`'\" "), source.strip().strip("`'\" ")


def anchor_concepts_to_text(text: str, raw_concepts: str) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    for raw_line in str(raw_concepts or "").splitlines():
        concept, source_span = _parse_concept_line(raw_line)
        record = {"raw_line": raw_line, "concept": concept, "source_span": source_span, "accepted": False, "reason": None}
        if not concept:
            record["reason"] = "empty_concept"
            rejected.append(record)
            audit.append(record)
            continue
        if not source_span:
            record["reason"] = "missing_source_span"
            rejected.append(record)
            audit.append(record)
            continue
        offsets = _find_span_offsets(text, source_span)
        if offsets is None:
            record["reason"] = "source_span_not_found"
            rejected.append(record)
            audit.append(record)
            continue
        start, end = offsets
        accepted_record = {
            "concept": concept,
            "raw_line": raw_line,
            "source_span": {"text": text[start:end], "start": start, "end": end},
        }
        record.update({"accepted": True, "source_span": accepted_record["source_span"]})
        accepted.append(accepted_record)
        audit.append(record)
    return {"concepts_text": "\n".join(item["concept"] for item in accepted), "accepted": accepted, "rejected": rejected, "audit": audit}


def intl_clinical_terms(text: str, max_terms: int = 8) -> str:
    llm = _llm()
    if llm is not None:
        try:
            prompt = INTL_CLINICAL_TERMS_PROMPT_TEMPLATE.format(text=text, max_terms=max_terms)
            return str(llm.invoke([HumanMessage(content=prompt)]).content or "").strip()
        except Exception:
            pass
    lower_folded = _strip_accents(str(text or "")).lower()
    lines: list[str] = []
    for term in KNOWN_CLINICAL_TERMS:
        if len(lines) >= max_terms:
            break
        folded_term = _strip_accents(term).lower()
        index = lower_folded.find(folded_term)
        if index >= 0:
            span = str(text)[index:index + len(term)]
            lines.append(f"{term} | {span}")
    return "\n".join(lines)


def search_snomed(concept: str) -> list[dict[str, Any]]:
    if os.getenv("SNOMED_VECTOR_DB", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        return []
    database_url = os.getenv("DATABASE_URL_VECTOR", "").strip()
    if not database_url:
        return []
    try:
        import numpy as np
        import psycopg2
        from psycopg2 import sql
        from sentence_transformers import SentenceTransformer
    except Exception:
        return []
    try:
        model_name = os.getenv("SNOMED_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
        table = os.getenv("SNOMED_VECTOR_TABLE", "snomed_vectors")
        model = SentenceTransformer(model_name)
        emb = model.encode([concept], convert_to_numpy=True).astype(np.float32)[0]
        vector_literal = "[" + ",".join(f"{float(v):.8f}" for v in emb.tolist()) + "]"
        conn = psycopg2.connect(database_url, connect_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute(
                sql.SQL("SELECT concept_id FROM {table} ORDER BY embedding <=> %s::vector LIMIT 1").format(table=sql.Identifier(table)),
                (vector_literal,),
            )
            rows = cur.fetchall()
            return [{"conceptId": row[0]} for row in rows]
        finally:
            conn.close()
    except Exception:
        return []

