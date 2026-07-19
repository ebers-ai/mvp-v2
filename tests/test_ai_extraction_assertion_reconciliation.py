"""Testes puros pra pipe/ai_extraction/agent/assertion_reconciliation.py -
reconcile_assertion não depende de langchain/LLM real, roda em qualquer shell.

Cobre as 8 classificações que o reconciliador de fato produz nesta primeira
versão (arquitetura mínima inicial, docs/arquitetura_hibrida_deteccao_periferias.md
seções 11 e 24). "processing_failure" está na lista de 9 classificações do
documento mas, por decisão explícita do plano aprovado, esta versão não
distingue "LLM não tentou" de "LLM tentou e falhou" - as duas colapsam em
llm=None -> deterministic_only. Não há teste pra um caso que o código não
produz.
"""

from __future__ import annotations

import unittest

from pipe.ai_extraction.agent.assertion_reconciliation import reconcile_assertion


def _det(**overrides) -> dict:
    base = {
        "concept_id": "c1",
        "method": "deterministic",
        "assertion": "present",
        "certainty": "certain",
        "temporality": "current",
        "experiencer": "patient",
        "conditionality": "unknown",
        "cue_text": "história de",
        "assertion_scope": None,
        "concept_span": {"text": "febre", "start": 0, "end": 5},
    }
    base.update(overrides)
    return base


def _det_no_rule(**overrides) -> dict:
    return _det(certainty="unknown", cue_text=None, **overrides)


def _llm(**overrides) -> dict:
    base = {
        "concept_id": "c1",
        "method": "llm",
        "assertion": "present",
        "certainty": "certain",
        "temporality": "current",
        "experiencer": "patient",
        "conditionality": "unknown",
        "evidence": [{"text": "febre", "start": 0, "end": 5, "supports": ["assertion"]}],
        "abstained": False,
        "reason": "Febre mencionada diretamente.",
    }
    base.update(overrides)
    return base


class ReconciliationClassificationTests(unittest.TestCase):
    def test_deterministic_only_when_llm_missing(self):
        result = reconcile_assertion("c1", _det(), None)
        self.assertEqual(result["classification"], "deterministic_only")
        self.assertFalse(result["requires_clinical_review"])
        self.assertEqual(result["final_context"]["assertion"], "present")

    def test_schema_invalid_llm_response_falls_back_to_deterministic(self):
        llm = {"concept_id": "c1", "method": "llm", "error": "schema_invalid"}
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "schema_invalid")
        self.assertFalse(result["requires_clinical_review"])
        self.assertEqual(result["final_context"], reconcile_assertion("c1", _det(), None)["final_context"])

    def test_invalid_evidence_llm_response_falls_back_to_deterministic(self):
        llm = {"concept_id": "c1", "method": "llm", "error": "invalid_evidence"}
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "invalid_evidence")
        self.assertFalse(result["requires_clinical_review"])

    def test_llm_abstained_falls_back_to_deterministic_without_forcing_review(self):
        llm = _llm(abstained=True, assertion="unknown", certainty="unknown", temporality="unknown", experiencer="unknown")
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "llm_abstained")
        self.assertFalse(result["requires_clinical_review"])
        self.assertEqual(result["final_context"]["assertion"], "present")

    def test_llm_only_when_no_lexicon_rule_applied(self):
        llm = _llm(assertion="absent", reason="Negação explícita no texto.")
        result = reconcile_assertion("c1", _det_no_rule(), llm)
        self.assertEqual(result["classification"], "llm_only")
        self.assertTrue(result["requires_clinical_review"])
        self.assertEqual(result["final_context"]["assertion"], "absent")

    def test_agreement_when_all_dimensions_match(self):
        result = reconcile_assertion("c1", _det(), _llm())
        self.assertEqual(result["classification"], "agreement")
        self.assertFalse(result["requires_clinical_review"])
        self.assertEqual(result["clinical_validation_status"], "not_reviewed")
        self.assertEqual(result["processing_status"], "completed")

    def test_partial_agreement_when_assertion_matches_but_certainty_diverges(self):
        llm = _llm(certainty="possible", reason="Achado descrito como possível.")
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "partial_agreement")
        self.assertTrue(result["requires_clinical_review"])
        # usa o determinístico como base do valor final em caso de divergência parcial
        self.assertEqual(result["final_context"]["certainty"], "certain")

    def test_assertion_conflict_when_polarity_diverges(self):
        llm = _llm(assertion="absent", reason="Texto nega o achado.")
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "assertion_conflict")
        self.assertTrue(result["requires_clinical_review"])
        # nunca decide sozinho - mantém o determinístico como valor provisório
        self.assertEqual(result["final_context"]["assertion"], "present")

    def test_assertion_conflict_when_only_experiencer_diverges(self):
        llm = _llm(experiencer="mother", reason="Menção a familiar identificada.")
        result = reconcile_assertion("c1", _det(), llm)
        self.assertEqual(result["classification"], "assertion_conflict")
        self.assertTrue(result["requires_clinical_review"])

    def test_conditionality_mismatch_alone_does_not_break_agreement(self):
        # determinístico não tem regra real pra conditionality (fica sempre
        # "unknown"); comparar esse campo geraria partial_agreement em quase
        # todo conceito, mascarando divergências reais - deliberadamente
        # ignorado na classificação (ver docstring do módulo).
        llm = _llm(conditionality="conditional")
        result = reconcile_assertion("c1", _det(conditionality="unknown"), llm)
        self.assertEqual(result["classification"], "agreement")


if __name__ == "__main__":
    unittest.main()
