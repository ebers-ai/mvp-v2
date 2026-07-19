# fhir_transaction_factory

Monta o Bundle FHIR `transaction` candidato a partir das entidades já codificadas em SNOMED
(ver [pipe/README.md](../README.md)).

## Endpoint

`POST /transactions`

## Entrada

Artefato `TerminologyMappingResult` → `terminology_mappings`.

## Saída

Schema `FhirTransactionCandidate` → `fhir_transaction_candidate.v1.json`.

| Campo | Conteúdo |
|---|---|
| `bundle_candidate.entry[]` | um recurso FHIR por entidade publicável, com `fullUrl`, `resource`, `request` (`POST`) e `source_span` |
| `bundle_candidate.blocked_entities[]` | `entity_id`, `reason`, `source_span` das entidades **não** publicadas |
| `provenance_draft` | rascunho de `Provenance` referenciando as entidades publicadas |
| `status` | `"review_required"` se houver qualquer `blocked_entities`, senão `"completed"` |

## O que acontece internamente

`_resource_for_mapping` (`pipe/fhir_transaction_factory/service.py`) só constrói um recurso
quando **todas** as condições abaixo são verdadeiras:

- `requires_human_review` é falso;
- existe `selected_snomed`;
- `assertion_status` não é `"absent"` nem `"possible"`.

Qualquer mapeamento que falhe uma dessas condições vai para `blocked_entities` com o
`review_reason` herdado da etapa anterior (ou `"not_publishable_before_reconciliation"` se não
houver motivo explícito).

O único `resourceType` gerado hoje é `Observation` (`code.coding` em SNOMED CT, `valueBoolean:
true`, `extension` com o `source_span` original). Não há geração de `Condition`,
`MedicationStatement`, `MedicationRequest` ou `FamilyMemberHistory` — todo conceito clínico,
independente do tipo semântico, vira o mesmo tipo de recurso.

## Variáveis de ambiente

Nenhuma específica deste serviço.

## Rodar localmente

```bash
uvicorn pipe.fhir_transaction_factory.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- Mapeamento fixo em `Observation` para qualquer conceito — um diagnóstico confirmado, uma
  medicação ativa e um achado de exame físico geram o mesmo `resourceType`, o que não reflete
  a política de decisão FHIR descrita em `docs/roadmap_assertion_para_fhir.md` (seção 7.2).
