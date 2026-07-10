import json
import unittest
from pathlib import Path

from pipe.agent.clinical_context import assertion_detection_state
from pipe.agent.clinical_context.metrics import (
    ENGINEERING_METRIC_KEYS,
    SCIENTIFIC_METRIC_KEYS,
    empty_scientific_metrics,
    evaluate_assertion_predictions,
)
from pipe.agent.clinical_context.validator import AssertionLLMValidator
from pipe.agent.concept_guard import anchor_concepts_to_text


def _clinical_chunk(text: str, raw_concepts: str = "", chunk_id: int = 1):
    anchored = anchor_concepts_to_text(text, raw_concepts)
    return {
        "id": chunk_id,
        "chunk_id": str(chunk_id),
        "raw": text,
        "anon": text,
        "normalized": text,
        "paragrafo": "HDA",
        "clinical_category": "Clinical",
        "concepts_raw": raw_concepts,
        "concepts_anchored": anchored["accepted"],
        "concepts_audit": anchored["audit"],
        "concepts_text": anchored["concepts_text"],
        "clinical_entities": [],
        "context_debug": {},
        "context_metrics": {},
        "fhir_structured": {},
        "primary_snomed": {},
        "snomed_audit": [],
        "status": "concepts_extracted",
        "error": None,
    }


def _mock_snomed_link(chunk):
    codings = []
    for entity in chunk.get("clinical_entities") or []:
        before_status = entity.get("assertion_status")
        selected = {
            "code": f"MOCK-{entity['entity_id']}",
            "display": entity.get("source_concept") or entity.get("normalized_text"),
            "entity_id": entity["entity_id"],
        }
        entity["selected_snomed"] = selected
        codings.append({
            **selected,
            "assertion_status": before_status,
            "source_span": entity.get("source_span"),
        })
        assert entity.get("assertion_status") == before_status
    chunk["primary_snomed"] = {"codings": codings, "count": len(codings)}
    return chunk


def _assert_fhir_disabled(test_case, entity):
    mapping = entity.get("fhir_mapping") or {}
    test_case.assertIsNone(mapping.get("resource_type"))
    test_case.assertTrue(mapping.get("disabled"))
    test_case.assertNotIn(mapping.get("resource_type"), {
        "Observation",
        "MedicationStatement",
        "Procedure",
        "Condition",
        "FamilyMemberHistory",
    })


class AssertionDetectionRenameTest(unittest.TestCase):
    def test_structure_is_backward_compatibility_wrapper(self):
        workflow_source = Path("pipe/agent/workflow.py").read_text(encoding="utf-8")
        graph_source = Path("pipe/agent/graph.py").read_text(encoding="utf-8")

        self.assertIn("def assertion_detection(", workflow_source)
        self.assertIn("def structure(", workflow_source)
        self.assertIn("return assertion_detection(state)", workflow_source)
        self.assertIn('G.add_node("assertion_detection"', graph_source)
        self.assertIn('G.add_edge("concepts", "assertion_detection")', graph_source)

    def test_assertion_detection_metadata_is_named_explicitly(self):
        text = "Nega vomitos."
        state = {"chunks": [_clinical_chunk(text, "Vomiting (finding) | source=vomitos")]}
        result = assertion_detection_state(state)

        self.assertIn("assertion_detection", result["processing_metadata"])
        self.assertIn("engineering_metrics", result["processing_metadata"]["assertion_detection"])
        self.assertIn("scientific_metrics", result["processing_metadata"]["assertion_detection"])


class MockedAssertionE2ETest(unittest.TestCase):
    def test_original_case_rejects_nausea_and_preserves_assertion_after_mock_snomed(self):
        text = "NEGA VOMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSACAO DE ESTUFAMENTO."
        raw_concepts = "\n".join([
            "Vomiting (finding) | source=VOMITOS",
            "Abdominal pain (finding) | source=DOR ABDOMINAL",
            "Epigastric pain (finding) | source=DOR ABDOMINAL EM EPIGASTRO",
            "Abdominal distension (finding) | source=ESTUFAMENTO",
            "Nausea (finding) | source=NAUSEA",
        ])
        chunk = _clinical_chunk(text, raw_concepts)
        self.assertIn("Nausea (finding)", [item["concept"] for item in chunk["concepts_audit"] if not item["accepted"]])

        state = assertion_detection_state({"chunks": [chunk]})
        final_chunk = _mock_snomed_link(state["chunks"][0])
        entities = {entity["source_concept"]: entity for entity in final_chunk["clinical_entities"]}

        self.assertNotIn("Nausea (finding)", entities)
        self.assertEqual(entities["Vomiting (finding)"]["assertion_status"], "absent")
        self.assertEqual(entities["Abdominal pain (finding)"]["assertion_status"], "present")
        self.assertEqual(entities["Epigastric pain (finding)"]["assertion_status"], "present")
        self.assertEqual(entities["Abdominal distension (finding)"]["assertion_status"], "present")
        _assert_fhir_disabled(self, entities["Vomiting (finding)"])
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)
            self.assertEqual(entity["selected_snomed"]["entity_id"], entity["entity_id"])

    def test_lexicalized_entities_are_derived_and_traceable(self):
        text = "Paciente afebril e acianotico."
        state = assertion_detection_state({"chunks": [_clinical_chunk(text)]})
        final_chunk = _mock_snomed_link(state["chunks"][0])
        entities = {entity["normalized_entity"]: entity for entity in final_chunk["clinical_entities"]}

        self.assertEqual(entities["Fever"]["assertion_status"], "absent")
        self.assertEqual(entities["Fever"]["surface_span"], "afebril")
        self.assertEqual(entities["Fever"]["derivation_type"], "lexicalized_negation")
        self.assertEqual(entities["cianose"]["assertion_status"], "absent")
        self.assertEqual(entities["cianose"]["surface_span"], "acianotico")
        self.assertEqual(entities["cianose"]["derivation_type"], "lexicalized_negation")

    def test_assintomatico_does_not_expand_to_specific_absences(self):
        text = "Paciente assintomatico."
        state = assertion_detection_state({"chunks": [_clinical_chunk(text)]})
        entities = state["chunks"][0]["clinical_entities"]

        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["normalized_entity"], "sintomas")
        self.assertEqual(entities[0]["derivation_type"], "lexicalized_context")
        forbidden = {"febre", "dor", "vomitos", "diarreia"}
        self.assertFalse(forbidden & {str(entity.get("normalized_entity")) for entity in entities})


class AssertionDetectionRegressionTest(unittest.TestCase):
    def _entities_by_surface(self, chunk):
        return {entity["surface_span"]: entity for entity in chunk["clinical_entities"]}

    def test_cue_prefix_is_split_from_target_span(self):
        text = "NEGA ALERGIAS"
        raw_concepts = "Hypersensitivity condition (disorder) | source=NEGA ALERGIAS"
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entity = state["chunks"][0]["clinical_entities"][0]

        self.assertEqual(entity["original_text"], "ALERGIAS")
        self.assertEqual(entity["surface_span"], "ALERGIAS")
        self.assertEqual(entity["source_span"]["text"], "NEGA ALERGIAS")
        self.assertEqual(entity["cue_span"]["text"], "NEGA")
        self.assertEqual(entity["target_span"]["text"], "ALERGIAS")
        self.assertEqual(entity["assertion_status"], "absent")
        self.assertEqual(entity["cue_text"], "NEGA")
        _assert_fhir_disabled(self, entity)

    def test_hash_separator_closes_negation_scope(self):
        text = "NEGA ALERGIAS # INTOLERÂNCIA LACTOSE + GLÚTEN"
        raw_concepts = "\n".join([
            "Hypersensitivity condition (disorder) | source=NEGA ALERGIAS",
            "Lactose intolerance (disorder) | source=INTOLERÂNCIA LACTOSE",
            "Gluten intolerance (disorder) | source=GLÚTEN",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["ALERGIAS"]["assertion_status"], "absent")
        self.assertEqual(entities["INTOLERÂNCIA LACTOSE"]["assertion_status"], "present")
        self.assertEqual(entities["GLÚTEN"]["assertion_status"], "present")
        self.assertEqual(state["chunks"][0]["context_metrics"]["engineering"]["critical_context_errors"], 0)

    def test_hda_boundary_closes_medication_negation_scope(self):
        text = "NEGA USO DE MEDICAÇÕES História da Doença Atual: PACIENTE QUEIXA DE DIARRÉIA"
        raw_concepts = "\n".join([
            "Drug therapy (procedure) | source=NEGA USO DE MEDICAÇÕES",
            "Diarrhea (finding) | source=DIARRÉIA",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["USO DE MEDICAÇÕES"]["semantic_type"], "medication_use")
        self.assertEqual(entities["USO DE MEDICAÇÕES"]["assertion_status"], "absent")
        _assert_fhir_disabled(self, entities["USO DE MEDICAÇÕES"])
        self.assertEqual(entities["DIARRÉIA"]["assertion_status"], "present")

    def test_metadata_and_age_do_not_create_clinical_fhir(self):
        text = "## MEDICINA INTERNA ## , 29 ANOS"
        raw_concepts = "\n".join([
            "Internal medicine (qualifier value) | source=MEDICINA INTERNA",
            "Age (observable entity) | source=29 ANOS",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["MEDICINA INTERNA"]["semantic_type"], "section_header_or_metadata")
        _assert_fhir_disabled(self, entities["MEDICINA INTERNA"])
        self.assertEqual(entities["29 ANOS"]["semantic_type"], "demographic")
        self.assertNotEqual(entities["29 ANOS"]["semantic_type"], "lab")
        _assert_fhir_disabled(self, entities["29 ANOS"])

    def test_full_problem_case_has_no_scope_or_traceability_regression(self):
        text = (
            "## MEDICINA INTERNA ## , 29 ANOS # NEGA ALERGIAS # "
            "INTOLERÂNCIA LACTOSE + GLÚTEN # NEGA USO DE MEDICAÇÕES "
            "História da Doença Atual: PACIENTE QUEIXA DE DIARRÉIA DE INÍCIO 15/02, "
            "EVOLUINDO HOJE COM SANGRAMENTO VIVO COM ALGUNS COÁGULOS."
        )
        raw_concepts = "\n".join([
            "Internal medicine (qualifier value) | source=MEDICINA INTERNA",
            "Age (observable entity) | source=29 ANOS",
            "Hypersensitivity condition (disorder) | source=NEGA ALERGIAS",
            "Lactose intolerance (disorder) | source=INTOLERÂNCIA LACTOSE",
            "Gluten intolerance (disorder) | source=GLÚTEN",
            "Drug therapy (procedure) | source=NEGA USO DE MEDICAÇÕES",
            "Diarrhea (finding) | source=DIARRÉIA",
            "Rectal bleeding (finding) | source=SANGRAMENTO VIVO",
            "Blood clots (finding) | source=COÁGULOS",
        ])
        chunk = _clinical_chunk(text, raw_concepts, chunk_id="")
        chunk["id"] = ""
        state = assertion_detection_state({"chunks": [chunk]})
        entities = self._entities_by_surface(state["chunks"][0])
        metrics = state["chunks"][0]["context_metrics"]["engineering"]

        _assert_fhir_disabled(self, entities["MEDICINA INTERNA"])
        self.assertEqual(entities["29 ANOS"]["semantic_type"], "demographic")
        self.assertEqual(entities["ALERGIAS"]["assertion_status"], "absent")
        self.assertEqual(entities["INTOLERÂNCIA LACTOSE"]["assertion_status"], "present")
        self.assertEqual(entities["GLÚTEN"]["assertion_status"], "present")
        self.assertEqual(entities["USO DE MEDICAÇÕES"]["assertion_status"], "absent")
        self.assertEqual(entities["DIARRÉIA"]["assertion_status"], "present")
        self.assertEqual(entities["SANGRAMENTO VIVO"]["assertion_status"], "present")
        self.assertEqual(entities["COÁGULOS"]["assertion_status"], "present")
        self.assertTrue(all(entity.get("chunk_id") for entity in entities.values()))
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)
        self.assertEqual(metrics["empty_chunk_id_count"], 0)
        self.assertEqual(metrics["critical_context_errors"], 0)

    def test_simple_case_with_accents_still_works(self):
        text = "Nega vômitos. Queixa de dor abdominal em epigastro com sensação de estufamento."
        raw_concepts = "\n".join([
            "Vomiting (finding) | source=vômitos",
            "Abdominal pain (finding) | source=dor abdominal",
            "Epigastric pain (finding) | source=epigastro",
            "Abdominal distension (finding) | source=sensação de estufamento",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["vômitos"]["assertion_status"], "absent")
        self.assertEqual(entities["dor abdominal"]["assertion_status"], "present")
        self.assertEqual(entities["epigastro"]["assertion_status"], "present")
        self.assertEqual(entities["sensação de estufamento"]["assertion_status"], "present")


class PhysicalExamSemanticRegressionTest(unittest.TestCase):
    def _entities_by_surface(self, chunk):
        return {entity["surface_span"]: entity for entity in chunk["clinical_entities"]}

    def test_afebril_is_lexicalized_negation(self):
        text = "Paciente afebril."
        state = assertion_detection_state({"chunks": [_clinical_chunk(text)]})
        entity = state["chunks"][0]["clinical_entities"][0]

        self.assertEqual(entity["original_text"], "afebril")
        self.assertEqual(entity["normalized_entity"], "Fever")
        self.assertEqual(entity["derivation_type"], "lexicalized_negation")
        self.assertEqual(entity["assertion_status"], "absent")
        _assert_fhir_disabled(self, entity)

    def test_eupneica_and_room_air_are_not_lab_or_medication(self):
        text = "Paciente eupneica em ar ambiente."
        raw_concepts = "\n".join([
            "Breathing (observable entity) | source=eupneica",
            "Room air (substance) | source=ar ambiente",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["eupneica"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["eupneica"]["semantic_role"], "clinical_finding")
        self.assertEqual(entities["eupneica"]["assertion_status"], "present")
        self.assertEqual(entities["ar ambiente"]["semantic_type"], "respiratory_support_context")
        self.assertEqual(entities["ar ambiente"]["semantic_role"], "qualifier")
        self.assertNotEqual(entities["ar ambiente"]["semantic_type"], "medication")
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)

    def test_cardiovascular_header_and_findings(self):
        text = "Aparelho Cardiovascular: Ritmo Regular, 2 Tempos Batimentos Normofonéticos, sem Sopros."
        raw_concepts = "\n".join([
            "Cardiovascular structure (body structure) | source=Aparelho Cardiovascular",
            "Heart rate (observable entity) | source=Ritmo Regular",
            "Heart sounds (observable entity) | source=Batimentos Normofonéticos",
            "Heart murmur (finding) | source=Sopros",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["Aparelho Cardiovascular"]["semantic_role"], "section_header")
        self.assertEqual(entities["Ritmo Regular"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["Ritmo Regular"]["semantic_role"], "clinical_finding")
        self.assertEqual(entities["Ritmo Regular"]["normalized_entity"], "Regular heart rhythm")
        self.assertNotEqual(entities["Ritmo Regular"]["normalized_entity"], "Heart rate")
        self.assertEqual(entities["Batimentos Normofonéticos"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["Batimentos Normofonéticos"]["normalized_entity"], "Normal heart sounds")
        self.assertEqual(entities["Sopros"]["assertion_status"], "absent")
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)

    def test_pulmonary_header_and_findings(self):
        text = "Aparelho Pulmonar: Murmúrio Vesicular Universalmente Diminuído sem Ruídos Adventícios."
        raw_concepts = "\n".join([
            "Pulmonary structure (body structure) | source=Aparelho Pulmonar",
            "Breath sounds (observable entity) | source=Murmúrio Vesicular Universalmente Diminuído",
            "Adventitious breath sounds (finding) | source=Ruídos Adventícios",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["Aparelho Pulmonar"]["semantic_role"], "section_header")
        self.assertEqual(entities["Murmúrio Vesicular Universalmente Diminuído"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["Murmúrio Vesicular Universalmente Diminuído"]["semantic_role"], "clinical_finding")
        self.assertEqual(entities["Murmúrio Vesicular Universalmente Diminuído"]["assertion_status"], "present")
        self.assertEqual(entities["Ruídos Adventícios"]["assertion_status"], "absent")
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)

    def test_body_site_header_and_physical_exam_findings(self):
        text = "Abdomen: globoso, Ruídos Hidroaéreos presentes, indolor."
        raw_concepts = "\n".join([
            "Abdomen structure (body structure) | source=Abdomen",
            "Globose abdomen (observable entity) | source=globoso",
            "Bowel sounds present (observable entity) | source=Ruídos Hidroaéreos presentes",
            "Pain (finding) | source=indolor",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})
        entities = self._entities_by_surface(state["chunks"][0])

        self.assertEqual(entities["Abdomen"]["semantic_role"], "section_header")
        self.assertEqual(entities["globoso"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["globoso"]["semantic_role"], "clinical_finding")
        self.assertEqual(entities["Ruídos Hidroaéreos presentes"]["semantic_type"], "physical_exam_finding")
        self.assertEqual(entities["Ruídos Hidroaéreos presentes"]["semantic_role"], "clinical_finding")
        self.assertEqual(entities["indolor"]["assertion_status"], "absent")
        self.assertEqual(entities["indolor"]["normalized_entity"], "Pain")
        for entity in entities.values():
            _assert_fhir_disabled(self, entity)

    def test_assertion_detection_never_emits_real_fhir_resources(self):
        text = "Aparelho Pulmonar: eupneica em ar ambiente sem Sopros."
        raw_concepts = "\n".join([
            "Pulmonary structure (body structure) | source=Aparelho Pulmonar",
            "Breathing (observable entity) | source=eupneica",
            "Room air (substance) | source=ar ambiente",
            "Heart murmur (finding) | source=Sopros",
        ])
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, raw_concepts)]})

        for entity in state["chunks"][0]["clinical_entities"]:
            _assert_fhir_disabled(self, entity)


class GoldAndMetricsTest(unittest.TestCase):
    def test_gold_set_sample_loads(self):
        path = Path("tests/fixtures/gold_assertion_ptbr.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

        self.assertGreaterEqual(len(rows), 20)
        for row in rows:
            self.assertIn("id", row)
            self.assertIn("text", row)
            self.assertIsInstance(row.get("entities"), list)
            for entity in row["entities"]:
                self.assertEqual(row["text"][entity["start"]:entity["end"]].casefold(), entity["text"].casefold())

    def test_engineering_and_scientific_metrics_are_separate(self):
        text = "Nega febre."
        state = assertion_detection_state({"chunks": [_clinical_chunk(text, "Fever (finding) | source=febre")]})
        metrics = state["chunks"][0]["context_metrics"]

        self.assertTrue(ENGINEERING_METRIC_KEYS.issubset(metrics["engineering"].keys()))
        self.assertTrue(SCIENTIFIC_METRIC_KEYS.issubset(metrics["scientific"].keys()))
        self.assertIsNone(empty_scientific_metrics()["entity_precision"])

    def test_scientific_metric_function_computes_basic_scores(self):
        gold = [{"text": "febre", "start": 5, "end": 10, "assertion_status": "absent", "experiencer": "patient"}]
        pred = [{"original_text": "febre", "character_offsets": {"start": 5, "end": 10}, "assertion_status": "absent", "experiencer": "patient", "source_span": {"text": "febre", "start": 5, "end": 10}}]
        metrics = evaluate_assertion_predictions(gold, pred)

        self.assertEqual(metrics["entity_precision"], 1.0)
        self.assertEqual(metrics["assertion_accuracy"], 1.0)


class AssertionLLMValidatorTest(unittest.TestCase):
    def test_disabled_validator_does_not_change_deterministic_result(self):
        validator = AssertionLLMValidator(enabled=False)
        decision = {
            "sentence": "Sem melhora da dor.",
            "entity": "dor",
            "candidate_assertion_status": "present",
            "cue": "Sem melhora",
            "scope": "Sem melhora",
            "rule_ids_applied": ["pseudo_sem_melhora"],
            "requires_human_review": True,
        }

        self.assertFalse(validator.should_validate(decision))
        result = validator.validate_assertion_with_llm(decision)
        self.assertEqual(result["validated_assertion_status"], "present")
        self.assertTrue(result["requires_human_review"])


if __name__ == "__main__":
    unittest.main()
