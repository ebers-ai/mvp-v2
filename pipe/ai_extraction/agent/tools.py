from __future__ import annotations

import os
import re
import unicodedata
from typing import Any

from langchain.tools import tool
from langchain_core.messages import HumanMessage
from langchain_core.prompts import ChatPromptTemplate

from .prompts import CATEGORIZE_PROMPT_TEMPLATE, INTL_CLINICAL_TERMS_PROMPT_TEMPLATE, NORMALIZE_PROMPT


NEGATION_CUES = ("nega", "negou", "sem", "não apresenta", "nao apresenta", "ausente", "afebril", "indolor")
UNCERTAINTY_CUES = ("possível", "possivel", "suspeita", "provável", "provavel", "sugere")
HISTORICAL_CUES = ("prévio", "previo", "história de", "historia de", "passado")
TARGET_CONCEPT_CATEGORIES = {"Clinical", "Diagnostics"}

MEDICAL_DICT = {
    "S": "Subjetivo",
    "O": "Objetivo",
    "A": "Avaliação",
    "P": "Plano",
    "I": "Impressão/Intervenção",
    "HDA": "Hemorragia Digestiva Alta",
    "HDP": "História Patológica Pregressa",
    "HDB": "Hemorragia Digestiva Baixa",
    "BEG": "Bom Estado Geral",
    "LOC": "Lúcido e Orientado no Tempo e Espaço",
    "MUC": "Mucosas Úmidas e Coradas",
    "PAS": "Pressão Arterial Sistólica",
    "PAD": "Pressão Arterial Diastólica",
    "FC": "Frequência Cardíaca",
    "FR": "Frequência Respiratória",
    "Sat O2": "Saturação de Oxigênio",
    "ACV": "Aparelho Cardiovascular",
    "AR": "Aparelho Respiratório",
    "ABD": "Abdome",
    "MV+": "Murmúrio Vesicular presente",
    "RA": "Ruídos Adventícios",
    "SS": "Sem Sopro",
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

_NUMBERING_RE = re.compile(r"^\s*\d+[\.\)\-\s]+")
_GENERIC_FALLBACKS = {
    "clinical finding (finding)",
    "clinical finding",
}


def _llm():
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")), temperature=0.0, api_key=api_key)


def _strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _clean_piece(value: str) -> str:
    value = (value or "").strip()
    value = value.strip("`'\" ")
    return value.strip()


def _clean_concept(value: str) -> str:
    value = _NUMBERING_RE.sub("", value or "").strip()
    value = re.sub(r"\s+", " ", value)
    return _clean_piece(value)


def _parse_concept_line(line: str) -> tuple[str, str | None]:
    line = _NUMBERING_RE.sub("", line or "").strip()
    if not line:
        return "", None
    if "|" not in line:
        return _clean_concept(line), None
    concept_part, source_part = line.split("|", 1)
    source_part = source_part.strip()
    if re.match(r"^(source|span|evidence|fonte)\s*[:=]", source_part, flags=re.I):
        source_part = re.split(r"[:=]", source_part, maxsplit=1)[1]
    return _clean_concept(concept_part), _clean_piece(source_part)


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


def _normalize_prompt(text: str) -> str:
    if "{text}" in NORMALIZE_PROMPT:
        return NORMALIZE_PROMPT.format(text=text)
    return f"{NORMALIZE_PROMPT}\n\nTexto para processar:\n{text}\n\nTexto resultante:"


@tool("infer_clinical_category")
def infer_clinical_category(text: str) -> dict[str, Any]:
    """
    Classifica localmente um segmento para decidir se conceitos clínicos devem ser extraídos.
    Não é mais uma etapa separada da pipeline.
    """
    text = str(text or "")
    llm = _llm()
    if llm is not None:
        try:
            prompt = ChatPromptTemplate.from_template(CATEGORIZE_PROMPT_TEMPLATE)
            response = (prompt | llm).invoke({"text": text})
            category = str(response.content or "").strip().splitlines()[0].replace("*", "")
            if category:
                return {"clinical_category": category, "confidence": 0.86}
        except Exception:
            pass

    lower = text.lower()
    if any(token in lower for token in ("hb", "leuco", "creatinina", "sódio", "sodio", "exame", "tc ", "rx ")):
        return {"clinical_category": "Diagnostics", "confidence": 0.72}
    if any(token in lower for token in ("prescrito", "mg", "vancomicina", "dipirona", "antibiótico", "antibiotico")):
        return {"clinical_category": "Medications", "confidence": 0.72}
    if any(token in lower for token in ("agendar", "encaminhar", "retorno", "solicito")):
        return {"clinical_category": "Workflow", "confidence": 0.66}
    if not lower.strip():
        return {"clinical_category": "Non-Clinical", "confidence": 0.9}
    return {"clinical_category": "Clinical", "confidence": 0.68}


@tool("expand_medical_terms")
def expand_medical_terms(text: str) -> dict[str, Any]:
    """
    Normaliza um segmento clínico expandindo abreviações antes da extração de conceitos.
    Retorna metadados para auditoria no humano no loop.
    """
    original = str(text or "")
    normalized = original
    alternatives: list[str] = []
    confidence = 0.75

    clean_text = original.strip().replace(":", "")
    if clean_text in MEDICAL_DICT:
        normalized = MEDICAL_DICT[clean_text]
        alternatives.append(normalized)
        confidence = 0.9
    else:
        for short, long in sorted(MEDICAL_DICT.items(), key=lambda item: len(item[0]), reverse=True):
            pattern = r"(?<!\w)" + re.escape(short) + r"(?!\w)"
            if re.search(pattern, normalized):
                normalized = re.sub(pattern, long, normalized)
                confidence = 0.9
                alternatives.append(long)

    llm = _llm()
    if llm is not None and original.strip():
        try:
            response = llm.invoke([HumanMessage(content=_normalize_prompt(original))])
            content = response.content or ""
            if isinstance(content, list):
                content = "".join(str(item) for item in content)
            candidate = str(content).strip()
            if candidate:
                normalized = candidate
                confidence = max(confidence, 0.86)
        except Exception:
            pass

    return {
        "original_text": original,
        "normalized_text": normalized,
        "expanded_abbreviations": alternatives,
        "confidence": confidence,
        "alternatives": [],
    }


@tool("intl_clinical_terms")
def intl_clinical_terms(text: str, max_terms: int = 8) -> str:
    """
    Identifica termos clínicos internacionais, estilo SNOMED CT,
    ancorados literalmente no texto normalizado.
    """
    if not isinstance(text, str) or not text.strip():
        return ""

    llm = _llm()
    if llm is not None:
        try:
            prompt = INTL_CLINICAL_TERMS_PROMPT_TEMPLATE.format(text=text, max_terms=max_terms)
            out = str(llm.invoke([HumanMessage(content=prompt)]).content or "").strip()
            if out:
                return out.replace("\r", "").strip()
        except Exception:
            pass

    lower_folded = _strip_accents(text).lower()
    lines: list[str] = []
    for term in KNOWN_CLINICAL_TERMS:
        if len(lines) >= max_terms:
            break
        folded_term = _strip_accents(term).lower()
        index = lower_folded.find(folded_term)
        if index >= 0:
            span = text[index:index + len(term)]
            lines.append(f"{term} | source={span}")
    return "\n".join(lines)


@tool("anchor_concepts_to_text")
def anchor_concepts_to_text(text: str, raw_concepts: str) -> dict[str, Any]:
    """
    Mantém apenas conceitos cujo span-fonte aparece no texto.
    Bloqueia conceitos inferidos sem evidência literal.
    """
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []

    for raw_line in str(raw_concepts or "").splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue

        concept, source_span = _parse_concept_line(raw_line)
        concept_key = concept.casefold()
        record: dict[str, Any] = {
            "raw_line": raw_line,
            "concept": concept,
            "source_span": source_span,
            "accepted": False,
            "reason": None,
        }

        if not concept:
            record["reason"] = "empty_concept"
            rejected.append(record)
            audit.append(record)
            continue
        if concept_key in _GENERIC_FALLBACKS:
            record["reason"] = "generic_fallback"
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
            "source_span": {
                "text": text[start:end],
                "start": start,
                "end": end,
            },
        }
        record.update({"accepted": True, "source_span": accepted_record["source_span"]})
        accepted.append(accepted_record)
        audit.append(record)

    return {
        "concepts_text": "\n".join(item["concept"] for item in accepted),
        "accepted": accepted,
        "rejected": rejected,
        "audit": audit,
    }


def _cue_before(text: str, start: int, cues: tuple[str, ...]) -> str | None:
    window = text[max(0, start - 48):start].lower()
    for cue in cues:
        if cue in window:
            return cue
    return None


def _has_missing_source_span(source_span: dict[str, Any]) -> bool:
    if not isinstance(source_span, dict):
        return True
    span_text = str(source_span.get("text") or "").strip()
    start = source_span.get("start")
    end = source_span.get("end")
    return not span_text or start is None or end is None


def _line_containing_span(text: str, source_span: dict[str, Any]) -> str:
    try:
        start = int(source_span.get("start", 0) or 0)
        end = int(source_span.get("end", start) or start)
    except (TypeError, ValueError):
        return ""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    return text[line_start:line_end].strip()


def _is_heading_only_mention(text: str, source_span: dict[str, Any]) -> bool:
    span_text = str(source_span.get("text") or "").strip().rstrip(":")
    line = _line_containing_span(text, source_span).strip()
    if not span_text or not line:
        return False
    normalized_line = line.rstrip(":").strip()
    if normalized_line.casefold() != span_text.casefold():
        return False
    return line.endswith(":") or (len(line) <= 40 and line.upper() == line)


def _has_unresolved_abbreviation(candidate: dict[str, Any]) -> bool:
    expanded = candidate.get("expanded_abbreviations") or []
    if expanded:
        return False
    source_span = candidate.get("source_span") or {}
    span_text = str(source_span.get("text") or candidate.get("concept") or "").strip().rstrip(":")
    return span_text in MEDICAL_DICT


@tool("assertion_for_concept")
def assertion_for_concept(candidate: dict[str, Any]) -> dict[str, Any]:
    """
    Detecta assertion/negação/temporalidade para um conceito ancorado.
    """
    text = str(candidate.get("normalized_text") or candidate.get("anon") or "")
    source_span = candidate.get("source_span") or {}
    start = int(source_span.get("start", 0) or 0)
    cue = _cue_before(text, start, NEGATION_CUES)
    status = "absent" if cue else "present"
    certainty = "certain"
    temporality = "current"
    if status == "present":
        uncertain = _cue_before(text, start, UNCERTAINTY_CUES)
        historical = _cue_before(text, start, HISTORICAL_CUES)
        if uncertain:
            cue = uncertain
            status = "possible"
            certainty = "possible"
        if historical:
            cue = historical
            temporality = "historical"
    confidence = 0.96 if status == "absent" else 0.86
    if status == "possible":
        confidence = 0.74
    entity_id = f"ent-{candidate.get('chunk_id')}-{abs(hash((candidate.get('concept'), source_span.get('start'), source_span.get('end')))) % 1000000}"
    review_flags = {
        "missing_source_span": _has_missing_source_span(source_span),
        "possible_assertion": status == "possible",
        "unresolved_abbreviation": _has_unresolved_abbreviation(candidate),
        "heading_only_mention": _is_heading_only_mention(text, source_span),
    }
    review_reasons = [name for name, active in review_flags.items() if active]
    requires_review = bool(review_reasons)
    return {
        "entity_id": entity_id,
        "chunk_id": candidate.get("chunk_id"),
        "source_concept": candidate.get("concept"),
        "normalized_text": candidate.get("concept"),
        "source_span": source_span,
        "assertion_status": status,
        "certainty": certainty,
        "temporality": temporality,
        "experiencer": "patient",
        "cue_text": cue,
        "context_confidence": confidence,
        "requires_human_review": requires_review,
        "review_flags": review_flags,
        "review_reason": ";".join(review_reasons) if review_reasons else None,
        "fhir_mapping": {
            "resource_type": None,
            "status_hint": None,
            "verification_hint": None,
            "disabled": True,
            "reason": "FHIR mapping temporarily disabled at assertion_detection layer",
        },
    }
