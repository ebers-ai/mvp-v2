# ig_profile_validator

Valida a estrutura do Bundle candidato e agrega os resultados de `entity_reconciliation` e
`grounding_validator` antes da publicação (ver [pipe/README.md](../README.md)).

## Endpoint

`POST /validate`

## Entrada

- `FhirTransactionCandidate` (obrigatório)
- `ReconciliationResult` (opcional — ausência é tratada como "nenhuma decisão pendente")
- `GroundingValidationResult` (opcional — ausência é tratada como "grounding válido")

## Saída

Schema `FhirValidationResult` → `fhir_validation_result.v1.json`.

`valid` (bool), `issues[]` com `severity`/`code`/`message`, `status` = `"completed"` ou
`"blocked"`.

## O que acontece internamente

`validate_fhir` (`pipe/ig_profile_validator/service.py`) soma quatro checagens:

1. `bundle_candidate.resourceType == "Bundle"` e `type == "transaction"`.
2. `grounding.valid` é `true` (ver `grounding_validator`).
3. Nenhuma decisão de `entity_reconciliation` é `"revisaoHumana"`.
4. Cada `entry` do Bundle tem `resource.resourceType` e `request`.

`valid = true` só se nenhum `issue` tiver `severity: "error"`.

## Variáveis de ambiente

Nenhuma específica deste serviço.

## Rodar localmente

```bash
uvicorn pipe.ig_profile_validator.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- Apesar do nome, este serviço **não valida contra um perfil FHIR / Implementation Guide
  real** — não há biblioteca de validação FHIR (`fhir.resources` ou equivalente) nem
  terminology server envolvidos. As quatro checagens são estruturais e de coerência entre
  artefatos do próprio pipeline, não de conformidade com um IG publicado.
