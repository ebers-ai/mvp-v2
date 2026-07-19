from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from pipe.contracts.artifacts import path_from_uri

from .models import ArtifactReference, PipelineRun, PipelineStageExecution, PromptTemplate, PromptVersion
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

    def _jwt_header(self, *, is_staff: bool = False) -> dict[str, str]:
        User = get_user_model()
        email = "prompt.editor@example.com" if is_staff else "prompt.reader@example.com"
        username = "prompt.editor" if is_staff else "prompt.reader"
        User.objects.create_user(
            username=username,
            email=email,
            password="senha-forte",
            is_staff=is_staff,
        )
        login = self.client.post(
            "/auth/jwt/",
            data=json.dumps({"email": email, "password": "senha-forte"}),
            content_type="application/json",
        )
        return {"HTTP_AUTHORIZATION": f"Bearer {login.json()['access']}"}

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

    def test_delete_run_removes_database_rows_and_artifact_directory(self):
        response = self.client.post(
            "/workflow/runs/",
            data=json.dumps({"text": "Paciente refere dor abdominal. Nega febre.", "session_id": "django-delete"}),
            content_type="application/json",
        )
        run_id = response.json()["run"]["run_id"]
        artifact = ArtifactReference.objects.filter(run__run_id=run_id).first()
        self.assertIsNotNone(artifact)
        artifact_path = path_from_uri(artifact.uri)
        run_artifact_dir = artifact_path.parents[1]
        self.assertTrue(run_artifact_dir.exists())

        delete = self.client.delete(f"/workflow/runs/{run_id}/")

        self.assertEqual(delete.status_code, 200)
        payload = delete.json()
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["artifact_dir_removed"])
        self.assertFalse(PipelineRun.objects.filter(run_id=run_id).exists())
        self.assertFalse(ArtifactReference.objects.filter(run__run_id=run_id).exists())
        self.assertFalse(run_artifact_dir.exists())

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

    def test_django_jwt_login_refresh_and_me(self):
        User = get_user_model()
        User.objects.create_user(
            username="dra.ebers",
            email="dra.ebers@example.com",
            password="senha-forte",
            first_name="Dra.",
            last_name="Ebers",
        )

        login = self.client.post(
            "/auth/jwt/",
            data=json.dumps({"email": "dra.ebers@example.com", "password": "senha-forte"}),
            content_type="application/json",
        )

        self.assertEqual(login.status_code, 200)
        login_payload = login.json()
        self.assertTrue(login_payload["ok"])
        self.assertEqual(login_payload["token_type"], "Bearer")
        self.assertTrue(login_payload["access"])
        self.assertTrue(login_payload["refresh"])
        self.assertEqual(login_payload["user"]["email"], "dra.ebers@example.com")

        me = self.client.get("/auth/me/", HTTP_AUTHORIZATION=f"Bearer {login_payload['access']}")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["username"], "dra.ebers")

        refresh = self.client.post(
            "/auth/jwt/refresh/",
            data=json.dumps({"refresh": login_payload["refresh"]}),
            content_type="application/json",
        )
        self.assertEqual(refresh.status_code, 200)
        self.assertTrue(refresh.json()["access"])

    def test_register_creates_django_user_and_returns_jwt(self):
        response = self.client.post(
            "/auth/register/",
            data=json.dumps(
                {
                    "name": "Dra Ebers",
                    "email": "nova.ebers@example.com",
                    "password": "senha-forte-123",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["user"]["email"], "nova.ebers@example.com")
        self.assertEqual(payload["user"]["username"], "nova.ebers")
        self.assertTrue(payload["access"])
        self.assertTrue(payload["refresh"])

        duplicate = self.client.post(
            "/auth/register/",
            data=json.dumps(
                {
                    "name": "Outra Ebers",
                    "email": "nova.ebers@example.com",
                    "password": "senha-forte-123",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["error"], "email_already_exists")

    def test_prompt_catalog_is_listed_for_authenticated_users(self):
        response = self.client.get("/workflow/prompts/", **self._jwt_header())

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["can_edit"])
        keys = {item["key"] for item in payload["prompts"]}
        self.assertEqual(
            keys,
            {
                "document_preparation.segmentar_em_blocos",
                "document_preparation.anon_chat_phi",
                "ai_extraction.categorize",
                "ai_extraction.normalize",
                "ai_extraction.intl_clinical_terms",
            },
        )

    def test_prompt_update_requires_staff_and_valid_placeholders(self):
        reader_header = self._jwt_header()
        key = "ai_extraction.normalize"
        denied = self.client.patch(
            f"/workflow/prompts/{key}/",
            data=json.dumps({"content": "Sem placeholder"}),
            content_type="application/json",
            **reader_header,
        )
        self.assertEqual(denied.status_code, 403)

        staff_header = self._jwt_header(is_staff=True)
        invalid = self.client.patch(
            f"/workflow/prompts/{key}/",
            data=json.dumps({"content": "Sem placeholder"}),
            content_type="application/json",
            **staff_header,
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("missing_placeholders:{text}", invalid.json()["details"])

        valid = self.client.patch(
            f"/workflow/prompts/{key}/",
            data=json.dumps({"content": "Normalize isto:\n{text}", "note": "teste"}),
            content_type="application/json",
            **staff_header,
        )
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(valid.json()["prompt"]["active_content"], "Normalize isto:\n{text}")

    def test_runner_reads_active_prompt_overrides_by_service(self):
        self.client.get("/workflow/prompts/", **self._jwt_header(is_staff=True))
        template = PromptTemplate.objects.get(key="ai_extraction.categorize")
        version = PromptVersion.objects.create(
            prompt=template,
            content="Categoria customizada: {text}",
            created_by="test",
            note="override",
        )
        template.active_version = version
        template.save(update_fields=["active_version", "updated_at"])

        overrides = runner._prompt_overrides_for_service("ai_extraction")

        self.assertEqual(overrides["ai_extraction.categorize"], "Categoria customizada: {text}")

# Create your tests here.
