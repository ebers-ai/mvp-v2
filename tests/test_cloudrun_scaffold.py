from __future__ import annotations

import importlib
import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


SERVICE_MODULES = [
    "pipe.ingestion_api.server.webapp",
    "pipe.document_preparation.server.webapp",
    "pipe.ai_extraction.server.webapp",
    "pipe.terminology_mapper.server.webapp",
    "pipe.fhir_transaction_factory.server.webapp",
    "pipe.entity_reconciliation.server.webapp",
    "pipe.grounding_validator.server.webapp",
    "pipe.ig_profile_validator.server.webapp",
    "pipe.fhir_upsert_service.server.webapp",
]

SERVICE_PACKAGES = [
    "ingestion_api",
    "document_preparation",
    "ai_extraction",
    "terminology_mapper",
    "fhir_transaction_factory",
    "entity_reconciliation",
    "grounding_validator",
    "ig_profile_validator",
    "fhir_upsert_service",
]


class CloudRunScaffoldTests(unittest.TestCase):
    def test_all_webapps_import_and_health(self):
        for module_name in SERVICE_MODULES:
            with self.subTest(module=module_name):
                module = importlib.import_module(module_name)
                response = TestClient(module.app).get("/health")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], "ok")

    def test_all_contracts_are_valid_json(self):
        contract_files = sorted(Path("pipe/contracts").rglob("*.schema.json"))
        self.assertGreaterEqual(len(contract_files), 17)
        for contract_file in contract_files:
            with self.subTest(contract=str(contract_file)):
                schema = json.loads(contract_file.read_text(encoding="utf-8"))
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertFalse(schema.get("additionalProperties", True))

    def test_all_dockerfiles_exist_and_start_expected_webapp(self):
        for package in SERVICE_PACKAGES:
            with self.subTest(package=package):
                dockerfile = Path("pipe") / package / "Dockerfile"
                self.assertTrue(dockerfile.exists())
                text = dockerfile.read_text(encoding="utf-8")
                self.assertIn(f"uvicorn pipe.{package}.server.webapp:app", text)

    def test_schema_rejects_extra_fields_when_jsonschema_is_installed(self):
        try:
            from jsonschema import Draft202012Validator
        except ModuleNotFoundError:
            self.skipTest("jsonschema is not installed")

        schema = json.loads(Path("pipe/contracts/ingestion_result.v1.schema.json").read_text(encoding="utf-8"))
        payload = {
            "schemaVersion": "1.0.0",
            "run_id": "00000000-0000-0000-0000-000000000001",
            "document_id": "00000000-0000-0000-0000-000000000002",
            "correlation_id": "00000000-0000-0000-0000-000000000003",
            "service": "ingestion_api",
            "status": "completed",
            "requires_human_review": False,
            "review_reason": None,
            "input_artifacts": [],
            "summary": {},
            "created_at": "2026-07-13T00:00:00Z",
            "unexpected": True,
        }

        errors = list(Draft202012Validator(schema).iter_errors(payload))
        self.assertTrue(errors)
