from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any


ENGINEERING_METRIC_KEYS = {
    "total_entities",
    "reviewed_entities",
    "review_rate",
    "fhir_blocked_count",
    "missing_snomed_candidate",
    "assertion_conflicts",
    "scope_errors",
    "low_confidence_entities",
    "cue_inside_entity_span_count",
    "scope_crossed_list_separator_count",
    "scope_crossed_section_boundary_count",
    "metadata_mapped_to_fhir_count",
    "absent_condition_confirmed_count",
    "negated_procedure_completed_count",
    "empty_chunk_id_count",
    "critical_context_errors",
    "fhir_disabled_count",
    "section_header_count",
    "qualifier_count",
    "body_site_isolated_count",
    "semantic_type_corrected_count",
}

SCIENTIFIC_METRIC_KEYS = {
    "entity_precision",
    "entity_recall",
    "entity_f1",
    "assertion_accuracy",
    "assertion_macro_f1",
    "assertion_f1_by_class",
    "scope_error_rate_against_gold",
    "hallucination_rate",
    "critical_error_rate",
    "review_rate",
}


_SECTION_BOUNDARY_RE = re.compile(
    r"(?i)(hist[oó]ria\s+da\s+doen[cç]a\s+atual|hda|antecedentes|exame\s+f[ií]sico|conduta|hd|cd|medica[cç][oõ]es|alergias|aparelho\s+cardiovascular|aparelho\s+pulmonar|abd[oô]men|extremidades)\s*:"
)


def _span_starts_with_context_cue(entity: dict[str, Any]) -> bool:
    value = str(entity.get("surface_span") or entity.get("original_text") or "")
    folded = value.strip().casefold()
    return folded.startswith((
        "nega ",
        "não refere ",
        "nao refere ",
        "não apresenta ",
        "nao apresenta ",
        "sem ",
        "ausência de ",
        "ausencia de ",
    ))


def _fhir_mapping(entity: dict[str, Any]) -> dict[str, Any]:
    mapping = entity.get("fhir_mapping") or {}
    return mapping if isinstance(mapping, dict) else {}


def summarize_engineering_metrics(entities: list[dict[str, Any]], *, scope_errors: int = 0, assertion_conflicts: int = 0) -> dict[str, Any]:
    total = len(entities)
    reviewed = sum(1 for entity in entities if entity.get("requires_human_review"))
    blocked = sum(1 for entity in entities if entity.get("blocking_reason"))
    missing_snomed = sum(
        1
        for entity in entities
        if entity.get("blocking_reason") == "missing_snomed_candidate"
        or "missing_snomed_candidate" in str(entity.get("review_reason") or "")
    )
    low_confidence = sum(
        1
        for entity in entities
        if float(entity.get("context_confidence") or 1.0) < 0.75
        or "low_context_confidence" in str(entity.get("review_reason") or "")
    )
    cue_inside_entity_span = sum(
        1
        for entity in entities
        if _span_starts_with_context_cue(entity)
        and entity.get("assertion_status") == "present"
        and not entity.get("cue_span")
    )
    crossed_list_separator = sum(
        1
        for entity in entities
        if "#" in str((entity.get("assertion_scope") or {}).get("text") or "")
    )
    crossed_section_boundary = sum(
        1
        for entity in entities
        if _SECTION_BOUNDARY_RE.search(str((entity.get("assertion_scope") or {}).get("text") or ""))
    )
    metadata_mapped_to_fhir = sum(
        1
        for entity in entities
        if entity.get("semantic_type") in {"section_header_or_metadata", "demographic"}
        and _fhir_mapping(entity).get("resource_type") is not None
    )
    absent_condition_confirmed = sum(
        1
        for entity in entities
        if entity.get("assertion_status") == "absent"
        and _fhir_mapping(entity).get("resource_type") == "Condition"
        and _fhir_mapping(entity).get("verification_hint") == "confirmed"
    )
    negated_procedure_completed = sum(
        1
        for entity in entities
        if entity.get("assertion_status") == "absent"
        and _fhir_mapping(entity).get("resource_type") == "Procedure"
        and _fhir_mapping(entity).get("status_hint") == "completed"
    )
    empty_chunk_id = sum(1 for entity in entities if not entity.get("chunk_id"))
    fhir_disabled = sum(1 for entity in entities if _fhir_mapping(entity).get("disabled") is True)
    section_headers = sum(1 for entity in entities if entity.get("semantic_role") == "section_header")
    qualifiers = sum(1 for entity in entities if entity.get("semantic_role") == "qualifier")
    body_site_isolated = sum(
        1
        for entity in entities
        if entity.get("semantic_type") == "body_site"
        and entity.get("semantic_role") == "body_site_context"
    )
    semantic_type_corrected = sum(1 for entity in entities if entity.get("semantic_type_corrected"))
    scope_error_total = scope_errors + crossed_list_separator + crossed_section_boundary
    critical_context_errors = (
        cue_inside_entity_span
        + crossed_list_separator
        + crossed_section_boundary
        + metadata_mapped_to_fhir
        + absent_condition_confirmed
        + negated_procedure_completed
        + empty_chunk_id
    )

    return {
        "total_entities": total,
        "reviewed_entities": reviewed,
        "review_rate": reviewed / total if total else 0.0,
        "fhir_blocked_count": blocked,
        "missing_snomed_candidate": missing_snomed,
        "assertion_conflicts": assertion_conflicts,
        "scope_errors": scope_error_total,
        "low_confidence_entities": low_confidence,
        "cue_inside_entity_span_count": cue_inside_entity_span,
        "scope_crossed_list_separator_count": crossed_list_separator,
        "scope_crossed_section_boundary_count": crossed_section_boundary,
        "metadata_mapped_to_fhir_count": metadata_mapped_to_fhir,
        "absent_condition_confirmed_count": absent_condition_confirmed,
        "negated_procedure_completed_count": negated_procedure_completed,
        "empty_chunk_id_count": empty_chunk_id,
        "critical_context_errors": critical_context_errors,
        "fhir_disabled_count": fhir_disabled,
        "section_header_count": section_headers,
        "qualifier_count": qualifiers,
        "body_site_isolated_count": body_site_isolated,
        "semantic_type_corrected_count": semantic_type_corrected,
    }


def empty_scientific_metrics() -> dict[str, Any]:
    return {
        "entity_precision": None,
        "entity_recall": None,
        "entity_f1": None,
        "assertion_accuracy": None,
        "assertion_macro_f1": None,
        "assertion_f1_by_class": {},
        "scope_error_rate_against_gold": None,
        "hallucination_rate": None,
        "critical_error_rate": None,
        "review_rate": None,
        "todo": "Requires a manually reviewed gold set with entity spans, assertion_status, temporality, experiencer and optional expected SNOMED.",
    }


def _entity_key(entity: dict[str, Any]) -> tuple[str, int | None, int | None]:
    text = str(entity.get("text") or entity.get("original_text") or entity.get("normalized_text") or "").casefold()
    start = entity.get("start")
    end = entity.get("end")
    if start is None or end is None:
        offsets = entity.get("character_offsets") or entity.get("source_offsets") or {}
        start = offsets.get("start")
        end = offsets.get("end")
    try:
        start_value = int(start) if start is not None else None
        end_value = int(end) if end is not None else None
    except (TypeError, ValueError):
        start_value, end_value = None, None
    return text, start_value, end_value


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def evaluate_assertion_predictions(gold_entities: list[dict[str, Any]], predicted_entities: list[dict[str, Any]]) -> dict[str, Any]:
    gold_by_key = {_entity_key(entity): entity for entity in gold_entities}
    pred_by_key = {_entity_key(entity): entity for entity in predicted_entities}

    matched_keys = set(gold_by_key) & set(pred_by_key)
    precision = len(matched_keys) / len(pred_by_key) if pred_by_key else 0.0
    recall = len(matched_keys) / len(gold_by_key) if gold_by_key else 0.0

    assertion_correct = 0
    class_counts: dict[str, Counter[str]] = defaultdict(Counter)
    critical_errors = 0
    scope_errors = 0

    for key in matched_keys:
        gold = gold_by_key[key]
        pred = pred_by_key[key]
        gold_status = str(gold.get("assertion_status") or "unknown")
        pred_status = str(pred.get("assertion_status") or "unknown")
        class_counts[gold_status]["gold"] += 1
        class_counts[pred_status]["pred"] += 1
        if gold_status == pred_status:
            assertion_correct += 1
            class_counts[gold_status]["tp"] += 1
        if {gold_status, pred_status} == {"present", "absent"}:
            critical_errors += 1
        if str(gold.get("experiencer") or "patient") != str(pred.get("experiencer") or "patient"):
            if str(gold.get("experiencer") or "patient") != "patient" and str(pred.get("experiencer") or "patient") == "patient":
                critical_errors += 1
        if gold.get("scope_start") is not None and pred.get("scope_start") is not None:
            if gold.get("scope_start") != pred.get("scope_start") or gold.get("scope_end") != pred.get("scope_end"):
                scope_errors += 1

    hallucinated = [
        entity
        for entity in predicted_entities
        if not (entity.get("source_span") or entity.get("character_offsets") or entity.get("span_group"))
    ]
    f1_by_class = {}
    for label, counts in class_counts.items():
        class_precision = counts["tp"] / counts["pred"] if counts["pred"] else 0.0
        class_recall = counts["tp"] / counts["gold"] if counts["gold"] else 0.0
        f1_by_class[label] = _f1(class_precision, class_recall)

    return {
        "entity_precision": precision,
        "entity_recall": recall,
        "entity_f1": _f1(precision, recall),
        "assertion_accuracy": assertion_correct / len(matched_keys) if matched_keys else 0.0,
        "assertion_macro_f1": sum(f1_by_class.values()) / len(f1_by_class) if f1_by_class else 0.0,
        "assertion_f1_by_class": f1_by_class,
        "scope_error_rate_against_gold": scope_errors / len(matched_keys) if matched_keys else 0.0,
        "hallucination_rate": len(hallucinated) / len(predicted_entities) if predicted_entities else 0.0,
        "critical_error_rate": critical_errors / len(matched_keys) if matched_keys else 0.0,
        "review_rate": sum(1 for entity in predicted_entities if entity.get("requires_human_review")) / len(predicted_entities) if predicted_entities else 0.0,
    }
