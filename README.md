# Ebers IA — pipeline clínica (modo `services`)

Pipeline de extração clínica dividida em nove serviços independentes (Cloud Run), orquestrados
pelo Django em `backend/workflow`. Cada serviço lê e publica artefatos com contrato de schema
próprio (`pipe/contracts/`), rastreáveis por `run_id`/`document_id`/`correlation_id`.

## Fluxo

```mermaid
flowchart LR
  ING["ingestion_api"] --> DPs

  subgraph DPs["document_preparation · /prepare"]
    direction TB
    dp1[preprocess] --> dp2[anonymize] --> dp3[segment]
  end

  DPs --> AEs

  subgraph AEs["ai_extraction"]
    direction TB
    ae1["/categorize"] --> ae2["/concepts · normalize+concepts"] --> ae3["/assertions"]
  end

  AEs --> TM["terminology_mapper · /snomed"]
  TM --> FTF["fhir_transaction_factory · /transactions"]
  FTF --> ER["entity_reconciliation · /reconcile"]
  FTF --> GV["grounding_validator · /validate"]
  ER --> IG["ig_profile_validator · /validate"]
  GV --> IG
  IG --> UP["fhir_upsert_service · /upsert"]
```

## O que cada etapa faz

| Serviço | Endpoint | O que faz |
|---|---|---|
| `ingestion_api` | `POST /documents` | Recebe o texto bruto, calcula hash (dedup) e gera o `IngestionResult`. |
| `document_preparation` | `POST /prepare` | Segmenta o texto em blocos por título (`preprocess`), redige PHI (`anonymize`) e fatia os blocos em chunks processáveis (`segment`). |
| `ai_extraction` | `POST /categorize` | Classifica cada chunk em `Clinical`/`Diagnostics`/`Medications`/`Workflow`/`Non-Clinical`. |
| `ai_extraction` | `POST /concepts` | Expande siglas e normaliza o texto, depois extrai conceitos clínicos ancorados a um span literal do chunk. |
| `ai_extraction` | `POST /assertions` | Detecta negação, temporalidade e sujeito (paciente/familiar) para cada conceito. |
| `terminology_mapper` | `POST /snomed` | Codifica cada entidade com o candidato SNOMED CT mais próximo. |
| `fhir_transaction_factory` | `POST /transactions` | Monta o Bundle FHIR candidato; bloqueia entradas sem código SNOMED, com assertion `absent`/`possible`, ou marcadas para revisão. |
| `entity_reconciliation` | `POST /reconcile` | Decide, por entidade, se cria, atualiza ou encerra um recurso — ou se exige revisão humana em caso de duplicidade/ambiguidade. |
| `grounding_validator` | `POST /validate` | Confirma que cada span do Bundle candidato existe de fato no texto preparado. |
| `ig_profile_validator` | `POST /validate` | Valida a estrutura do Bundle, o resultado do grounding e se há revisão humana pendente, antes da publicação. |
| `fhir_upsert_service` | `POST /upsert` | Publica o Bundle validado no FHIR store; bloqueia se a validação falhar, houver revisão pendente ou o destino não estiver configurado. |
