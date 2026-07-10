from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from typing import Any

from .lexicon import load_context_lexicon
from .metrics import empty_scientific_metrics, summarize_engineering_metrics


_TOKEN_RE = re.compile(r"\w+|[^\w\s]", flags=re.UNICODE)
_TAG_RE = re.compile(r"\(([^()]+)\)\s*$")

_ENTITY_REVIEW_TYPES = {"disorder", "finding", "symptom"}
_FAMILY_EXPERIENCERS = {"mother", "father", "sibling", "family_member"}
_MEDICATION_USE_TYPES = {"medication_use", "drug_therapy", "treatment"}
_NON_CLINICAL_TYPES = {"section_header_or_metadata", "demographic"}
_SECTION_BOUNDARY_RE = re.compile(
    r"(?i)(hist[oó]ria\s+da\s+doen[cç]a\s+atual|hda|antecedentes|exame\s+f[ií]sico|conduta|hd|cd|medica[cç][oõ]es|alergias|aparelho\s+cardiovascular|aparelho\s+pulmonar|abd[oô]men|extremidades)\s*:"
)
_AGE_RE = re.compile(r"^\s*\d{1,3}\s*anos?\s*$", flags=re.I)
_SECTION_HEADER_TERMS = {
    "aparelho cardiovascular",
    "aparelho pulmonar",
    "abdomen",
    "extremidades",
}
_PHYSICAL_EXAM_CANONICAL = {
    "eupneica": "Breathing",
    "eupneico": "Breathing",
    "ritmo regular": "Regular heart rhythm",
    "batimentos normofoneticos": "Normal heart sounds",
    "sinais vitais estaveis": "Stable vital signs",
    "murmurio vesicular universalmente diminuido": "Universally decreased vesicular breath sounds",
    "ruidos adventicios": "Adventitious breath sounds",
    "ruidos hidroaereos presentes": "Bowel sounds present",
    "globoso": "Globose abdomen",
    "aquecidas": "Warm extremities",
    "bem perfundidas": "Well perfused extremities",
}
_LEXICALIZED_NEGATION_CANONICAL = {
    "afebril": ("Fever", "lex_neg_afebril"),
    "indolor": ("Pain", "lex_neg_indolor"),
}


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
            "norm": _fold(match.group(0)),
            "is_word": bool(re.match(r"\w+$", match.group(0), flags=re.UNICODE)),
        }
        for match in _TOKEN_RE.finditer(text or "")
    ]


def _find_sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    left_candidates = [text.rfind(mark, 0, start) for mark in ".!?\n"]
    left = max(left_candidates)
    sentence_start = 0 if left < 0 else left + 1

    right_positions = [pos for mark in ".!?\n" if (pos := text.find(mark, end)) >= 0]
    sentence_end = min(right_positions) + 1 if right_positions else len(text)
    return sentence_start, sentence_end


def _sentence_for_span(text: str, start: int, end: int) -> str:
    sentence_start, sentence_end = _find_sentence_bounds(text, start, end)
    return text[sentence_start:sentence_end].strip()


def _semantic_type_from_concept(concept: str) -> str:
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


def _concept_without_tag(concept: str) -> str:
    return _TAG_RE.sub("", concept or "").strip() or (concept or "").strip()


def _is_metadata_text(value: str) -> bool:
    folded = _fold(value)
    compact = folded.replace("#", " ").strip()
    compact = re.sub(r"\s+", " ", compact)
    return bool(
        compact in {"medicina interna", "internal medicine"}
        or compact.endswith(" medicine")
        or re.fullmatch(r"(hda|hd|cd|conduta|antecedentes|medicacoes|medicações)", compact)
    )


def _looks_like_medication_use(value: str) -> bool:
    folded = _fold(value)
    return bool(
        "uso de medic" in folded
        or "medicacoes" in folded
        or "medicações" in value.casefold()
        or "drug therapy" in folded
        or "medication use" in folded
    )


def _mark_semantic_correction(
    entity: dict[str, Any],
    *,
    semantic_type: str | None = None,
    semantic_role: str | None = None,
    normalized_entity: str | None = None,
    normalized_text: str | None = None,
    blocking_reason: str | None = None,
) -> None:
    before = {
        "semantic_type": entity.get("semantic_type"),
        "semantic_role": entity.get("semantic_role"),
        "normalized_entity": entity.get("normalized_entity"),
        "normalized_text": entity.get("normalized_text"),
    }
    if semantic_type is not None:
        entity["semantic_type"] = semantic_type
    if semantic_role is not None:
        entity["semantic_role"] = semantic_role
    if normalized_entity is not None:
        entity["normalized_entity"] = normalized_entity
    if normalized_text is not None:
        entity["normalized_text"] = normalized_text
    if blocking_reason is not None:
        entity["blocking_reason"] = blocking_reason
    after = {
        "semantic_type": entity.get("semantic_type"),
        "semantic_role": entity.get("semantic_role"),
        "normalized_entity": entity.get("normalized_entity"),
        "normalized_text": entity.get("normalized_text"),
    }
    if before != after:
        entity["semantic_type_corrected"] = True


def _surface_fold(entity: dict[str, Any]) -> str:
    return _fold(str(entity.get("surface_span") or entity.get("original_text") or "")).strip()


def _span_is_immediately_before_colon(entity: dict[str, Any], text: str | None) -> bool:
    if not text:
        return False
    offsets = _entity_offsets(entity)
    if offsets is None:
        return False
    _, end = offsets
    return bool(re.match(r"\s*:", text[end:]))


def _normalize_semantic_entity(entity: dict[str, Any], text: str | None = None) -> None:
    semantic_values = [
        str(entity.get(key) or "")
        for key in ["original_text", "surface_span", "normalized_text", "normalized_entity", "source_concept"]
    ]
    text_bits = " ".join(semantic_values)
    original_or_surface = str(entity.get("original_text") or entity.get("surface_span") or "")
    surface_fold = _surface_fold(entity)

    if surface_fold in _LEXICALIZED_NEGATION_CANONICAL:
        normalized, rule_id = _LEXICALIZED_NEGATION_CANONICAL[surface_fold]
        _mark_semantic_correction(
            entity,
            semantic_type="symptom" if normalized in {"Fever", "Pain"} else str(entity.get("semantic_type") or "finding"),
            semantic_role="clinical_finding",
            normalized_entity=normalized,
            normalized_text=normalized,
        )
        entity["derivation_type"] = "lexicalized_negation"
        entity["derivation_rule_id"] = rule_id
        entity.setdefault("assertion_status", "absent")
        return

    if surface_fold in _SECTION_HEADER_TERMS and _span_is_immediately_before_colon(entity, text):
        _mark_semantic_correction(
            entity,
            semantic_type="body_site",
            semantic_role="section_header",
            blocking_reason="section_header_not_clinical_finding",
        )
        return

    if surface_fold == "ar ambiente":
        _mark_semantic_correction(
            entity,
            semantic_type="respiratory_support_context",
            semantic_role="qualifier",
            normalized_entity="room air",
            normalized_text="room air",
            blocking_reason="context_qualifier_not_standalone_clinical_entity",
        )
        return

    if surface_fold in _PHYSICAL_EXAM_CANONICAL:
        canonical = _PHYSICAL_EXAM_CANONICAL[surface_fold]
        _mark_semantic_correction(
            entity,
            semantic_type="physical_exam_finding",
            semantic_role="clinical_finding",
            normalized_entity=canonical,
            normalized_text=canonical,
        )
        return

    if any(_is_metadata_text(value) for value in semantic_values):
        _mark_semantic_correction(
            entity,
            semantic_type="section_header_or_metadata",
            semantic_role="metadata",
            normalized_entity=str(entity.get("normalized_entity") or entity.get("normalized_text") or original_or_surface),
            blocking_reason="metadata_not_clinical_entity",
        )
        return

    if _AGE_RE.match(original_or_surface) or "age" in _fold(text_bits):
        _mark_semantic_correction(
            entity,
            semantic_type="demographic",
            semantic_role="demographic",
            normalized_entity="age",
            normalized_text="age",
            blocking_reason="demographic_not_clinical_entity",
        )
        return

    if _looks_like_medication_use(text_bits):
        _mark_semantic_correction(
            entity,
            semantic_type="medication_use",
            semantic_role="clinical_finding",
            normalized_entity=str(entity.get("normalized_entity") or entity.get("normalized_text") or "Drug therapy"),
        )
        return

    if entity.get("semantic_type") == "body_site":
        entity.setdefault("semantic_role", "body_site_context")
        return

    entity.setdefault("semantic_role", "clinical_finding")


def _coerce_chunk_id(chunk: dict[str, Any], fallback: str = "chunk_0") -> str:
    for key in ("chunk_id", "id"):
        value = chunk.get(key)
        if value is not None and str(value) != "":
            return str(value)
    return fallback


def _source_concept_from_implicit(normalized_concept: str, semantic_type: str) -> str:
    tag_by_type = {
        "symptom": "finding",
        "finding": "finding",
        "disorder": "disorder",
        "procedure": "procedure",
        "medication": "medication",
        "lab": "observable entity",
        "body_site": "body structure",
    }
    display = (normalized_concept or "").strip()
    if not display:
        return ""
    display = display[:1].upper() + display[1:]
    return f"{display} ({tag_by_type.get(semantic_type, 'finding')})"


def build_entities_from_anchored_concepts(chunk: dict[str, Any]) -> list[dict[str, Any]]:
    chunk_id = _coerce_chunk_id(chunk)
    text = chunk.get("normalized") or chunk.get("anon") or ""
    entities: list[dict[str, Any]] = []

    for index, anchored in enumerate(chunk.get("concepts_anchored") or [], start=1):
        source_span = anchored.get("source_span") or {}
        start = int(source_span.get("start", -1))
        end = int(source_span.get("end", -1))
        if start < 0 or end <= start:
            continue

        concept = str(anchored.get("concept") or "").strip()
        source_text = str(source_span.get("text") or text[start:end])
        entity_id = str(anchored.get("entity_id") or f"chunk_{chunk_id}_ent_{index}")
        entities.append({
            "entity_id": entity_id,
            "chunk_id": chunk_id,
            "original_text": source_text,
            "normalized_text": _concept_without_tag(concept),
            "normalized_entity": _concept_without_tag(concept),
            "source_concept": concept,
            "semantic_type": _semantic_type_from_concept(concept),
            "evidence_sentence": _sentence_for_span(text, start, end),
            "character_offsets": {"start": start, "end": end},
            "source_span": {"text": source_text, "start": start, "end": end},
            "source_offsets": {"start": start, "end": end},
            "surface_span": source_text,
            "derivation_type": "explicit_span",
        })
        _normalize_semantic_entity(entities[-1], text)

    return entities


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
            candidates.append({
                "entry": entry,
                "id": entry["id"],
                "category": entry["category"],
                "text": text[match.start():match.end()],
                "start": match.start(),
                "end": match.end(),
                "priority": int(entry.get("priority") or 0),
            })

    synthetic_boundary_entry = {
        "id": "synthetic_list_separator",
        "pattern": "#",
        "category": "terminator",
        "assertion_status": None,
        "direction": "terminates",
        "priority": 130,
        "max_scope_tokens": 0,
        "scope_boundaries": [],
        "applies_to": [],
    }
    for match in re.finditer(r"#+|\n|^\s*[-*]\s+", text or "", flags=re.M):
        candidates.append({
            "entry": synthetic_boundary_entry,
            "id": synthetic_boundary_entry["id"],
            "category": synthetic_boundary_entry["category"],
            "text": match.group(0),
            "start": match.start(),
            "end": match.end(),
            "priority": synthetic_boundary_entry["priority"],
        })

    synthetic_section_entry = {
        "id": "synthetic_section_boundary",
        "pattern": "section boundary",
        "category": "section_boundary",
        "assertion_status": None,
        "direction": "terminates",
        "priority": 140,
        "max_scope_tokens": 0,
        "scope_boundaries": [],
        "applies_to": [],
    }
    for match in _SECTION_BOUNDARY_RE.finditer(text or ""):
        candidates.append({
            "entry": synthetic_section_entry,
            "id": synthetic_section_entry["id"],
            "category": synthetic_section_entry["category"],
            "text": text[match.start():match.end()],
            "start": match.start(),
            "end": match.end(),
            "priority": synthetic_section_entry["priority"],
        })

    candidates.sort(key=lambda item: (item["priority"], item["end"] - item["start"]), reverse=True)
    chosen: list[dict[str, Any]] = []
    for candidate in candidates:
        overlaps = any(
            candidate["start"] < cue["end"] and cue["start"] < candidate["end"]
            for cue in chosen
        )
        if not overlaps:
            chosen.append(candidate)

    return sorted(chosen, key=lambda item: (item["start"], -item["priority"]))


def _prefix_context_cue(entity: dict[str, Any], lexicon: list[dict[str, Any]]) -> dict[str, Any] | None:
    source_span = entity.get("source_span") or {}
    surface = str(entity.get("surface_span") or entity.get("original_text") or source_span.get("text") or "")
    folded_surface = _fold(surface).lstrip()
    leading_ws = len(surface) - len(surface.lstrip())
    candidates = [
        entry
        for entry in lexicon
        if entry.get("category") in {"negation", "uncertainty"}
        and entry.get("direction") == "forward"
        and str(entry.get("pattern") or "").strip()
    ]
    candidates.sort(key=lambda entry: (int(entry.get("priority") or 0), len(str(entry.get("pattern") or ""))), reverse=True)

    for entry in candidates:
        pattern = str(entry.get("pattern") or "")
        folded_pattern = _fold(pattern)
        if not folded_surface.startswith(folded_pattern):
            continue
        after_index = leading_ws + len(pattern)
        if after_index < len(surface) and re.match(r"\w", surface[after_index], flags=re.UNICODE):
            continue
        separator_match = re.match(r"[\s:;,\-–—]+", surface[after_index:])
        target_start_relative = after_index + (separator_match.end() if separator_match else 0)
        target_text = surface[target_start_relative:].strip()
        if not target_text:
            continue
        target_leading_trim = len(surface[target_start_relative:]) - len(surface[target_start_relative:].lstrip())
        target_start_relative += target_leading_trim
        target_end_relative = len(surface.rstrip())
        source_start = int(source_span.get("start", entity.get("character_offsets", {}).get("start", 0)) or 0)
        return {
            "entry": entry,
            "cue_span": {
                "text": surface[leading_ws:after_index],
                "start": source_start + leading_ws,
                "end": source_start + after_index,
            },
            "target_span": {
                "text": surface[target_start_relative:target_end_relative],
                "start": source_start + target_start_relative,
                "end": source_start + target_end_relative,
            },
        }
    return None


def _normalize_prefixed_context_entity(entity: dict[str, Any], lexicon: list[dict[str, Any]]) -> dict[str, Any]:
    normalized = deepcopy(entity)
    match = _prefix_context_cue(normalized, lexicon)
    if not match:
        return normalized

    source_span = normalized.get("source_span") or {}
    if not source_span:
        offsets = normalized.get("character_offsets") or {}
        source_span = {
            "text": normalized.get("surface_span") or normalized.get("original_text") or "",
            "start": offsets.get("start", -1),
            "end": offsets.get("end", -1),
        }
        normalized["source_span"] = source_span
    normalized["cue_span"] = match["cue_span"]
    normalized["target_span"] = match["target_span"]
    normalized["original_text"] = match["target_span"]["text"]
    normalized["surface_span"] = match["target_span"]["text"]
    normalized["character_offsets"] = {
        "start": match["target_span"]["start"],
        "end": match["target_span"]["end"],
    }
    normalized["cue_prefix_rule_id"] = match["entry"]["id"]
    _normalize_semantic_entity(normalized)
    return normalized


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
    boundaries = [
        cue["start"]
        for cue in cues
        if cue["start"] >= start
    ]
    return min(boundaries) if boundaries else None


def _previous_boundary(cues: list[dict[str, Any]], end: int) -> int | None:
    boundaries = [
        cue["end"]
        for cue in cues
        if cue["end"] <= end
    ]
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
        token["start"]
        for token in tokens
        if token["start"] >= cue["end"] and token["text"] in ".!?\n"
    ]
    sentence_end = min(sentence_end_candidates) if sentence_end_candidates else text_length
    token_limit = _forward_token_limit(tokens, cue["end"], max_scope_tokens)
    limits = [sentence_end, token_limit or text_length]
    if boundary is not None:
        limits.append(boundary)
    return cue["end"], min(limits)


def _entity_offsets(entity: dict[str, Any]) -> tuple[int, int] | None:
    offsets = entity.get("character_offsets") or entity.get("source_span") or {}
    try:
        start = int(offsets.get("start", -1))
        end = int(offsets.get("end", -1))
    except (TypeError, ValueError):
        return None
    if start < 0 or end <= start:
        return None
    return start, end


def _cue_applies_to_entity(cue: dict[str, Any], entity: dict[str, Any], scope: tuple[int, int]) -> bool:
    entry = cue["entry"]
    applies_to = set(entry.get("applies_to") or [])
    semantic_type = str(entity.get("semantic_type") or "other")
    if applies_to and semantic_type not in applies_to:
        if semantic_type == "physical_exam_finding" and "finding" in applies_to:
            pass
        else:
            is_negated_medication_use = (
                cue.get("category") == "negation"
                and (
                    semantic_type in {"procedure", "medication", "other"} | _MEDICATION_USE_TYPES
                    or _looks_like_medication_use(" ".join(str(entity.get(key) or "") for key in ["original_text", "normalized_text", "normalized_entity", "source_concept"]))
                )
            )
            if not is_negated_medication_use:
                return False

    if cue.get("category") == "negation" and _looks_like_medication_use(
        " ".join(str(entity.get(key) or "") for key in ["original_text", "normalized_text", "normalized_entity", "source_concept"])
    ):
        entity["semantic_type"] = "medication_use"
        entity["normalized_entity"] = str(entity.get("normalized_entity") or entity.get("normalized_text") or "Drug therapy")

    if applies_to and semantic_type not in applies_to and entity.get("semantic_type") not in _MEDICATION_USE_TYPES:
        if not (semantic_type == "physical_exam_finding" and "finding" in applies_to):
            return False

    offsets = _entity_offsets(entity)
    if offsets is None:
        return False
    start, end = offsets
    scope_start, scope_end = scope
    direction = entry.get("direction")

    if direction == "backward":
        return end <= scope_end and start >= scope_start
    if direction == "self":
        return start == scope_start and end == scope_end
    return start >= scope_start and start < scope_end


def _confidence_for_entry(entry: dict[str, Any] | None) -> float:
    if entry is None:
        return 0.9
    category = entry.get("category")
    if category in {"negation", "lexicalized_negation"}:
        return 0.96
    if category == "uncertainty":
        return 0.88
    if category in {"temporality", "experiencer"}:
        return 0.9
    if category == "pseudo_cue":
        return 0.72
    return 0.85


def _certainty_for_status(status: str, entry: dict[str, Any] | None) -> str:
    if status == "probable":
        return "probable"
    if status in {"possible", "hypothetical"}:
        return "possible"
    if entry and entry.get("category") == "uncertainty":
        return "uncertain"
    if status == "unknown":
        return "unknown"
    return "certain"


def _fhir_mapping_for(entity: dict[str, Any]) -> dict[str, Any]:
    return {
        "resource_type": None,
        "status_hint": None,
        "verification_hint": None,
        "disabled": True,
        "reason": "FHIR mapping temporarily disabled at assertion_detection layer",
    }


def _apply_entry_to_entity(
    entity: dict[str, Any],
    cue: dict[str, Any] | None,
    scope: tuple[int, int] | None,
    text: str,
) -> dict[str, Any]:
    enriched = deepcopy(entity)
    previous_status = str(enriched.get("assertion_status") or "present")
    entry = cue["entry"] if cue else None

    status = previous_status
    temporality = str(enriched.get("temporality") or "current")
    experiencer = str(enriched.get("experiencer") or "patient")
    review_reasons: list[str] = []
    rule_ids: list[str] = list(enriched.get("rule_ids_applied") or [])

    if entry:
        rule_ids.append(str(entry["id"]))
        category = entry.get("category")
        if category == "pseudo_cue":
            review_reasons.append("pseudo_cue_nearby")
        else:
            status = str(entry.get("assertion_status") or status)
            temporality = str(entry.get("temporality") or temporality)
            experiencer = str(entry.get("experiencer") or experiencer)

    confidence = _confidence_for_entry(entry)
    existing_blocking_reason = enriched.get("blocking_reason")
    if _entity_offsets(enriched) is None:
        confidence = min(confidence, 0.4)
        review_reasons.append("missing_entity_offsets")

    if confidence < 0.75:
        review_reasons.append("low_context_confidence")

    if enriched.get("span_group"):
        review_reasons.append("complex_span_group")

    enriched["assertion_status"] = status
    enriched["temporality"] = temporality
    enriched["experiencer"] = experiencer
    enriched["certainty"] = _certainty_for_status(status, entry)
    enriched["cue_id"] = cue["id"] if cue else None
    enriched["cue_text"] = cue["text"] if cue else None
    enriched["rule_ids_applied"] = rule_ids
    enriched["context_confidence"] = confidence
    enriched["requires_human_review"] = bool(review_reasons)
    enriched["review_reason"] = ";".join(dict.fromkeys(review_reasons)) or None
    enriched["confidence_breakdown"] = {
        "context_rule": confidence,
        "has_offsets": _entity_offsets(enriched) is not None,
        "rule_count": len(rule_ids),
    }

    if scope:
        scope_start, scope_end = scope
        enriched["scope_start"] = scope_start
        enriched["scope_end"] = scope_end
        enriched["assertion_scope"] = {
            "text": text[scope_start:scope_end].strip(),
            "start": scope_start,
            "end": scope_end,
        }
    else:
        offsets = _entity_offsets(enriched)
        if offsets:
            scope_start, scope_end = offsets
            enriched["scope_start"] = scope_start
            enriched["scope_end"] = scope_end
            enriched["assertion_scope"] = {
                "text": text[scope_start:scope_end],
                "start": scope_start,
                "end": scope_end,
            }

    if confidence < 0.65 and enriched.get("semantic_type") in _ENTITY_REVIEW_TYPES:
        enriched["blocking_reason"] = "low_context_confidence"
    else:
        enriched["blocking_reason"] = existing_blocking_reason

    enriched["fhir_mapping"] = _fhir_mapping_for(enriched)
    enriched["_context_previous_assertion_status"] = previous_status
    return enriched


def _implicit_entities_from_lexicalized_cues(
    text: str,
    chunk_id: str,
    cues: list[dict[str, Any]],
    existing_entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    implicit_entities: list[dict[str, Any]] = []
    existing_keys = {
        (
            _fold(str(entity.get("normalized_text") or entity.get("original_text") or "")),
            tuple(_entity_offsets(entity) or (-1, -1)),
        )
        for entity in existing_entities
    }

    for cue in cues:
        entry = cue["entry"]
        if entry.get("category") != "lexicalized_negation" or entry.get("direction") != "self":
            continue
        implicit = entry.get("implicit_entity") or {}
        normalized_entity = str(implicit.get("original_text") or cue["text"])
        normalized_concept = str(implicit.get("normalized_text") or normalized_entity)
        if _fold(str(entry.get("pattern") or "")) in _LEXICALIZED_NEGATION_CANONICAL:
            normalized_entity = _LEXICALIZED_NEGATION_CANONICAL[_fold(str(entry.get("pattern") or ""))][0]
            normalized_concept = normalized_entity
        semantic_type = str(implicit.get("semantic_type") or "finding")
        derivation_type = "lexicalized_context" if "assintom" in _fold(str(entry.get("pattern") or "")) else "lexicalized_negation"
        key = (_fold(normalized_entity), (cue["start"], cue["end"]))
        if key in existing_keys:
            continue
        entity_id = f"chunk_{chunk_id}_ctx_{entry['id']}_{cue['start']}"
        implicit_entities.append({
            "entity_id": entity_id,
            "chunk_id": chunk_id,
            "original_text": cue["text"],
            "surface_span": cue["text"],
            "normalized_text": normalized_entity,
            "normalized_entity": normalized_entity,
            "semantic_type": semantic_type,
            "source_concept": implicit.get("source_concept") or _source_concept_from_implicit(normalized_concept, semantic_type),
            "evidence_sentence": _sentence_for_span(text, cue["start"], cue["end"]),
            "character_offsets": {"start": cue["start"], "end": cue["end"]},
            "source_span": {"text": cue["text"], "start": cue["start"], "end": cue["end"]},
            "source_offsets": {"start": cue["start"], "end": cue["end"]},
            "derivation_type": derivation_type,
            "derivation_rule_id": entry["id"],
            "implicit_from_cue": entry["id"],
        })

    return implicit_entities


def _select_context_for_entity(
    entity: dict[str, Any],
    cues: list[dict[str, Any]],
    tokens: list[dict[str, Any]],
    text_length: int,
) -> tuple[dict[str, Any] | None, tuple[int, int] | None]:
    matches: list[tuple[dict[str, Any], tuple[int, int]]] = []
    pseudo_matches: list[tuple[dict[str, Any], tuple[int, int]]] = []

    for cue in cues:
        category = cue["category"]
        if category in {"terminator", "exception", "section_boundary"}:
            continue
        scope = _scope_for_cue(cue, cues, tokens, text_length)
        if not _cue_applies_to_entity(cue, entity, scope):
            continue
        if category == "pseudo_cue":
            pseudo_matches.append((cue, scope))
        else:
            matches.append((cue, scope))

    if matches:
        matches.sort(key=lambda item: (item[0]["priority"], item[0]["end"] - item[0]["start"]), reverse=True)
        return matches[0]
    if pseudo_matches:
        pseudo_matches.sort(key=lambda item: (item[0]["priority"], item[0]["end"] - item[0]["start"]), reverse=True)
        return pseudo_matches[0]
    return None, None


def apply_context_to_entities(
    text: str,
    entities: list[dict[str, Any]],
    *,
    chunk_id: str | int | None = None,
    lexicon: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    lexicon_entries = lexicon or load_context_lexicon()
    tokens = _tokenize(text)
    cues = _find_context_cues(text, lexicon_entries)
    chunk_id_str = str(chunk_id if chunk_id is not None and str(chunk_id) != "" else "chunk_0")
    working_entities = deepcopy(entities)
    working_entities.extend(
        _implicit_entities_from_lexicalized_cues(text, chunk_id_str, cues, working_entities)
    )
    working_entities = [
        _normalize_prefixed_context_entity(entity, lexicon_entries)
        for entity in working_entities
    ]
    for entity in working_entities:
        _normalize_semantic_entity(entity, text)

    enriched_entities: list[dict[str, Any]] = []
    debug_decisions: list[dict[str, Any]] = []
    scope_errors = 0
    assertion_conflicts = 0

    for entity in working_entities:
        if not entity.get("chunk_id"):
            entity["chunk_id"] = chunk_id_str
        cue, scope = _select_context_for_entity(entity, cues, tokens, len(text))
        enriched = _apply_entry_to_entity(entity, cue, scope, text)
        if cue and enriched.get("_context_previous_assertion_status") not in {None, "present"}:
            if enriched["_context_previous_assertion_status"] != enriched.get("assertion_status"):
                assertion_conflicts += 1
                enriched["requires_human_review"] = True
                reason = enriched.get("review_reason")
                enriched["review_reason"] = (
                    f"{reason};assertion_conflict" if reason else "assertion_conflict"
                )
        offsets = _entity_offsets(enriched)
        if offsets is None:
            scope_errors += 1
        enriched.pop("_context_previous_assertion_status", None)
        enriched_entities.append(enriched)
        debug_decisions.append({
            "entity_id": enriched.get("entity_id"),
            "chunk_id": enriched.get("chunk_id"),
            "original_text": enriched.get("original_text"),
            "surface_span": enriched.get("surface_span"),
            "normalized_text": enriched.get("normalized_text"),
            "normalized_entity": enriched.get("normalized_entity"),
            "derivation_type": enriched.get("derivation_type"),
            "derivation_rule_id": enriched.get("derivation_rule_id"),
            "evidence_sentence": enriched.get("evidence_sentence"),
            "cue_id": enriched.get("cue_id"),
            "cue_text": enriched.get("cue_text"),
            "rule_ids_applied": enriched.get("rule_ids_applied") or [],
            "assertion_status_final": enriched.get("assertion_status"),
            "scope_start": enriched.get("scope_start"),
            "scope_end": enriched.get("scope_end"),
            "requires_human_review": enriched.get("requires_human_review"),
            "review_reason": enriched.get("review_reason"),
        })

    engineering_metrics = summarize_engineering_metrics(
        enriched_entities,
        scope_errors=scope_errors,
        assertion_conflicts=assertion_conflicts,
    )
    scientific_metrics = empty_scientific_metrics()
    metrics = {
        **engineering_metrics,
        "engineering": engineering_metrics,
        "scientific": scientific_metrics,
    }
    return {
        "entities": enriched_entities,
        "context_debug": {
            "cues": [
                {
                    "cue_id": cue["id"],
                    "cue_text": cue["text"],
                    "category": cue["category"],
                    "start": cue["start"],
                    "end": cue["end"],
                    "priority": cue["priority"],
                }
                for cue in cues
            ],
            "decisions": debug_decisions,
        },
        "context_metrics": metrics,
    }


def apply_context_to_chunk(chunk: dict[str, Any]) -> dict[str, Any]:
    updated = deepcopy(chunk)
    text = updated.get("normalized") or updated.get("anon") or ""
    chunk_id = _coerce_chunk_id(updated)
    updated["chunk_id"] = chunk_id
    entities = updated.get("clinical_entities") or build_entities_from_anchored_concepts(updated)
    context = apply_context_to_entities(text, entities, chunk_id=chunk_id)
    updated["clinical_entities"] = context["entities"]
    updated["context_debug"] = context["context_debug"]
    updated["context_metrics"] = context["context_metrics"]
    updated["assertion_detection"] = {
        "clinical_entities": context["entities"],
        "debug": context["context_debug"],
        "metrics": context["context_metrics"],
    }
    updated["fhir_structured"] = {
        **(updated.get("fhir_structured") or {}),
        "clinical_entities": context["entities"],
        "context_metrics": context["context_metrics"],
    }
    return updated
