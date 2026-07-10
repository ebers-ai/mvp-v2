import unittest
import unicodedata

from pipe.agent.clinical_context import apply_context_to_entities, load_context_lexicon
from pipe.agent.clinical_context.lexicon import REQUIRED_LEXICON_FIELDS


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value)
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn").casefold()


def _find_span(text: str, target: str) -> tuple[int, int]:
    folded_text = _fold(text)
    folded_target = _fold(target)
    start = folded_text.find(folded_target)
    if start < 0:
        raise AssertionError(f"Target {target!r} not found in {text!r}")
    return start, start + len(target)


def _entity(text: str, target: str, semantic_type: str = "symptom", entity_id: str | None = None):
    start, end = _find_span(text, target)
    return {
        "entity_id": entity_id or target.replace(" ", "_").lower(),
        "chunk_id": "test_chunk",
        "original_text": text[start:end],
        "normalized_text": target,
        "semantic_type": semantic_type,
        "evidence_sentence": text,
        "character_offsets": {"start": start, "end": end},
        "source_span": {"text": text[start:end], "start": start, "end": end},
    }


def _by_id(result):
    return {entity["entity_id"]: entity for entity in result["entities"]}


def _assert_fhir_disabled(test_case, entity):
    mapping = entity.get("fhir_mapping") or {}
    test_case.assertIsNone(mapping.get("resource_type"))
    test_case.assertTrue(mapping.get("disabled"))


class ClinicalContextLexiconTest(unittest.TestCase):
    def test_lexicon_is_versioned_and_has_required_fields(self):
        entries = load_context_lexicon()
        self.assertGreater(len(entries), 0)
        categories = {entry["category"] for entry in entries}
        self.assertTrue({
            "negation",
            "lexicalized_negation",
            "uncertainty",
            "temporality",
            "experiencer",
            "terminator",
            "exception",
            "pseudo_cue",
            "section_boundary",
        }.issubset(categories))

        for entry in entries:
            self.assertTrue(REQUIRED_LEXICON_FIELDS.issubset(entry.keys()), entry.get("id"))
            self.assertIsInstance(entry["examples_positive"], list)
            self.assertIsInstance(entry["examples_negative"], list)


class ClinicalContextRulesTest(unittest.TestCase):
    def test_coordinated_negation(self):
        text = "Nega febre, vomitos e diarreia."
        result = apply_context_to_entities(text, [
            _entity(text, "febre"),
            _entity(text, "vomitos"),
            _entity(text, "diarreia"),
        ])
        entities = _by_id(result)

        self.assertEqual(entities["febre"]["assertion_status"], "absent")
        self.assertEqual(entities["vomitos"]["assertion_status"], "absent")
        self.assertEqual(entities["diarreia"]["assertion_status"], "absent")

    def test_sentence_end_closes_scope(self):
        text = "Nega vomitos. Queixa de dor abdominal."
        result = apply_context_to_entities(text, [
            _entity(text, "vomitos"),
            _entity(text, "dor abdominal"),
        ])
        entities = _by_id(result)

        self.assertEqual(entities["vomitos"]["assertion_status"], "absent")
        self.assertEqual(entities["dor_abdominal"]["assertion_status"], "present")

    def test_exception_removes_following_entity_from_negation_scope(self):
        text = "Sem lesao, exceto escoriacao."
        result = apply_context_to_entities(text, [
            _entity(text, "lesao", "finding"),
            _entity(text, "escoriacao", "finding"),
        ])
        entities = _by_id(result)

        self.assertEqual(entities["lesao"]["assertion_status"], "absent")
        self.assertEqual(entities["escoriacao"]["assertion_status"], "present")

    def test_pseudo_cue_sem_melhora_does_not_negate_pain(self):
        text = "Sem melhora da dor."
        result = apply_context_to_entities(text, [_entity(text, "dor")])
        pain = _by_id(result)["dor"]

        self.assertNotEqual(pain["assertion_status"], "absent")
        self.assertTrue(pain["requires_human_review"])
        self.assertIn("pseudo_cue_nearby", pain["review_reason"])

    def test_non_entity_negation_does_not_negate_main_pain(self):
        text = "Dor nao relacionada a alimentacao."
        result = apply_context_to_entities(text, [_entity(text, "Dor")])
        pain = _by_id(result)["dor"]

        self.assertNotEqual(pain["assertion_status"], "absent")

    def test_nao_descarta_is_possible_not_absent(self):
        text = "Nao descarta pneumonia."
        result = apply_context_to_entities(text, [_entity(text, "pneumonia", "disorder")])
        pneumonia = _by_id(result)["pneumonia"]

        self.assertEqual(pneumonia["assertion_status"], "possible")
        _assert_fhir_disabled(self, pneumonia)

    def test_lexicalized_negation_creates_controlled_implicit_entity(self):
        text = "Paciente afebril."
        result = apply_context_to_entities(text, [])
        fever = result["entities"][0]

        self.assertEqual(fever["assertion_status"], "absent")
        self.assertEqual(fever["cue_id"], "lex_neg_afebril")
        self.assertEqual(fever["source_span"]["text"], "afebril")
        self.assertEqual(fever["normalized_entity"], "Fever")
        self.assertEqual(fever["derivation_type"], "lexicalized_negation")
        self.assertIn("afebril", fever["evidence_sentence"])

    def test_family_experiencer_prefers_family_member_history(self):
        text = "Mae com diabetes."
        result = apply_context_to_entities(text, [_entity(text, "diabetes", "disorder")])
        diabetes = _by_id(result)["diabetes"]

        self.assertEqual(diabetes["experiencer"], "mother")
        _assert_fhir_disabled(self, diabetes)

    def test_history_and_current_negation_use_new_cue_as_boundary(self):
        text = "Historia previa de asma, atualmente sem sintomas."
        result = apply_context_to_entities(text, [
            _entity(text, "asma", "disorder"),
            _entity(text, "sintomas", "symptom"),
        ])
        entities = _by_id(result)

        self.assertEqual(entities["asma"]["assertion_status"], "historical")
        self.assertEqual(entities["asma"]["temporality"], "past")
        self.assertEqual(entities["sintomas"]["assertion_status"], "absent")

    def test_original_case_keeps_context_and_no_nausea_entity(self):
        text = "NEGA VOMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSACAO DE ESTUFAMENTO."
        result = apply_context_to_entities(text, [
            _entity(text, "VOMITOS"),
            _entity(text, "DOR ABDOMINAL"),
            _entity(text, "EPIGASTRO", "body_site"),
            _entity(text, "ESTUFAMENTO"),
        ])
        entities = _by_id(result)

        self.assertEqual(entities["vomitos"]["assertion_status"], "absent")
        self.assertEqual(entities["dor_abdominal"]["assertion_status"], "present")
        self.assertEqual(entities["estufamento"]["assertion_status"], "present")
        self.assertNotIn("nausea", entities)


if __name__ == "__main__":
    unittest.main()
