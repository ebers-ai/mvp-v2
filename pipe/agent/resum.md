# Resumo da Pipeline (LangGraph)

Baseado principalmente em `pipe/agent/graph.py` e `pipe/agent/workflow.py`.

## Ordem dos nodos no grafo

1. `pre_process`
2. `review_pre_process`
3. `ingest_and_segment`
4. `review_segment`
5. `annotate_and_normalize`
6. `review_normalization`
7. `concept_clinical`
8. `review_concept`
9. `snomed_processing`
10. `review_snomed`
11. `END`

## Resumo de cada nodo

### 1) `pre_process`
- Objetivo: obter texto clínico de entrada e anonimizar PHI.
- Lê: `clinical_text_raw` ou última mensagem humana (`messages`).
- Faz:
  - valida se existe texto clínico;
  - chama `anon_chat_phi` para anonimização;
  - salva preview em `messages`.
- Escreve:
  - `clinical_text_original` (texto original),
  - `clinical_text` (anonimizado),
  - `messages` (com feedback ao usuário).
- Persistência: `save_partial_state(..., "pre_process")`.

### 2) `review_pre_process`
- Objetivo: revisão humana (HITL) da anonimização.
- Lê: `clinical_text_original`, `clinical_text`.
- Faz:
  - configura `hitl_stage` e `hitl_ui_schema`;
  - interrompe fluxo com `wait_human(...)`;
  - permite aceitar/editar/ignorar/respoder.
- Escreve:
  - possível atualização de `clinical_text` (se editado),
  - evento em `hitl_history` via `append_hitl_event`.
- Limpeza: reseta `hitl_stage` e `hitl_ui_schema` ao final.
- Persistência: `save_partial_state(..., "review_pre_process")`.

### 3) `ingest_and_segment`
- Objetivo: segmentar texto clínico em chunks.
- Lê: `clinical_text` (preferencial), fallback em `clinical_text_raw` e `messages`.
- Faz:
  - chama `segment_text`;
  - cria lista de chunks com `id`, `raw`, `status="segmented"`;
  - se origem for anonimizada, inclui `anon` no chunk.
- Escreve: `chunks`.
- Persistência: `save_partial_state(..., "ingest_segment")`.

### 4) `review_segment`
- Objetivo: revisão HITL da segmentação (ajustar, reordenar, remover).
- Lê: `chunks`.
- Faz:
  - expõe schema de revisão por chunk;
  - aguarda ação humana;
  - aplica alterações de `chunks` quando enviadas.
- Escreve:
  - `chunks` atualizados,
  - evento HITL com contagem antes/depois.
- Limpeza: reseta `hitl_stage` e `hitl_ui_schema`.
- Persistência: `save_partial_state(..., "review_segment")`.

### 5) `annotate_and_normalize`
- Objetivo: normalizar linguagem clínica por chunk.
- Lê: `chunks` (`anon` ou `raw`).
- Faz:
  - chama LLM com prompt de normalização;
  - fallback para texto original em caso de erro.
- Escreve:
  - em cada chunk: `normalized`, `status="normalized"`, `error` (se houver),
  - `normalized_chunks` (lista rápida com textos normalizados),
  - `chunks` atualizados.
- Persistência: `save_partial_state(..., "normalize")`.

### 6) `review_normalization`
- Objetivo: revisão HITL da normalização.
- Lê: `chunks`.
- Faz:
  - coleta ajustes humanos no campo `normalized`;
  - aceita edição por chunk.
- Escreve:
  - `chunks` revisados,
  - evento HITL com `changed` e contagens.
- Limpeza: reseta `hitl_stage` e `hitl_ui_schema`.
- Persistência: `save_partial_state(..., "review_normalization")`.

### 7) `concept_clinical`
- Objetivo: extrair/expressar termos clínicos em estilo SNOMED (inglês).
- Lê: `normalized` (fallback `anon`/`raw`) de cada chunk.
- Faz:
  - chama `intl_clinical_terms` com `max_terms=8`.
- Escreve:
  - `concepts_text` (string) por chunk,
  - `status="concepts"`.
- Persistência: tentativa de `save_partial_state(..., "concept_clinical")`.

### 8) `review_concept`
- Objetivo: revisão HITL dos conceitos clínicos sugeridos.
- Lê: `chunks`.
- Faz:
  - habilita UI para editar/validar conceitos;
  - aguarda revisão humana e aplica mudanças.
- Escreve:
  - `chunks` revisados,
  - evento HITL com antes/depois e mudança.
- Limpeza: reseta `hitl_stage` e `hitl_ui_schema`.
- Persistência: tentativa de `save_partial_state(..., "review_concept")`.

### 9) `snomed_processing`
- Objetivo: converter `concepts_text` em expressão pós-coordenada simples SNOMED.
- Lê: `chunks[].concepts_text`.
- Faz:
  - para cada linha de conceito, busca candidatos com `search_snomed` (`k=8`, `distance_threshold=0.7`);
  - usa melhor match para montar `conceptId |term|`;
  - fallback para texto original da linha se não houver match.
- Escreve:
  - `postcoord` por chunk,
  - `status="postcoord"`,
  - `ran_pipeline=True`,
  - `chunks` atualizados.
- Persistência: `save_partial_state(..., "snomed_processing")`.

### 10) `review_snomed`
- Objetivo: revisão HITL final da expressão SNOMED.
- Lê: `chunks` (com `postcoord`).
- Faz:
  - permite aceitar/editar expressão e registrar feedback clínico.
- Escreve:
  - `chunks` revisados,
  - evento HITL com `accepted`, `feedback` e métricas.
- Limpeza: reseta `hitl_stage` e `hitl_ui_schema`.
- Persistência: `save_partial_state(..., "review_snomed")`.

## Observações rápidas

- O grafo é linear em `graph.py` (sem branches condicionais), encerrando em `END` após `review_snomed`.
- O `agent` exportado para a API é `agent = build_pipeline()`.
- Há `MemorySaver()` definido, mas o pipeline compilado atual está sem checkpointer explícito.
