# Ebers Cloud Run Pipeline

This directory now contains the initial deployable split of the clinical
pipeline. The legacy pipeline under `pipe/agent` and `pipe/server` remains in
place while the new services are validated.

## Services

```text
pipe/ingestion_api
pipe/document_preparation
pipe/ai_extraction
pipe/terminology_mapper
pipe/fhir_transaction_factory
pipe/entity_reconciliation
pipe/grounding_validator
pipe/ig_profile_validator
pipe/fhir_upsert_service
pipe/human_review_portal
pipe/ops/dlq_manager
```

Each service has:

```text
agent/graph.py
agent/tools.py
agent/prompts.py
server/webapp.py
debug_states/.gitkeep
Dockerfile
```

## Local Flow

```text
Ingestion API
-> Document Preparation
-> AI Extraction /categorize
-> Terminology Mapper /concepts
-> AI Extraction /assertions
-> Terminology Mapper /snomed
-> FHIR Transaction Factory
-> Entity Reconciliation
-> Grounding Validator
-> IG Profile Validator
-> FHIR Upsert Service
```

Run locally:

```bash
python pipe/scripts/run_pipeline_local.py --text "Paciente refere dor abdominal. Nega febre."
```

By default, the new services execute their graphs and artifact/debug behavior
without invoking the legacy clinical nodes. To call the existing node functions
from `pipe/agent/workflow.py`, set:

```bash
PIPE_ENABLE_LEGACY_ADAPTERS=true
```

The legacy pipeline is intentionally preserved until the split services have
comparative tests and production-ready integrations.
