# fhir_upsert_service

Publica o Bundle validado no FHIR store configurado — último estágio do pipeline
(ver [pipe/README.md](../README.md)).

## Endpoint

`POST /upsert`

## Entrada

- `FhirValidationResult` (obrigatório)
- `FhirTransactionCandidate` (obrigatório)
- `ReconciliationResult` (opcional — ausência é tratada como "nenhuma decisão pendente")

## Saída

Schema `FhirPublicationReceipt` → `fhir_publication_receipt.v1.json`.

| Campo | Conteúdo |
|---|---|
| `published` | `true` se a publicação foi aceita pelo FHIR store |
| `receipt.blocked_reasons[]` | motivos que impediram a publicação |
| `receipt.response` | `status_code`/`text` da resposta HTTP do store (ou `error`) |

## O que acontece internamente

`publish` (`pipe/fhir_upsert_service/service.py`) bloqueia a publicação, **sem chamar o FHIR
store**, se qualquer uma destas condições for verdadeira:

- `FhirValidationResult.valid` é falso;
- há decisão `"revisaoHumana"` pendente em `ReconciliationResult`;
- `FHIR_STORE_URL` não está configurada.

Caso contrário, faz `POST` síncrono (`httpx`, timeout de 30s) do `bundle_candidate` para
`FHIR_STORE_URL`. Publicação é considerada bem-sucedida se o status HTTP estiver entre 200 e
299; qualquer outra resposta, ou exceção na chamada, vira `blocked_reasons`.

## Variáveis de ambiente

| Var | Uso | Default |
|---|---|---|
| `FHIR_STORE_URL` | endpoint do FHIR store de destino | — (sem ela, publicação é sempre bloqueada) |

## Rodar localmente

```bash
uvicorn pipe.fhir_upsert_service.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- Sem retry nem fila — uma falha de rede ou um store temporariamente indisponível vira
  `blocked_reasons: ["fhir_store_request_failed"]` e a publicação não é reagendada
  automaticamente.
