"""Suite de regressao para pipe/ai_extraction/agent/context_lexicon.py.

Reaproveita os examples_positive/examples_negative ja embutidos no lexico de
60 regras (copiado de pipe/agent/clinical_context/lexicon/). Escopo desta
suite, deliberado:

- Categorias 'negation', 'uncertainty' e 'experiencer' sao verificadas 100%
  (examples_positive) porque sao o nucleo do que assertion_for_concept usa
  hoje para "deteccao de periferias".
- Categorias 'lexicalized_negation' (ex.: "afebril" -> Fever ausente sem a
  entidade "febre" existir no texto), 'temporality' parcial e 'pseudo_cue'
  dependem de mecanismos do motor original (pipe/agent/clinical_context/) que
  NAO foram portados ainda (invencao de entidade implicita, reescrita de span
  via prefixo) - ficam marcadas como esperado-falhar (expectedFailure) em vez
  de silenciosamente ignoradas, para não mascarar a lacuna.
"""

from __future__ import annotations

import unicodedata
import unittest

from pipe.ai_extraction.agent.context_lexicon import load_context_lexicon, resolve_context

_COVERED_CATEGORIES = {"negation", "uncertainty", "experiencer"}
_KNOWN_GAP_CATEGORIES = {"lexicalized_negation", "temporality", "pseudo_cue"}


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn").casefold()


def _find_span(text: str, target: str) -> tuple[int, int] | None:
    folded_text = _fold(text)
    folded_target = _fold(target)
    start = folded_text.find(folded_target)
    if start < 0:
        return None
    return start, start + len(target)


def _resolved_status(entry: dict, example: dict) -> str:
    span = _find_span(example["text"], example["target"])
    assert span is not None, f"target {example['target']!r} nao encontrado em {example['text']!r}"
    applies_to = entry.get("applies_to") or ["finding"]
    match = resolve_context(example["text"], span[0], span[1], applies_to[0])
    return match["assertion_status"] if match else "present"


class ContextLexiconLoadTests(unittest.TestCase):
    def test_lexicon_loads_and_validates(self):
        entries = load_context_lexicon()
        # 60 regras originais + temporality_resolvida (fix de concordância de
        # gênero: o pattern "resolvido" não batia com o próprio exemplo
        # "Dor resolvida" do léxico - ver docs/arquitetura_hibrida_deteccao_periferias.md).
        self.assertEqual(len(entries), 61)

    def test_lexicon_has_no_duplicated_ids(self):
        entries = load_context_lexicon()
        ids = [entry["id"] for entry in entries]
        self.assertEqual(len(ids), len(set(ids)))


class CoveredCategoryRegressionTests(unittest.TestCase):
    """Casos que assertion_for_concept precisa acertar hoje: negacao direta,
    incerteza e sujeito/experiencer. Os dois exemplos do usuario ('Nega
    comorbidades' / 'Nega alergias') sao casos desta categoria."""

    def test_examples_positive_for_covered_categories(self):
        entries = load_context_lexicon()
        failures = []
        checked = 0
        for entry in entries:
            if entry["category"] not in _COVERED_CATEGORIES:
                continue
            for example in entry.get("examples_positive") or []:
                checked += 1
                got = _resolved_status(entry, example)
                if got != example["expected_status"]:
                    failures.append((entry["id"], example, got))
        self.assertGreater(checked, 0, "nenhum exemplo coberto encontrado no lexico")
        self.assertEqual(failures, [], f"{len(failures)} exemplo(s) das categorias cobertas falharam: {failures}")

    def test_user_example_nega_comorbidades(self):
        text = "Nega comorbidades."
        span = _find_span(text, "comorbidades")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNotNone(match)
        self.assertEqual(match["assertion_status"], "absent")

    def test_user_example_nega_alergias(self):
        text = "Nega alergias."
        span = _find_span(text, "alergias")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNotNone(match)
        self.assertEqual(match["assertion_status"], "absent")

    def test_negation_does_not_leak_into_next_sentence(self):
        text = "Nega alergias. Paciente procura atendimento por dor intensa associada a edema."
        span = _find_span(text, "dor intensa")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNone(match, "negacao da primeira frase vazou para a segunda frase")

    def test_negation_reaches_distant_target_in_same_sentence(self):
        text = "Nega dispneia, dor torácica ou outras queixas respiratorias e cardiovasculares no momento da consulta."
        span = _find_span(text, "dor torácica")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNotNone(match)
        self.assertEqual(match["assertion_status"], "absent")

    def test_family_experiencer_is_detected_for_lexicon_pattern(self):
        text = "Mãe com diabetes."
        span = _find_span(text, "diabetes")
        match = resolve_context(text, span[0], span[1], "disorder")
        self.assertIsNotNone(match)
        self.assertEqual(match["experiencer"], "mother")

    def test_patient_experiencer_stays_patient(self):
        text = "Paciente com diabetes."
        span = _find_span(text, "diabetes")
        match = resolve_context(text, span[0], span[1], "disorder")
        experiencer = match["experiencer"] if match else "patient"
        self.assertEqual(experiencer, "patient")

    def test_probable_finding_keeps_raw_probable_status(self):
        # resolve_context ainda devolve o assertion_status cru do léxico
        # ("probable", não present/absent) - a tradução pro par
        # (assertion, certainty) do contrato compartilhado acontece em
        # pipe/ai_extraction/agent/tools.py:_normalize_lexicon_match, não
        # aqui (ver tests/test_ai_extraction_span_anchoring.py).
        text = "Provavel pneumonia."
        span = _find_span(text, "pneumonia")
        match = resolve_context(text, span[0], span[1], "disorder")
        self.assertIsNotNone(match)
        self.assertEqual(match["assertion_status"], "probable")

    def test_resolved_finding_exposes_temporality_field(self):
        text = "Dor resolvida."
        span = _find_span(text, "dor")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNotNone(match)
        self.assertEqual(match["assertion_status"], "resolved")
        self.assertEqual(match["temporality"], "resolved")

    def test_match_exposes_scope_bounds(self):
        text = "Nega alergias."
        span = _find_span(text, "alergias")
        match = resolve_context(text, span[0], span[1], "finding")
        self.assertIsNotNone(match)
        self.assertIn("scope_start", match)
        self.assertIn("scope_end", match)
        self.assertIsInstance(match["scope_start"], int)
        self.assertIsInstance(match["scope_end"], int)


class KnownGapRegressionTests(unittest.TestCase):
    """Documenta, sem mascarar, o que o motor completo (pipe/agent/clinical_context/)
    resolve e esta versao reduzida ainda nao resolve. Se um destes começar a
    passar depois de uma melhoria futura, o expectedFailure vira erro e avisa
    para promover o caso pra CoveredCategoryRegressionTests."""

    @unittest.expectedFailure
    def test_lexicalized_negation_not_yet_ported(self):
        # 'afebril' deveria implicar Fever=absent mesmo sem a palavra 'febre'
        # no texto - depende de criar uma entidade implicita, que esta versao
        # nao faz (ela so resolve contexto pra spans que ja existem).
        entries = load_context_lexicon()
        entry = next(e for e in entries if e["id"] == "lex_neg_afebril")
        example = entry["examples_positive"][0]
        got = _resolved_status(entry, example)
        self.assertEqual(got, example["expected_status"])

    @unittest.expectedFailure
    def test_double_negation_exception_not_yet_ported(self):
        # 'Paciente não nega febre' deveria ANULAR a negacao (dupla negacao),
        # nao aplica-la. Essa suite reduzida nao tem a regra de excecao.
        text = "Paciente não nega febre."
        span = _find_span(text, "febre")
        match = resolve_context(text, span[0], span[1], "finding")
        got = match["assertion_status"] if match else "present"
        self.assertEqual(got, "unknown")

    @unittest.expectedFailure
    def test_real_family_history_abbreviation_not_covered(self):
        # Frase real de docs de teste do repo (data/Ex 2.txt, secao PREVIO):
        # "HMF: TIO CA DE INTESTINO. MAE CA DE TIREOIDE E UTERO" - historico
        # familiar de cancer de tireoide da mae, mas o lexico so tem o padrao
        # "mae com X" (com "com"), nao "MAE CA DE X" (abreviacao real de
        # prontuario brasileiro). O motor propaga experiencer certo quando a
        # regra casa (ver test_family_experiencer_is_detected_for_lexicon_pattern)
        # - o gap aqui e cobertura de padrao, nao o mecanismo.
        text = "HMF: TIO CA DE INTESTINO. MÃE CA DE TIREÓIDE E ÚTERO"
        span = _find_span(text, "TIREÓIDE")
        match = resolve_context(text, span[0], span[1], "disorder")
        experiencer = match["experiencer"] if match else "patient"
        self.assertEqual(experiencer, "mother")


if __name__ == "__main__":
    unittest.main()
