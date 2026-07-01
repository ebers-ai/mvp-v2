import unittest

from pipe.agent.concept_guard import anchor_concepts_to_text


class ConceptGuardTest(unittest.TestCase):
    def test_rejects_unanchored_related_symptom(self):
        text = (
            "NEGA VÔMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO "
            "COM SENSAÇÃO DE ESTUFAMENTO."
        )
        raw_concepts = "\n".join([
            "Vomiting (finding) | source=VOMITOS",
            "Nausea (finding)",
            "Abdominal pain (finding) | source=DOR ABDOMINAL",
            "Abdominal distension (finding) | source=ESTUFAMENTO",
        ])

        result = anchor_concepts_to_text(text, raw_concepts)

        self.assertEqual(
            result["concepts_text"].splitlines(),
            [
                "Vomiting (finding)",
                "Abdominal pain (finding)",
                "Abdominal distension (finding)",
            ],
        )
        self.assertEqual(result["accepted"][0]["source_span"]["text"], "VÔMITOS")
        rejected = {item["concept"]: item["reason"] for item in result["rejected"]}
        self.assertEqual(rejected["Nausea (finding)"], "missing_source_span")

    def test_rejects_source_span_not_found(self):
        result = anchor_concepts_to_text(
            "Refere dor abdominal.",
            "Chest pain (finding) | source=dor torácica",
        )

        self.assertEqual(result["concepts_text"], "")
        self.assertEqual(result["rejected"][0]["reason"], "source_span_not_found")

    def test_rejects_generic_fallback_even_with_source(self):
        result = anchor_concepts_to_text(
            "Queixa inespecifica.",
            "Clinical finding (finding) | source=Queixa",
        )

        self.assertEqual(result["concepts_text"], "")
        self.assertEqual(result["rejected"][0]["reason"], "generic_fallback")


if __name__ == "__main__":
    unittest.main()
