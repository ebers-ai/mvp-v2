# ingestion_api

Primeiro estágio da pipeline. Recebe o texto clínico bruto e gera o `IngestionResult` que
alimenta todo o restante do fluxo (ver [pipe/README.md](../README.md)).

## Endpoints

- `GET /health`
- `POST /documents` (alias: `POST /ingest`)

## Entrada

Não lê nenhum artefato anterior — é o ponto de entrada do pipeline. Corpo da requisição:

| Campo | Obrigatório | Descrição |
|---|---|---|
| `text` ou `clinical_text_raw` | um dos dois | texto clínico bruto |
| `run_id`, `document_id`, `correlation_id` | não | gerados via `uuid4()` se ausentes |
| `source` | não | metadado livre sobre a origem do documento |

## Saída

Schema `IngestionResult` → `raw_document.v1.json`.

```json
{
  "status": "completed",
  "requires_human_review": false,
  "raw_document": { "text": "...", "text_sha256": "...", "source": null },
  "summary": { "chars": 0, "lines": 0 }
}
```

`text_sha256` é o hash do texto bruto — serve tanto para deduplicação quanto para verificar
integridade quando o artefato é recarregado por outro serviço (`load_artifact` recalcula o
hash e falha se não bater).

## O que acontece internamente

`pipe/ingestion_api/service.py:ingest_document`:

1. Extrai `text`/`clinical_text_raw`; lança erro se ambos vierem vazios.
2. Preenche `run_id`/`document_id`/`correlation_id` ausentes.
3. Calcula `sha256` do texto.
4. Monta o envelope, valida contra `pipe/contracts/ingestion_result.v1.schema.json`.
5. Grava o artefato (`write_artifact`) e um snapshot de debug (`write_debug_snapshot`).

`requires_human_review` é sempre `false` nesta etapa — nenhuma decisão clínica acontece aqui
ainda.

## Variáveis de ambiente

Nenhuma específica deste serviço. Usa as globais de artefato (`PIPE_ARTIFACT_ROOT`,
`PIPE_DEBUG_ROOT`) compartilhadas por todos os serviços via `pipe/contracts/artifacts.py`.

## Rodar localmente

```bash
uvicorn pipe.ingestion_api.server.webapp:app --host 0.0.0.0 --port 8080
```
