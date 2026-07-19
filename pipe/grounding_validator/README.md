# grounding_validator

Confirma que cada span do Bundle FHIR candidato realmente existe no texto **anterior** à
normalização (ver [pipe/README.md](../README.md)).

## Endpoint

`POST /validate`

## Entrada

- `FhirTransactionCandidate` (obrigatório)
- `DocumentPreparationResult` (opcional — sem ele, a checagem é feita contra uma lista vazia
  de chunks, e tudo falha)

## Saída

Schema `GroundingValidationResult` → `grounding_validation_result.v1.json`.

`findings[]` com `entity_id`, `valid`, `source_span`, `reason`
(`"source_span_not_found_in_prepared_document"` quando falha). `valid` agrega todos os
`findings`. `status` = `"completed"` ou `"blocked"`.

## O que acontece internamente

`_span_exists_in_chunks` (`pipe/grounding_validator/service.py`) faz correspondência de
substring literal do `source_span.text` de cada entrada do Bundle contra o campo
`chunk.anon` de cada chunk do `DocumentPreparationResult`.

O ponto relevante: `DocumentPreparationResult.chunks[].anon` é o texto **anterior** à
normalização/expansão de siglas feita em `ai_extraction`. Isso significa que este serviço já
tem, em tese, o que precisa para rejeitar um conceito que só existe por causa de uma
alucinação de normalização (o texto expandido não aparece no chunk original) — é o
verificador mais barato de conectar a essa classe de erro.

## Variáveis de ambiente

Nenhuma específica deste serviço.

## Rodar localmente

```bash
uvicorn pipe.grounding_validator.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- A correspondência é por substring exata — não há normalização de espaço/acentuação como em
  `_find_span_offsets` (`ai_extraction`/`terminology_mapper`), então pequenas diferenças de
  formatação entre o span e o chunk original podem gerar falso negativo.
- Usa `status="blocked"`, enquanto o resto do pipeline usa `"review_required"` para o mesmo
  tipo de situação (uma entidade que precisa de revisão antes de seguir) — o runner do Django
  em `backend/workflow/runner.py` não trata os dois como equivalentes hoje.
