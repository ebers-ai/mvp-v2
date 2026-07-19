from __future__ import annotations

from typing import Any

"""Enums e validação compartilhados entre o resultado do léxico determinístico
(context_lexicon.py) e o resultado da LLM paralela (assertion_llm.py).

Os dois lados precisam produzir os mesmos valores possíveis pra cada campo pra
que assertion_reconciliation.py possa comparar campo a campo em vez de string
livre — ver docs/arquitetura_hibrida_deteccao_periferias.md, seções 9-11.
"""

ASSERTION_VALUES = {"present", "absent", "unknown"}
CERTAINTY_VALUES = {"certain", "probable", "possible", "uncertain", "unknown"}
TEMPORALITY_VALUES = {"current", "historical", "resolved", "unknown"}
EXPERIENCER_VALUES = {"patient", "mother", "father", "sibling", "family_member", "other", "unknown"}
CONDITIONALITY_VALUES = {"conditional", "unconditional", "unknown"}

SUPPORTS_VALUES = {"assertion", "certainty", "temporality", "experiencer", "conditionality"}


def _is_valid_evidence_item(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    if not isinstance(item.get("text"), str) or not item["text"]:
        return False
    if not isinstance(item.get("start"), int) or not isinstance(item.get("end"), int):
        return False
    if item["start"] < 0 or item["end"] <= item["start"]:
        return False
    supports = item.get("supports")
    if supports is not None:
        if not isinstance(supports, list) or not all(value in SUPPORTS_VALUES for value in supports):
            return False
    return True


def _evidence_matches_text(source_text: str, item: dict[str, Any]) -> bool:
    start, end = item["start"], item["end"]
    if end > len(source_text):
        return False
    return source_text[start:end] == item["text"]


def validate_llm_result(raw: Any, expected_concept_ids: set[str], source_text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Confere um item da resposta da LLM contra o contrato compartilhado.

    Devolve (resultado_normalizado, None) se válido, ou (None, motivo) onde
    motivo é "schema_invalid" (formato/enum errado) ou "invalid_evidence"
    (evidência não bate literalmente com o texto-fonte)."""
    if not isinstance(raw, dict):
        return None, "schema_invalid"

    concept_id = raw.get("concept_id")
    if not isinstance(concept_id, str) or concept_id not in expected_concept_ids:
        return None, "schema_invalid"

    abstained = raw.get("abstained", False)
    if not isinstance(abstained, bool):
        return None, "schema_invalid"

    for field, allowed in (
        ("assertion", ASSERTION_VALUES),
        ("certainty", CERTAINTY_VALUES),
        ("temporality", TEMPORALITY_VALUES),
        ("experiencer", EXPERIENCER_VALUES),
    ):
        if raw.get(field) not in allowed:
            return None, "schema_invalid"
    if "conditionality" in raw and raw.get("conditionality") not in CONDITIONALITY_VALUES:
        return None, "schema_invalid"

    evidence = raw.get("evidence", [])
    if not isinstance(evidence, list):
        return None, "schema_invalid"
    if not abstained and not evidence:
        return None, "schema_invalid"
    for item in evidence:
        if not _is_valid_evidence_item(item):
            return None, "schema_invalid"
        if not _evidence_matches_text(source_text, item):
            return None, "invalid_evidence"

    reason = raw.get("reason")
    if reason is not None and not isinstance(reason, str):
        return None, "schema_invalid"

    return {
        "concept_id": concept_id,
        "method": "llm",
        "assertion": raw["assertion"],
        "certainty": raw["certainty"],
        "temporality": raw["temporality"],
        "experiencer": raw["experiencer"],
        "conditionality": raw.get("conditionality", "unknown"),
        "evidence": evidence,
        "abstained": abstained,
        "reason": reason,
    }, None
