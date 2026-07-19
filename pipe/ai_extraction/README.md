# ai_extraction

Categoriza cada chunk, expande siglas/normaliza o texto, extrai conceitos clínicos ancorados e
detecta negação/temporalidade/sujeito (ver [pipe/README.md](../README.md)).

## Endpoints

- `POST /categorize`
- `POST /concepts`
- `POST /assertions`

---

### `POST /categorize`

**Entrada:** `DocumentPreparationResult` → `chunks[].normalized` / `.anon`.

**Saída:** schema `CategorySet` → `category_set.v1.json`.
`categories[]` com `chunk_id`, `clinical_category` (`Clinical`/`Diagnostics`/`Medications`/
`Workflow`/`Non-Clinical`), `confidence` (por item — ver internals).

**Internals:** nó `categorize` → tool `infer_clinical_category` (LLM, prompt
`CATEGORIZE_PROMPT_TEMPLATE`; sem `OPENAI_API_KEY`, cai num classificador por palavra-chave).

---

### `POST /concepts`

**Entrada:** `DocumentPreparationResult` → `chunks`.

**Saída:** schema `ConceptCandidateSet` → `concept_candidate_set.v1.json`.
`concept_candidates[]` com `normalized_text`, `expanded_abbreviations`, `concepts_anchored`
(span com offsets no texto normalizado), `concepts_audit` (candidatos rejeitados + motivo:
`empty_concept`/`generic_fallback`/`missing_source_span`/`source_span_not_found`).

Este é o **único** produtor oficial de `ConceptCandidateSet` no pipeline — `terminology_mapper`
tinha um `/concepts` paralelo que foi removido para evitar duas implementações divergentes
gravando o mesmo schema (ver [pipe/terminology_mapper/README.md](../terminology_mapper/README.md#histórico)).

**Internals** — grafo de 2 nós (`pipe/ai_extraction/agent/graph.py`):

1. `normalize` (`normalize_segments`) — `expand_medical_terms` primeiro expande contra o
   dicionário fixo `MEDICAL_DICT` (regex por sigla); se houver `OPENAI_API_KEY`, o resultado é
   **sobrescrito** pela saída de `NORMALIZE_PROMPT`, um prompt genérico sem glossário, sem
   regra de negação/sujeito e sem schema de saída definido.
2. `concepts` — só processa chunks com `clinical_category` em `{Clinical, Diagnostics}`
   (`TARGET_CONCEPT_CATEGORIES`); `intl_clinical_terms` (LLM) extrai termos no formato
   `Conceito (tag) | source=trecho`; `anchor_concepts_to_text` só aceita um conceito se o
   `source` citado existir literalmente no texto (match exato, case-insensitive, ou sem
   acentos) — conceitos sem essa correspondência são rejeitados, não silenciosamente aceitos.

---

### `POST /assertions`

**Entrada:** `ConceptCandidateSet` → `concept_candidates` (só os que têm `concept` e
`source_span`).

**Saída:** schema `AssertionResultSet` → `assertion_result_set.v1.json`.
`assertions[]` com `assertion_status` (`present`/`absent`/`possible` — enum legado de 3 valores,
mantido pra compatibilidade com o frontend), `certainty` (`certain`/`probable`/`possible`/
`uncertain`/`unknown`), `temporality` (`current`/`historical`/`resolved`/`unknown`), `experiencer`
(`patient`/`mother`/`father`/`sibling`/`family_member` — detectado por regra do léxico quando o
padrão bate; ver `possible_unresolved_family_mention` abaixo pros casos que não batem), `cue_text`,
`assertion_scope` (trecho de texto que sustentou a decisão, quando alguma regra aplicou),
`context_confidence`, `requires_human_review`, `review_reason`, `fhir_mapping` (sempre
`disabled: true` nesta camada), mais `llm_result`/`reconciliation`/`processing_status`/
`clinical_validation_status` (ver "Arquitetura híbrida" abaixo).

**Internals:** cada conceito passa por dois mecanismos **independentes**, nunca um como fallback
do outro:

1. `assertion_for_concept` resolve a periferia via `pipe/ai_extraction/agent/context_lexicon.py`
   — léxico determinístico de 61 regras (cópia adaptada de `pipe/agent/clinical_context/`, ver
   seção abaixo), com fallback para a janela fixa de 48 caracteres
   (`_assertion_from_cue_window`) só se a resolução por léxico levantar exceção.
2. `assertion_periphery_llm` (`pipe/ai_extraction/agent/assertion_llm.py`) analisa o mesmo
   conceito numa chamada de LLM independente, em lote por chunk (não por conceito, pra preservar
   coordenação entre conceitos da mesma frase) — nunca recebe o resultado do léxico antes de
   decidir.

`assertion_reconciliation.reconcile_assertion` (função pura, sem I/O) compara os dois resultados
campo a campo e produz uma decisão final automática, sem humano no loop durante a execução —
`requires_human_review`/`review_reason` sinalizam divergência ou incerteza pra revisão médica
**posterior**; nada nesta etapa se declara `clinical_validation_status` diferente de
`"not_reviewed"`. Ver `docs/arquitetura_hibrida_deteccao_periferias.md` pro racional completo.

`requires_human_review` combina os `review_flags` estruturados do léxico (`missing_source_span`,
`possible_assertion`, `unresolved_abbreviation`, `heading_only_mention`,
`non_patient_experiencer`, `possible_unresolved_family_mention`) com o resultado da
reconciliação — não depende de um limiar de confiança isolado.

### Detecção de periferias (`context_lexicon.py`)

Motor baseado em léxico + escopo por token, adaptado de `pipe/agent/clinical_context/assertion.py`
(943 linhas) — os microsserviços não podem importar `pipe.agent` (ver
`tests/test_services_runner.py`), então esta é uma porta com escopo reduzido, não um import
direto:

- `pipe/ai_extraction/agent/lexicon/pt_br_context_lexicon.json` — cópia própria do léxico de 61
  regras (`pattern`, `category`, `assertion_status`, `direction`, `priority`,
  `max_scope_tokens`, `scope_boundaries`, `applies_to`, mais `examples_positive`/
  `examples_negative` embutidos por regra).
- `resolve_context(text, span_start, span_end, semantic_type)` — tokeniza o texto, encontra as
  cues do léxico presentes, calcula o escopo de cada uma respeitando fronteira de frase
  (`.`/`!`/`?`/`\n`), fronteira de seção (regex de cabeçalhos conhecidos) e limite de tokens por
  regra, e devolve a regra de maior prioridade cujo escopo cobre o span do conceito.
- `pipe/ai_extraction/agent/tools.py:_normalize_lexicon_match` traduz o `assertion_status` cru do
  léxico (que ainda mistura polaridade/certeza/temporalidade: `present`/`absent`/`possible`/
  `probable`/`historical`/`resolved`) pro contrato compartilhado com a LLM
  (`assertion_contracts.py`): `assertion` fica só `present`/`absent`, e `certainty`/`temporality`
  carregam o resto como dimensões próprias. Quando nenhuma regra se aplica, `certainty` fica
  `"unknown"` (não `"certain"`) — ausência de regra não é o mesmo que confiança máxima.
- Cobertura verificada (`tests/test_ai_extraction_context_lexicon.py`, usando os
  `examples_positive` já embutidos no léxico): 100% das categorias `negation`, `uncertainty` e
  `experiencer` — inclusive o caso `"Nega alergias."`/`"Nega comorbidades."` e a garantia de que
  uma negação não vaza para a frase seguinte.
- **Não portado ainda** (marcado como `expectedFailure` nos testes, não ignorado
  silenciosamente): negação lexicalizada (`"afebril"` implicando `Fever` ausente sem a palavra
  "febre" existir no texto — exige criar uma entidade implícita, mecanismo que esta versão não
  tem) e exceção de dupla negação (`"não nega"` deveria anular a negação, não aplicá-la).

### Arquitetura híbrida (léxico + LLM em paralelo)

Ver `docs/arquitetura_hibrida_deteccao_periferias.md` (exploração + proposta) pro racional
completo. Resumo da implementação:

- `pipe/ai_extraction/agent/assertion_contracts.py` — enums compartilhados (`assertion`,
  `certainty`, `temporality`, `experiencer`, `conditionality`) e `validate_llm_result`, que
  confere enum + evidência literal (`texto[start:end] == evidence.text`) antes de aceitar
  qualquer resultado da LLM.
- `pipe/ai_extraction/agent/assertion_llm.py` — tool `assertion_periphery_llm`, uma chamada de
  LLM por chunk cobrindo todos os conceitos daquele chunk de uma vez, análise independente (nunca
  vê o resultado do léxico antes de decidir).
- `pipe/ai_extraction/agent/assertion_reconciliation.py` — `reconcile_assertion`, função pura que
  classifica cada par (determinístico, LLM) em `agreement`/`partial_agreement`/
  `assertion_conflict`/`deterministic_only`/`llm_only`/`llm_abstained`/`invalid_evidence`/
  `schema_invalid`, com `assertion`/`experiencer` como campos de prioridade máxima (são os que,
  se errados, mudam o fato clínico em si, não só a confiança sobre ele). `conditionality` é
  ignorado na comparação por enquanto — o léxico ainda não tem regra real pra essa dimensão.
- Sem `OPENAI_API_KEY`, `assertion_periphery_llm` devolve lista vazia e todo conceito cai em
  `deterministic_only` — comportamento observável idêntico ao motor puramente determinístico de
  antes desta mudança.
- Fora de escopo nesta primeira versão: mudanças em `terminology_mapper`/
  `fhir_transaction_factory` (eles recebem os campos novos como metadado adicional, mas
  continuam usando só o que já usavam), cache de chamada de LLM, uma segunda chamada de LLM pra
  reconciliação (só entra depois de medir taxa de divergência real desta primeira versão).

## Variáveis de ambiente

| Var | Uso | Default |
|---|---|---|
| `OPENAI_API_KEY` | habilita categorização/normalização/extração/assertion por LLM | — |
| `ANON_MODEL` / `MODEL` | modelo usado nas chamadas de LLM deste serviço | `gpt-4o-mini` |

## Rodar localmente

```bash
uvicorn pipe.ai_extraction.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

- `NORMALIZE_PROMPT` é literalmente
  `"Normalize medical text: Expand abbreviations, correct spelling, standardize dates..."` —
  sem glossário aprovado, sem regra de sujeito/negação, sem schema. Em teste real já produziu
  siglas de cabeçalho/seção interpretadas como diagnóstico (ex.: uma sigla de "conduta" virando
  um diagnóstico cardiológico).
- A negação lexicalizada (`afebril`, `indolor`, `assintomático`...) e a exceção de dupla negação
  (`"não nega"`) ainda não foram portadas para `context_lexicon.py` — ver seção acima.
- `experiencer` é detectado por regra do léxico (`"mãe com diabetes"` → `"mother"`, etc.) e
  também de forma independente pela LLM, mas a cobertura de padrões reais de prontuário (ex.:
  abreviações como `"MÃE CA DE TIREÓIDE"`) ainda é parcial do lado do léxico — nesses casos o
  léxico sozinho continua classificando como `"patient"`, mas `possible_unresolved_family_mention`
  força revisão em vez de deixar passar calado, e a LLM roda em paralelo como segunda fonte
  independente pra esses casos (ver "Arquitetura híbrida" acima).
- `conditionality` ainda não tem nenhuma regra real no léxico — fica sempre `"unknown"` do lado
  determinístico; só a LLM pode preenchê-lo com um valor real quando houver evidência textual.
- Este mesmo prompt (`NORMALIZE_PROMPT`) está duplicado, idêntico, em
  `pipe/agent/prompts.py` e `pipe/document_preparation/agent/prompts.py`.
