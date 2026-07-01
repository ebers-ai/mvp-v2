from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from typing import Any

from .lexicon import load_context_lexicon


_TOKEN_RE = re.compile(r"\w+|[^\w\s]", flags=re.UNICODE)
_TAG_RE = re.compile(r"\(([^()]+)\)\s*$")

_ENTITY_REVIEW_TYPES = {"disorder", "finding", "symptom"}
_FAMILY_EXPERIENCERS = {"mother", "father", "sibling", "family_member"}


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


def build_entities_from_anchored_concepts(chunk: dict[str, Any]) -> list[dict[str, Any]]:
    chunk_id = str(chunk.get("id") or chunk.get("chunk_id") or "")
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
            "source_concept": concept,
            "semantic_type": _semantic_type_from_concept(concept),
            "evidence_sentence": _sentence_for_span(text, start, end),
            "character_offsets": {"start": start, "end": end},
            "source_span": {"text": source_text, "start": start, "end": end},
        })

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
    status = entity.get("assertion_status") or "present"
    semantic_type = entity.get("semantic_type") or "other"
    experiencer = entity.get("experiencer") or "patient"
    temporality = entity.get("temporality") or "current"
    blocking_reason = entity.get("blocking_reason")

    if blocking_reason:
        return {
            "resource_type": None,
            "status_hint": None,
            "verification_hint": None,
            "blocking_reason": blocking_reason,
        }

    if experiencer in _FAMILY_EXPERIENCERS:
        return {
            "resource_type": "FamilyMemberHistory",
            "status_hint": "completed",
            "verification_hint": None,
        }

    if semantic_type == "procedure":
        return {"resource_type": "Procedure", "status_hint": "completed", "verification_hint": None}
    if semantic_type == "medication":
        return {"resource_type": "MedicationStatement", "status_hint": "active", "verification_hint": None}

    if semantic_type == "disorder":
        verification = "confirmed"
        clinical_status = "active"
        if status in {"possible", "probable", "hypothetical"}:
            verification = "provisional"
        elif status == "refuted":
            verification = "refuted"
            clinical_status = None
        elif status == "absent":
            return {
                "resource_type": "Observation",
                "status_hint": "final",
                "verification_hint": "absent",
            }
        elif status in {"historical", "resolved"} or temporality in {"past", "resolved"}:
            clinical_status = "resolved" if status == "resolved" or temporality == "resolved" else "inactive"
        return {
            "resource_type": "Condition",
            "status_hint": clinical_status,
            "verification_hint": verification,
        }

    return {
        "resource_type": "Observation",
        "status_hint": "final",
        "verification_hint": "absent" if status == "absent" else None,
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
        enriched["blocking_reason"] = None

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
        normalized_text = str(implicit.get("normalized_text") or implicit.get("original_text") or cue["text"])
        key = (_fold(normalized_text), (cue["start"], cue["end"]))
        if key in existing_keys:
            continue
        entity_id = f"chunk_{chunk_id}_ctx_{entry['id']}_{cue['start']}"
        implicit_entities.append({
            "entity_id": entity_id,
            "chunk_id": chunk_id,
            "original_text": cue["text"],
            "normalized_text": normalized_text,
            "semantic_type": implicit.get("semantic_type") or "finding",
            "evidence_sentence": _sentence_for_span(text, cue["start"], cue["end"]),
            "character_offsets": {"start": cue["start"], "end": cue["end"]},
            "source_span": {"text": cue["text"], "start": cue["start"], "end": cue["end"]},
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
    chunk_id_str = str(chunk_id if chunk_id is not None else "")
    working_entities = deepcopy(entities)
    working_entities.extend(
        _implicit_entities_from_lexicalized_cues(text, chunk_id_str, cues, working_entities)
    )

    enriched_entities: list[dict[str, Any]] = []
    debug_decisions: list[dict[str, Any]] = []
    scope_errors = 0
    assertion_conflicts = 0

    for entity in working_entities:
        entity.setdefault("chunk_id", chunk_id_str)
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
            "normalized_text": enriched.get("normalized_text"),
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

    reviewed = sum(1 for entity in enriched_entities if entity.get("requires_human_review"))
    blocked = sum(1 for entity in enriched_entities if entity.get("blocking_reason"))
    metrics = {
        "total_entities": len(enriched_entities),
        "reviewed_entities": reviewed,
        "review_rate": reviewed / len(enriched_entities) if enriched_entities else 0.0,
        "scope_errors": scope_errors,
        "assertion_conflicts": assertion_conflicts,
        "fhir_blocked_count": blocked,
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
    chunk_id = str(updated.get("id") or updated.get("chunk_id") or "")
    entities = updated.get("clinical_entities") or build_entities_from_anchored_concepts(updated)
    context = apply_context_to_entities(text, entities, chunk_id=chunk_id)
    updated["clinical_entities"] = context["entities"]
    updated["context_debug"] = context["context_debug"]
    updated["context_metrics"] = context["context_metrics"]
    updated["fhir_structured"] = {
        **(updated.get("fhir_structured") or {}),
        "clinical_entities": context["entities"],
        "context_metrics": context["context_metrics"],
    }
    return updated
