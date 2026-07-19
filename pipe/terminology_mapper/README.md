# terminology_mapper

Codifica cada entidade com um candidato SNOMED CT (ver [pipe/README.md](../README.md)).

## Endpoint

`POST /snomed`

## Entrada

Artefato `AssertionResultSet` → `assertions`.

## Saída

Schema `TerminologyMappingResult` → `terminology_mapping_result.v1.json`.
`terminology_mappings[]` com `snomed_candidates` (cada item: `conceptId`/`term`/`matched_term`/
`distance`), `selected_snomed` (`code`/`display`/`matched_term`/`distance`/`match_type`),
`requires_human_review`, `review_reason` (`"vector_search_disabled"` quando a busca vetorial não
está configurada, `"missing_snomed_candidate"` quando está configurada mas não achou nada — os
dois motivos eram indistinguíveis antes desta mudança).

## O que acontece internamente

`search_snomed` (`pipe/terminology_mapper/agent/tools.py`) é uma porta reduzida do mesmo mecanismo
que `pipe/agent/workflow.py` usa via `pipe/agent/embeddings.py` na pipeline legada — mesmo modelo,
mesma tabela pgvector, mesma métrica de distância (microsserviços não podem importar `pipe.agent`
diretamente, ver `tests/test_services_runner.py`, daí a porta em vez de import direto). Só executa
busca vetorial se `SNOMED_VECTOR_DB=true` **e** `DATABASE_URL_VECTOR` estiver configurada
(`is_vector_search_configured()`); caso contrário devolve lista vazia para toda entidade. Quando
ativa: embeda o texto do conceito com `sentence-transformers` (modelo cacheado num singleton por
processo — carregado uma vez, não uma vez por entidade) e busca o vizinho mais próximo
(`ORDER BY embedding <=> %s::vector LIMIT 1`) numa tabela `pgvector`, agora também selecionando a
distância de cosseno e o `term_concat` do candidato (antes só o `concept_id` era lido — a distância
era calculada pelo pgvector pra ordenar mas descartada, e `selected_snomed.display` ecoava de
volta o texto de entrada em vez do termo SNOMED real do candidato encontrado).

Pré-requisito pra ver candidatos de verdade: a tabela `snomed_vectors` precisa já estar populada
via `scripts/build_snomed_pgvector.py` (processo offline, fora deste serviço) — ver
[docs/snomed_vector_db.md](../../docs/snomed_vector_db.md).

Nenhuma checagem de plausibilidade é feita sobre o candidato retornado — o vizinho mais próximo
(`k=1`, sem threshold de distância) é aceito diretamente.

## Variáveis de ambiente

| Var | Uso | Default |
|---|---|---|
| `SNOMED_VECTOR_DB` | liga a busca vetorial | `false` (busca sempre vazia) |
| `DATABASE_URL_VECTOR` | string de conexão Postgres/pgvector | — |
| `SNOMED_EMBED_MODEL` | modelo de embedding usado na busca | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| `SNOMED_VECTOR_TABLE` | tabela pgvector consultada | `snomed_vectors` |

## Rodar localmente

```bash
uvicorn pipe.terminology_mapper.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- Com `SNOMED_VECTOR_DB` desligado (default de fábrica), **toda** entidade recebe
  `requires_human_review=true` com motivo `vector_search_disabled` — não é um sinal seletivo até
  a busca vetorial estar de fato configurada em produção.
- Nenhuma validação cruzada do candidato SNOMED retornado (existência do código, coerência do
  `display` com o conceito de origem).
- `k=1`, sem threshold de distância — não há como hoje distinguir "vizinho mais próximo, mas
  ainda assim distante" de um match realmente bom; `distance` é exposto no resultado pra permitir
  essa análise depois, mas nada no código atual age sobre esse valor ainda.

## Histórico

Este serviço já expôs um endpoint `POST /concepts` paralelo ao de `ai_extraction`, com um
dicionário de siglas menor e sem etapa de assertion. Foi removido para eliminar o risco de duas
implementações divergentes gravando o mesmo schema `ConceptCandidateSet` sob `run_id`s
diferentes. A extração de conceitos é responsabilidade exclusiva de `ai_extraction` (ver
[pipe/ai_extraction/README.md](../ai_extraction/README.md)).
