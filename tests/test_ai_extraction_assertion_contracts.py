"""Testes puros pra pipe/ai_extraction/agent/assertion_contracts.py -
validate_llm_result não depende de langchain, roda em qualquer shell."""

from __future__ import annotations

import unittest

from pipe.ai_extraction.agent.assertion_contracts import validate_llm_result

SOURCE = "Nega alergias. Provável pneumonia em base direita."


def _valid_raw(**overrides) -> dict:
    base = {
        "concept_id": "c1",
        "assertion": "absent",
        "certainty": "certain",
        "temporality": "current",
        "experiencer": "patient",
        "conditionality": "unknown",
        "evidence": [{"text": "alergias", "start": 5, "end": 13, "supports": ["assertion"]}],
        "abstained": False,
        "reason": "Negação direta.",
    }
    base.update(overrides)
    return base


class ValidateLlmResultTests(unittest.TestCase):
    def test_valid_result_passes(self):
        normalized, error = validate_llm_result(_valid_raw(), {"c1"}, SOURCE)
        self.assertIsNone(error)
        self.assertEqual(normalized["assertion"], "absent")
        self.assertEqual(normalized["concept_id"], "c1")

    def test_concept_id_outside_requested_set_is_rejected(self):
        normalized, error = validate_llm_result(_valid_raw(concept_id="unexpected"), {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "schema_invalid")

    def test_enum_value_outside_allowed_set_is_rejected(self):
        normalized, error = validate_llm_result(_valid_raw(assertion="denied"), {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "schema_invalid")

    def test_evidence_not_literally_in_source_text_is_invalid_evidence(self):
        raw = _valid_raw(evidence=[{"text": "alergia grave", "start": 5, "end": 13}])
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "invalid_evidence")

    def test_evidence_offsets_must_match_declared_text(self):
        # o texto declarado bate em outro lugar do source, mas os offsets
        # apontam pra um trecho diferente - tem que reprovar como evidência
        # inválida, não "consertar" achando a posição certa.
        raw = _valid_raw(evidence=[{"text": "Provável", "start": 5, "end": 13}])
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "invalid_evidence")

    def test_abstained_true_allows_empty_evidence(self):
        raw = _valid_raw(abstained=True, evidence=[], assertion="unknown", certainty="unknown", temporality="unknown", experiencer="unknown")
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(error)
        self.assertTrue(normalized["abstained"])

    def test_non_abstained_result_requires_at_least_one_evidence_item(self):
        raw = _valid_raw(evidence=[])
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "schema_invalid")

    def test_supports_value_outside_allowed_set_is_rejected(self):
        raw = _valid_raw(evidence=[{"text": "alergias", "start": 5, "end": 13, "supports": ["diagnosis"]}])
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "schema_invalid")

    def test_non_dict_raw_is_schema_invalid(self):
        normalized, error = validate_llm_result("not a dict", {"c1"}, SOURCE)
        self.assertIsNone(normalized)
        self.assertEqual(error, "schema_invalid")

    def test_conditionality_defaults_to_unknown_when_omitted(self):
        raw = _valid_raw()
        del raw["conditionality"]
        normalized, error = validate_llm_result(raw, {"c1"}, SOURCE)
        self.assertIsNone(error)
        self.assertEqual(normalized["conditionality"], "unknown")


if __name__ == "__main__":
    unittest.main()
