# entity_reconciliation

Decide, por grupo de entidade, se cria, atualiza, encerra ou exige revisão humana antes de
publicar (ver [pipe/README.md](../README.md)).

## Endpoint

`POST /reconcile`

## Entrada

Artefato `FhirTransactionCandidate` → `bundle_candidate`.

## Saída

Schema `ReconciliationResult` → `reconciliation_result.v1.json`.

`decisions[]`, cada uma com `decision` ∈:

| Valor | Quando |
|---|---|
| `criarRecurso` | grupo com exatamente 1 entrada |
| `criarNovoEpisodio` | grupo com mais de 1 entrada (heurística — ver limitações) |
| `revisaoHumana` | entidade que já veio em `blocked_entities` do estágio anterior |
| `atualizarRecurso`, `encerrarRecurso`, `manterComoEvidencia`, `naoPublicar` | valores previstos no schema, não emitidos pela implementação atual |

`status` = `"review_required"` se qualquer decisão for `revisaoHumana`, senão `"completed"`.

## O que acontece internamente

`pipe/entity_reconciliation/service.py:reconcile`:

1. Agrupa as entradas de `bundle_candidate.entry` por `resource.code.text` (ou `entity_id` se
   não houver código).
2. Grupo com 1 entrada → `criarRecurso`. Grupo com mais de 1 → `criarNovoEpisodio` — não há
   comparação de data, seção de origem ou contexto clínico entre as entradas do grupo.
3. Toda entrada de `bundle_candidate.blocked_entities` (as que `fhir_transaction_factory` não
   conseguiu publicar) vira uma decisão `revisaoHumana`.

## Variáveis de ambiente

Nenhuma específica deste serviço.

## Rodar localmente

```bash
uvicorn pipe.entity_reconciliation.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- O agrupamento por texto do código é ingênuo: duas entidades com o mesmo código em momentos
  clínicos diferentes (ex.: "edema" ausente num dia, presente em outro) caem na mesma regra de
  "mais de uma entrada" sem diferenciar se é conflito real ou evolução temporal legítima —
  é exatamente o problema que a consolidação de corpus por admissão (não implementada; ver
  `docs/roadmap_assertion_para_fhir.md`, Estágio 1) resolveria antes desta etapa.
- `atualizarRecurso`, `encerrarRecurso`, `manterComoEvidencia` e `naoPublicar` existem no
  vocabulário de decisão (`VALID_DECISIONS`) mas nenhuma condição no código atual os produz.
