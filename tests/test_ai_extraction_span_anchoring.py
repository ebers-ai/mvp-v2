"""Regressao para o bug relatado: um conceito ('Allergy (finding)') saiu
marcado 'present' quando deveria ser 'absent' porque o span ancorado era
'a alergias' em vez de 'alergias' - o LLM (ou a busca de substring) incluiu
a ultima letra da palavra anterior ('Nega') dentro do span do conceito
seguinte, o que fazia o span comecar antes do fim da cue de negacao.

Nota: este arquivo precisa de langchain instalado para importar
pipe.ai_extraction.agent.tools (a mesma dependencia que os outros modulos do
servico ja exigem) - nao roda num shell sem as dependencias do projeto.
"""

from __future__ import annotations

import unittest

from pipe.ai_extraction.agent.tools import (
    _assertion_from_lexicon,
    _find_span_offsets,
    anchor_concepts_to_text,
    assertion_for_concept,
)


class SpanBoundarySnapTests(unittest.TestCase):
    def test_span_that_swallows_previous_word_gets_corrected(self):
        text = "Nega alergias."
        offsets = _find_span_offsets(text, "a alergias")
        self.assertIsNotNone(offsets)
        start, end = offsets
        self.assertEqual(text[start:end], "alergias")

    def test_already_correct_span_is_unchanged(self):
        text = "Nega alergias."
        offsets = _find_span_offsets(text, "alergias")
        self.assertEqual(offsets, (5, 13))

    def test_anchor_concepts_to_text_reports_clean_span_for_reported_bug(self):
        text = "Nega alergias."
        raw_concepts = "Allergy (finding) | source=a alergias"
        result = anchor_concepts_to_text.invoke({"text": text, "raw_concepts": raw_concepts})
        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["accepted"][0]["source_span"]["text"], "alergias")


class FamilyExperiencerTests(unittest.TestCase):
    """assertion_for_concept precisa: (1) propagar o experiencer que o léxico
    resolveu, em vez do 'patient' fixo de antes; (2) nunca deixar passar
    batido um caso onde há menção familiar por perto mas o padrão exato do
    léxico não bateu (cobertura de padrão nunca é 100% em texto livre)."""

    def _candidate(self, text: str, target: str, concept: str) -> dict:
        start = text.find(target)
        return {
            "chunk_id": "test_chunk",
            "concept": concept,
            "normalized_text": text,
            "source_span": {"text": target, "start": start, "end": start + len(target)},
        }

    def test_experiencer_propagates_for_covered_pattern(self):
        candidate = self._candidate("Mãe com diabetes.", "diabetes", "Diabetes (disorder)")
        result = assertion_for_concept.invoke({"candidate": candidate})
        self.assertEqual(result["experiencer"], "mother")
        self.assertTrue(result["requires_human_review"])
        self.assertIn("non_patient_experiencer", result["review_reason"])

    def test_uncovered_family_phrasing_still_forces_review(self):
        text = "HMF: TIO CA DE INTESTINO. MÃE CA DE TIREÓIDE E ÚTERO"
        candidate = self._candidate(text, "TIREÓIDE", "Thyroid cancer (disorder)")
        result = assertion_for_concept.invoke({"candidate": candidate})
        # o padrao exato do lexico ("mae com X") nao bate em "MAE CA DE X" -
        # a classificacao continua "patient", mas isso NAO pode passar sem
        # revisao so porque o padrao nao foi reconhecido.
        self.assertEqual(result["experiencer"], "patient")
        self.assertTrue(result["requires_human_review"])
        self.assertIn("possible_unresolved_family_mention", result["review_reason"])

    def test_patient_case_without_family_words_does_not_over_trigger(self):
        candidate = self._candidate("Paciente com diabetes mellitus tipo 2.", "diabetes mellitus tipo 2", "Diabetes (disorder)")
        result = assertion_for_concept.invoke({"candidate": candidate})
        self.assertEqual(result["experiencer"], "patient")
        self.assertNotIn("non_patient_experiencer", (result["review_reason"] or ""))
        self.assertNotIn("possible_unresolved_family_mention", (result["review_reason"] or ""))


class AssertionEnumNormalizationTests(unittest.TestCase):
    """_assertion_from_lexicon/assertion_for_concept traduzem o assertion_status
    cru do léxico (present/absent/possible/probable/historical/resolved) pro
    contrato compartilhado com a LLM (assertion="present"/"absent", com
    certainty/temporality como dimensões separadas) - ver Limitações 1 e 3 em
    docs/arquitetura_hibrida_deteccao_periferias.md."""

    def test_probable_finding_maps_to_present_with_probable_certainty(self):
        text = "Provavel pneumonia."
        start = text.find("pneumonia")
        resolved = _assertion_from_lexicon(text, start, start + len("pneumonia"), "Pneumonia (disorder)")
        self.assertEqual(resolved["assertion"], "present")
        self.assertEqual(resolved["certainty"], "probable")

    def test_resolved_finding_maps_temporality_resolved(self):
        text = "Dor resolvida."
        start = text.find("Dor")
        resolved = _assertion_from_lexicon(text, start, start + len("Dor"), "Pain (finding)")
        self.assertEqual(resolved["assertion"], "present")
        self.assertEqual(resolved["temporality"], "resolved")

    def test_no_matching_rule_yields_unknown_certainty_not_certain(self):
        # antes desta correção, ausência de regra virava certainty="certain"
        # (o valor mais confiante possível pro caso de menos informação -
        # Limitação 3 do documento). Agora reflete a falta de informação.
        text = "Paciente com diabetes mellitus tipo 2."
        start = text.find("diabetes")
        resolved = _assertion_from_lexicon(text, start, start + len("diabetes mellitus tipo 2"), "Diabetes (disorder)")
        self.assertEqual(resolved["assertion"], "present")
        self.assertEqual(resolved["certainty"], "unknown")

    def test_matched_rule_exposes_scope_bounds(self):
        text = "Nega alergias."
        start = text.find("alergias")
        resolved = _assertion_from_lexicon(text, start, start + len("alergias"), "Allergy (finding)")
        self.assertIsNotNone(resolved["scope_start"])
        self.assertIsNotNone(resolved["scope_end"])

    def test_assertion_for_concept_folds_probable_back_to_legacy_possible_status(self):
        # assertion_status no topo do resultado continua no enum legado de 3
        # valores (present/absent/possible) que o frontend já lê - zero
        # mudança necessária em AssertionResultSetView.tsx.
        text = "Provavel pneumonia."
        start = text.find("pneumonia")
        candidate = {
            "chunk_id": "chunk-1",
            "concept": "Pneumonia (disorder)",
            "normalized_text": text,
            "source_span": {"text": "pneumonia", "start": start, "end": start + len("pneumonia")},
        }
        result = assertion_for_concept.invoke({"candidate": candidate})
        self.assertEqual(result["assertion_status"], "possible")
        self.assertEqual(result["certainty"], "probable")
        self.assertEqual(result["deterministic_result"]["assertion"], "present")
        self.assertEqual(result["deterministic_result"]["certainty"], "probable")

    def test_assertion_for_concept_reuses_precomputed_concept_id(self):
        text = "Nega alergias."
        candidate = {
            "chunk_id": "chunk-1",
            "concept_id": "ent-fixed-id",
            "concept": "Allergy (finding)",
            "normalized_text": text,
            "source_span": {"text": "alergias", "start": 5, "end": 13},
        }
        result = assertion_for_concept.invoke({"candidate": candidate})
        self.assertEqual(result["concept_id"], "ent-fixed-id")
        self.assertEqual(result["entity_id"], "ent-fixed-id")


if __name__ == "__main__":
    unittest.main()
