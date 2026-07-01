from __future__ import annotations

import re
import unicodedata
from typing import Any


_NUMBERING_RE = re.compile(r"^\s*\d+[\.\)\-\s]+")
_GENERIC_FALLBACKS = {
    "clinical finding (finding)",
    "clinical finding",
}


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


def anchor_concepts_to_text(text: str, raw_concepts: str) -> dict[str, Any]:
    """
    Keep only concepts that carry a source span found in the clinical text.
    This blocks SNOMED coding for LLM-inferred concepts such as related symptoms.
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
        evidence_text = text[start:end]
        accepted_record = {
            "concept": concept,
            "raw_line": raw_line,
            "source_span": {
                "text": evidence_text,
                "start": start,
                "end": end,
            },
        }
        record.update({
            "accepted": True,
            "source_span": accepted_record["source_span"],
        })
        accepted.append(accepted_record)
        audit.append(record)

    return {
        "concepts_text": "\n".join(item["concept"] for item in accepted),
        "accepted": accepted,
        "rejected": rejected,
        "audit": audit,
    }
