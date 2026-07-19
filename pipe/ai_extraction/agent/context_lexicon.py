from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

"""Detecção de periferias (negação/incerteza/temporalidade) por léxico.

Versão adaptada, com escopo reduzido, do motor determinístico em
`pipe/agent/clinical_context/assertion.py` (943 linhas, léxico com 60 regras).
Os microsserviços novos não podem importar `pipe.agent` (ver
`tests/test_services_runner.py:test_new_services_do_not_import_legacy_agent`),
então este módulo porta só a parte relevante para resolver a periferia de UM
conceito por vez — como `assertion_for_concept` já é chamado por conceito, não
por chunk inteiro, a versão de classificação de papel semântico/FHIR do motor
original (que precisa da lista inteira de entidades de um chunk) não é
necessária aqui.
"""

DEFAULT_LEXICON_PATH = Path(__file__).resolve().parent / "lexicon" / "pt_br_context_lexicon.json"

REQUIRED_LEXICON_FIELDS = {
    "id",
    "pattern",
    "category",
    "assertion_status",
    "direction",
    "priority",
    "max_scope_tokens",
    "scope_boundaries",
    "applies_to",
    "examples_positive",
    "examples_negative",
}

_TOKEN_RE = re.compile(r"\w+|[^\w\s]", flags=re.UNICODE)
_TAG_RE = re.compile(r"\(([^()]+)\)\s*$")
_SECTION_BOUNDARY_RE = re.compile(
    r"(?i)(hist[oó]ria\s+da\s+doen[cç]a\s+atual|hda|antecedentes|exame\s+f[ií]sico|conduta|hd|cd|"
    r"medica[cç][oõ]es|alergias|aparelho\s+cardiovascular|aparelho\s+pulmonar|abd[oô]men|extremidades)\s*:"
)


@lru_cache(maxsize=4)
def load_context_lexicon(path: str | Path | None = None) -> list[dict[str, Any]]:
    lexicon_path = Path(path) if path else DEFAULT_LEXICON_PATH
    with lexicon_path.open("r", encoding="utf-8") as handle:
        entries = json.load(handle)

    if not isinstance(entries, list):
        raise ValueError("Context lexicon must be a JSON list.")

    seen_ids: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Context lexicon entry #{index} must be an object.")
        missing = REQUIRED_LEXICON_FIELDS - set(entry)
        if missing:
            entry_id = entry.get("id", f"#{index}")
            raise ValueError(f"Context lexicon entry {entry_id} missing fields: {sorted(missing)}")
        entry_id = str(entry["id"])
        if entry_id in seen_ids:
            raise ValueError(f"Duplicated context lexicon id: {entry_id}")
        seen_ids.add(entry_id)

    return entries


def _strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value or "")
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def _fold(value: str) -> str:
    return _strip_accents(value).casefold()


def _tokenize(text: str) -> list[dict[str, Any]]:
    return [
        {
            "text": match.group(0),
            "start": match.start(),
            "end": match.end(),
            "is_word": bool(re.match(r"\w+$", match.group(0), flags=re.UNICODE)),
        }
        for match in _TOKEN_RE.finditer(text or "")
    ]


def semantic_type_from_concept(concept: str) -> str:
    """Deriva um tipo semântico aproximado a partir do sufixo '(tag)' que
    intl_clinical_terms já produz, ex.: 'Comorbidity (finding)' -> 'finding'."""
    tag_match = _TAG_RE.search(concept or "")
    tag = _fold(tag_match.group(1) if tag_match else "")
    if "symptom" in tag:
        return "symptom"
    if "disorder" in tag or "disease" in tag:
        return "disorder"
    if "procedure" in tag:
        return "procedure"
    if "medication" in tag or "substance" in tag or "product" in tag:
        return "medication"
    if "lab" in tag or "observable" in tag:
        return "lab"
    if "body" in tag or "structure" in tag or "site" in tag:
        return "body_site"
    if "finding" in tag:
        return "finding"
    return "other"


def _entry_pattern_regex(entry: dict[str, Any]) -> re.Pattern[str] | None:
    pattern = str(entry.get("pattern") or "")
    if not pattern or pattern == "__SECTION_BOUNDARY__":
        return None
    folded = re.escape(_fold(pattern))
    if pattern == ".":
        return re.compile(re.escape("."))
    return re.compile(rf"(?<!\w){folded}(?!\w)")


def _find_context_cues(text: str, lexicon: list[dict[str, Any]]) -> list[dict[str, Any]]:
    folded_text = _fold(text)
    candidates: list[dict[str, Any]] = []

    for entry in lexicon:
        regex = _entry_pattern_regex(entry)
        if regex is None:
            continue
        for match in regex.finditer(folded_text):
            candidates.append(
                {
                    "entry": entry,
                    "id": entry["id"],
                    "category": entry["category"],
                    "text": text[match.start():match.end()],
                    "start": match.start(),
                    "end": match.end(),
                    "priority": int(entry.get("priority") or 0),
                }
            )

    synthetic_section_entry = {
        "id": "synthetic_section_boundary",
        "category": "section_boundary",
        "direction": "terminates",
        "priority": 140,
        "max_scope_tokens": 0,
        "applies_to": [],
    }
    for match in _SECTION_BOUNDARY_RE.finditer(text or ""):
        candidates.append(
            {
                "entry": synthetic_section_entry,
                "id": synthetic_section_entry["id"],
                "category": synthetic_section_entry["category"],
                "text": text[match.start():match.end()],
                "start": match.start(),
                "end": match.end(),
                "priority": synthetic_section_entry["priority"],
            }
        )

    candidates.sort(key=lambda item: (item["priority"], item["end"] - item["start"]), reverse=True)
    chosen: list[dict[str, Any]] = []
    for candidate in candidates:
        overlaps = any(candidate["start"] < cue["end"] and cue["start"] < candidate["end"] for cue in chosen)
        if not overlaps:
            chosen.append(candidate)
    return sorted(chosen, key=lambda item: (item["start"], -item["priority"]))


def _word_tokens(tokens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [token for token in tokens if token["is_word"]]


def _forward_token_limit(tokens: list[dict[str, Any]], start: int, max_scope_tokens: int) -> int:
    if max_scope_tokens <= 0:
        return start
    words = [token for token in _word_tokens(tokens) if token["start"] >= start]
    if not words:
        return start
    limited = words[:max_scope_tokens]
    return limited[-1]["end"]


def _backward_token_limit(tokens: list[dict[str, Any]], end: int, max_scope_tokens: int) -> int:
    if max_scope_tokens <= 0:
        return end
    words = [token for token in _word_tokens(tokens) if token["end"] <= end]
    if not words:
        return 0
    limited = words[-max_scope_tokens:]
    return limited[0]["start"]


def _next_boundary(cues: list[dict[str, Any]], start: int) -> int | None:
    boundaries = [cue["start"] for cue in cues if cue["start"] >= start]
    return min(boundaries) if boundaries else None


def _previous_boundary(cues: list[dict[str, Any]], end: int) -> int | None:
    boundaries = [cue["end"] for cue in cues if cue["end"] <= end]
    return max(boundaries) if boundaries else None


def _scope_for_cue(
    cue: dict[str, Any],
    cues: list[dict[str, Any]],
    tokens: list[dict[str, Any]],
    text_length: int,
) -> tuple[int, int]:
    entry = cue["entry"]
    direction = entry.get("direction")
    max_scope_tokens = int(entry.get("max_scope_tokens") or 0)

    if direction == "self":
        return cue["start"], cue["end"]

    if direction == "backward":
        sentence_start = max(
            [0] + [token["end"] for token in tokens if token["end"] <= cue["start"] and token["text"] in ".!?\n"]
        )
        previous_boundary = _previous_boundary(cues, cue["start"])
        token_limit = _backward_token_limit(tokens, cue["start"], max_scope_tokens)
        return max(sentence_start, previous_boundary or 0, token_limit), cue["start"]

    boundary = _next_boundary(cues, cue["end"])
    sentence_end_candidates = [
        token["start"] for token in tokens if token["start"] >= cue["end"] and token["text"] in ".!?\n"
    ]
    sentence_end = min(sentence_end_candidates) if sentence_end_candidates else text_length
    token_limit = _forward_token_limit(tokens, cue["end"], max_scope_tokens)
    limits = [sentence_end, token_limit or text_length]
    if boundary is not None:
        limits.append(boundary)
    return cue["end"], min(limits)


def _cue_applies_to_span(
    cue: dict[str, Any],
    span_start: int,
    span_end: int,
    semantic_type: str,
    scope: tuple[int, int],
) -> bool:
    entry = cue["entry"]
    applies_to = set(entry.get("applies_to") or [])
    if applies_to and semantic_type not in applies_to:
        return False

    scope_start, scope_end = scope
    direction = entry.get("direction")
    if direction == "backward":
        return span_end <= scope_end and span_start >= scope_start
    if direction == "self":
        return span_start == scope_start and span_end == scope_end
    return span_start >= scope_start and span_start < scope_end


def resolve_context(
    text: str,
    span_start: int,
    span_end: int,
    semantic_type: str,
    lexicon: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Encontra a regra de maior prioridade do léxico cujo escopo cobre
    [span_start, span_end), respeitando fronteira de frase, de seção e limite
    de tokens de cada regra. Devolve None se nenhuma regra se aplicar (achado
    presente, sem periferia detectada)."""
    lexicon_entries = lexicon if lexicon is not None else load_context_lexicon()
    tokens = _tokenize(text)
    cues = _find_context_cues(text, lexicon_entries)

    matches: list[tuple[dict[str, Any], tuple[int, int]]] = []
    for cue in cues:
        if cue["category"] in {"terminator", "exception", "section_boundary"}:
            continue
        scope = _scope_for_cue(cue, cues, tokens, len(text))
        if _cue_applies_to_span(cue, span_start, span_end, semantic_type, scope):
            matches.append((cue, scope))

    if not matches:
        return None

    matches.sort(key=lambda item: (item[0]["priority"], item[0]["end"] - item[0]["start"]), reverse=True)
    winning_cue, scope = matches[0]
    entry = winning_cue["entry"]
    return {
        "cue_id": winning_cue["id"],
        "cue_text": winning_cue["text"],
        "category": winning_cue["category"],
        "assertion_status": entry.get("assertion_status"),
        "temporality": entry.get("temporality"),
        "experiencer": entry.get("experiencer"),
        "scope_start": scope[0],
        "scope_end": scope[1],
    }
