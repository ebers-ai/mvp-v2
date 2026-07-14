# Ebers Cloud Run Pipeline

This directory contains the clinical pipeline split into independently
deployable Cloud Run packages. The legacy pipeline under `pipe/agent` and the
existing backend under `pipe/server` remain in place while the split services
are validated.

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
```

Agent/model services have:

```text
agent/graph.py
agent/tools.py
agent/prompts.py
server/webapp.py
debug_states/.gitkeep
Dockerfile
```

Deterministic HTTP services use `service.py` instead of `agent/`.

## Local Flow

```text
Ingestion API
-> Document Preparation
-> AI Extraction /concepts
-> AI Extraction /assertions
-> Terminology Mapper /snomed
-> FHIR Transaction Factory
-> Entity Reconciliation
-> Grounding Validator
-> IG Profile Validator
-> FHIR Upsert Service
```

The existing backend coordinates local execution. Select the execution mode
explicitly:

```bash
PIPELINE_EXECUTION_MODE=legacy
PIPELINE_EXECUTION_MODE=services
```

`legacy` keeps `/chat` on the monolithic LangGraph. `services` makes `/chat`
call the split services through ArtifactReference checkpoints under
`pipe/artifacts/{run_id}/`.
