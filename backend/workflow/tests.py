from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

from django.test import Client, TestCase

from .models import ArtifactReference, PipelineRun, PipelineStageExecution
from . import runner


class WorkflowOrchestratorTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {
                "PIPE_ARTIFACT_ROOT": str(Path(self.tmp.name) / "artifacts"),
                "PIPE_DEBUG_ROOT": str(Path(self.tmp.name) / "debug"),
                "SNOMED_VECTOR_DB": "false",
                "FHIR_STORE_URL": "",
            },
        )
        self.env.start()
        self.client = Client()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_run_endpoint_coordinates_services_and_persists_checkpoints(self):
        response = self.client.post(
            "/workflow/runs/",
            data=json.dumps({"text": "Paciente refere dor abdominal. Nega febre.", "session_id": "django-test"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 202)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["run"]["status"], "completed")
        self.assertEqual(PipelineRun.objects.count(), 1)
        self.assertEqual(PipelineStageExecution.objects.count(), len(runner.PIPELINE_STAGES))
        self.assertEqual(ArtifactReference.objects.count(), 10)
        receipt = ArtifactReference.objects.get(schema_name="FhirPublicationReceipt")
        self.assertTrue(receipt.uri.startswith("file://"))

    def test_run_endpoint_can_start_background_execution(self):
        run = runner.get_or_create_run(
            text="Paciente refere dor abdominal.",
            session_id="django-async",
            user_id="tester",
        )
        run.status = "running"
        run.save(update_fields=["status", "updated_at"])

        with patch("workflow.views.start_pipeline_background", return_value=run) as mocked:
            response = self.client.post(
                "/workflow/runs/",
                data=json.dumps({"text": "Paciente refere dor abdominal.", "session_id": "django-async", "async": True}),
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["run"]["status"], "running")
        self.assertEqual(len(response.json()["run"]["stages"]), len(runner.PIPELINE_STAGES))
        mocked.assert_called_once()

    def test_resume_skips_completed_stages_after_failure(self):
        counts: dict[tuple[str, str], int] = defaultdict(int)
        real_call = runner.call_service

        def flaky_call(service: str, path: str, payload: dict):
            key = (service, path)
            counts[key] += 1
            if key == ("ai_extraction", "/assertions") and counts[key] == 1:
                raise RuntimeError("forced assertion failure")
            return real_call(service, path, payload)

        kwargs = {
            "text": "Paciente refere dor abdominal. Nega febre.",
            "session_id": "django-resume",
            "user_id": "tester",
        }
        with patch.object(runner, "call_service", side_effect=flaky_call):
            with self.assertRaises(RuntimeError):
                runner.run_pipeline(**kwargs)
            run = runner.run_pipeline(**kwargs)

        self.assertEqual(run.status, "completed")
        self.assertEqual(counts[("ingestion_api", "/documents")], 1)
        self.assertEqual(counts[("document_preparation", "/prepare")], 1)
        self.assertEqual(counts[("ai_extraction", "/concepts")], 1)
        self.assertEqual(counts[("ai_extraction", "/assertions")], 2)

    def test_run_detail_returns_not_found(self):
        response = self.client.get("/workflow/runs/00000000-0000-0000-0000-000000000001/")
        self.assertEqual(response.status_code, 404)

    def test_runs_endpoint_filters_review_required_with_reason(self):
        self.client.post(
            "/workflow/runs/",
            data=json.dumps({"text": "Paciente refere dor abdominal. Nega febre.", "session_id": "django-review-list"}),
            content_type="application/json",
        )

        response = self.client.get("/workflow/runs/?status=review_required")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["runs"]), 1)
        self.assertTrue(payload["runs"][0]["review_reasons"])
        serialized_reasons = json.dumps(payload["runs"][0]["review_reasons"])
        self.assertIn("missing_snomed_candidate", serialized_reasons)

    def test_artifact_endpoint_exposes_payload_and_human_correction_invalidates_downstream(self):
        response = self.client.post(
            "/workflow/runs/",
            data=json.dumps({"text": "Paciente refere dor abdominal. Nega febre.", "session_id": "django-review"}),
            content_type="application/json",
        )
        run_id = response.json()["run"]["run_id"]

        detail = self.client.get(f"/workflow/runs/{run_id}/artifacts/TerminologyMappingResult/")
        self.assertEqual(detail.status_code, 200)
        payload = detail.json()["payload"]
        self.assertEqual(payload["status"], "review_required")
        old_sha = detail.json()["artifact"]["sha256"]

        for index, mapping in enumerate(payload["terminology_mappings"]):
            mapping["selected_snomed"] = {
                "code": f"12345000{index}",
                "display": mapping["source_concept"],
                "match_type": "human",
            }
            mapping["requires_human_review"] = False
            mapping["review_reason"] = ""
        payload["status"] = "completed"

        correction = self.client.post(
            f"/workflow/runs/{run_id}/artifacts/TerminologyMappingResult/",
            data=json.dumps({"payload": payload, "edited_by": "clinician", "resume": False}),
            content_type="application/json",
        )

        self.assertEqual(correction.status_code, 202)
        corrected = correction.json()
        self.assertTrue(corrected["ok"])
        self.assertNotEqual(corrected["artifact"]["sha256"], old_sha)
        self.assertEqual(corrected["run"]["status"], "pending")
        self.assertEqual(ArtifactReference.objects.get(schema_name="TerminologyMappingResult").sha256, corrected["artifact"]["sha256"])
        self.assertFalse(ArtifactReference.objects.filter(schema_name="FhirTransactionCandidate").exists())
        self.assertEqual(PipelineStageExecution.objects.get(stage="terminology_mapper_snomed").status, "completed")
        self.assertEqual(PipelineStageExecution.objects.get(stage="fhir_transaction_factory").status, "pending")
        run = PipelineRun.objects.get(run_id=run_id)
        review = run.metadata["human_reviews"][0]
        self.assertTrue(review["field_diffs"])
        self.assertTrue(any(diff["path"].startswith("/terminology_mappings/0/selected_snomed") for diff in review["field_diffs"]))

        gold = self.client.get("/workflow/gold-set.jsonl")
        self.assertEqual(gold.status_code, 200)
        gold_lines = [json.loads(line) for line in gold.content.decode("utf-8").splitlines() if line.strip()]
        self.assertTrue(any(line["path"].startswith("/terminology_mappings/0/selected_snomed") for line in gold_lines))

# Create your tests here.
