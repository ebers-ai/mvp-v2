from __future__ import annotations

import os
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

from pipe.contracts.artifacts import load_artifact, path_from_uri
from pipe.server import services_runner


class ServicesRunnerTests(unittest.TestCase):
    def _env(self, tmp: str):
        return patch.dict(
            os.environ,
            {
                "PIPE_ARTIFACT_ROOT": str(Path(tmp) / "artifacts"),
                "PIPE_DEBUG_ROOT": str(Path(tmp) / "debug"),
                "SNOMED_VECTOR_DB": "false",
                "FHIR_STORE_URL": "",
            },
        )

    def test_services_pipeline_blocks_publication_without_fhir_store(self):
        with tempfile.TemporaryDirectory() as tmp, self._env(tmp):
            state = services_runner.run_services_pipeline(
                text="Paciente refere dor abdominal. Nega febre.",
                session_id="runner-publication-block",
                user_id="tester",
            )
            self.assertEqual(state["status"], "completed")
            receipt = load_artifact(state["artifacts"]["FhirPublicationReceipt"])
            self.assertFalse(receipt["published"])
            self.assertIn("missing_fhir_store_url", receipt["receipt"]["blocked_reasons"])

    def test_resume_skips_completed_stages_after_assertion_failure(self):
        with tempfile.TemporaryDirectory() as tmp, self._env(tmp):
            counts: dict[tuple[str, str], int] = defaultdict(int)
            real_call = services_runner._call_service

            def flaky_call(service: str, path: str, payload: dict):
                key = (service, path)
                counts[key] += 1
                if key == ("ai_extraction", "/assertions") and counts[key] == 1:
                    raise RuntimeError("forced assertion failure")
                return real_call(service, path, payload)

            kwargs = {
                "text": "Paciente refere dor abdominal. Nega febre.",
                "session_id": "runner-resume",
                "user_id": "tester",
            }
            with patch.object(services_runner, "_call_service", side_effect=flaky_call):
                with self.assertRaises(RuntimeError):
                    services_runner.run_services_pipeline(**kwargs)
                state = services_runner.run_services_pipeline(**kwargs)

            self.assertEqual(state["status"], "completed")
            self.assertEqual(counts[("ingestion_api", "/documents")], 1)
            self.assertEqual(counts[("document_preparation", "/prepare")], 1)
            self.assertEqual(counts[("ai_extraction", "/concepts")], 1)
            self.assertEqual(counts[("ai_extraction", "/assertions")], 2)

    def test_artifact_validation_detects_sha_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp, self._env(tmp):
            state = services_runner.run_services_pipeline(
                text="Paciente refere dor abdominal.",
                session_id="runner-sha",
                user_id="tester",
            )
            ref = state["artifacts"]["IngestionResult"]
            path_from_uri(ref["uri"]).write_text("{}", encoding="utf-8")
            self.assertFalse(services_runner._artifact_is_valid(ref))

    def test_new_services_do_not_import_legacy_agent(self):
        roots = [
            Path("pipe/ingestion_api"),
            Path("pipe/document_preparation"),
            Path("pipe/ai_extraction"),
            Path("pipe/terminology_mapper"),
            Path("pipe/fhir_transaction_factory"),
            Path("pipe/entity_reconciliation"),
            Path("pipe/grounding_validator"),
            Path("pipe/ig_profile_validator"),
            Path("pipe/fhir_upsert_service"),
        ]
        offenders = []
        for root in roots:
            for path in root.rglob("*.py"):
                text = path.read_text(encoding="utf-8")
                if "from pipe.agent" in text or "import pipe.agent" in text:
                    offenders.append(str(path))
        self.assertEqual(offenders, [])
