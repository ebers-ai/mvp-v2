# Arquitetura híbrida para "Detecção de Periferias" — exploração e proposta

> Documento de exploração, não de implementação. Nenhum arquivo de código foi alterado para
> produzir este documento. Todo trecho de código citado foi lido diretamente do repositório
> nesta sessão; onde não há citação de arquivo:linha, o texto está marcado explicitamente como
> hipótese ou recomendação, nunca como fato.

---

## Sumário executivo

A etapa hoje chamada "Detecção de Periferias" (rótulo de UI; nome de estágio real
`ai_extraction_assertions`) é **100% determinística** — não há nenhuma chamada de LLM na
detecção de assertion/periferia hoje. O único ponto de entrada de LLM no serviço `ai_extraction`
é em `categorize`/`normalize`/`concepts` (etapas anteriores), não em `assertion_for_concept`.

O motor determinístico é um léxico de 60 regras (`pipe/ai_extraction/agent/context_lexicon.py`,
`pipe/ai_extraction/agent/lexicon/pt_br_context_lexicon.json`) — uma porta com escopo reduzido de
um motor mais completo e não conectado (`pipe/agent/clinical_context/assertion.py`, 943 linhas).
Existe, na base legada, um placeholder explícito para validação por LLM
(`pipe/agent/clinical_context/validator.py:AssertionLLMValidator`) — mas ele é um **stub sem
implementação**, documentado como "LLM valida só decisões ambíguas, regras continuam sendo a
fonte de verdade primária" — ou seja, mesmo esse placeholder não implementado já representa
exatamente o modelo "LLM como fallback" que você pediu para NÃO seguir.

Não existe hoje nenhum mecanismo de reconciliação entre dois resultados independentes, porque só
existe um resultado (o determinístico). A arquitetura híbrida proposta neste documento parte
desse ponto zero.

---

## 1. Mapa completo do fluxo atual

Confirmado via `backend/workflow/runner.py:63-74` (`PIPELINE_STAGES`) e `pipe/README.md`:

```text
ingestion_api (/documents)
  -> document_preparation (/prepare)
    -> ai_extraction (/categorize)
      -> ai_extraction (/concepts)
        -> ai_extraction (/assertions)          <- "Detecção de Periferias"
          -> terminology_mapper (/snomed)
            -> fhir_transaction_factory (/transactions)
              -> entity_reconciliation (/reconcile)
              -> grounding_validator (/validate)
                -> ig_profile_validator (/validate)
                  -> fhir_upsert_service (/upsert)
```

### Tabela por etapa (arquivo / símbolo / responsabilidade / entrada / saída / dependências)

| # | Etapa | Arquivo | Símbolo | Responsabilidade | Entrada | Saída | Dependências |
|---|---|---|---|---|---|---|---|
| 1 | Recebimento | `pipe/ingestion_api/service.py` | `ingest_document` | Recebe texto bruto, gera hash, monta `IngestionResult` | `{text, run_id?, document_id?, source?}` | schema `IngestionResult` (`raw_document.text`, `raw_document.text_sha256`) | nenhuma (sem LLM) |
| 2 | Preparação | `pipe/document_preparation/agent/graph.py` | `preprocess`, `anonymize`, `segment` | Segmenta em blocos, redige PHI, agrupa em entradas atômicas e fatia em chunks | `IngestionResult` | schema `DocumentPreparationResult` (`chunks[]`) | LLM opcional (`segmentar_em_blocos_ia`, `anon_chat_phi`); `RecursiveCharacterTextSplitter`/`SemanticChunker` (langchain) |
| 3 | Categorização | `pipe/ai_extraction/agent/graph.py` | `categorize` | Classifica cada chunk (Clinical/Diagnostics/Medications/Workflow/Non-Clinical) | `DocumentPreparationResult.chunks` | schema `CategorySet` | LLM opcional (`infer_clinical_category`) |
| 4 | Normalização + conceitos | `pipe/ai_extraction/agent/graph.py` | `normalize_segments`, `concepts` | Expande siglas, extrai conceitos ancorados literalmente no texto | `DocumentPreparationResult.chunks` | schema `ConceptCandidateSet` | LLM opcional (`expand_medical_terms`, `intl_clinical_terms`) |
| 5 | **Detecção de periferias** | `pipe/ai_extraction/agent/graph.py` | `assertion_detection` → `pipe/ai_extraction/agent/tools.py:assertion_for_concept` | Resolve assertion/certainty/temporality/experiencer por conceito | `ConceptCandidateSet.concept_candidates` (só os com `concept` e `source_span`, `graph.py:181`) | schema `AssertionResultSet` | **Só determinístico** — `pipe/ai_extraction/agent/context_lexicon.py` |
| 6 | Terminologia | `pipe/terminology_mapper/agent/graph.py` | `snomed` | Busca candidato SNOMED por entidade | `AssertionResultSet.assertions` | schema `TerminologyMappingResult` | `sentence-transformers` + pgvector, se `SNOMED_VECTOR_DB=true` |
| 7 | Construção FHIR | `pipe/fhir_transaction_factory/service.py` | `build_transaction_candidate` | Monta `Bundle` candidato (só `Observation`) | `TerminologyMappingResult.terminology_mappings` | schema `FhirTransactionCandidate` | nenhuma |
| 8 | Reconciliação | `pipe/entity_reconciliation/service.py` | `reconcile` | Decide criar/atualizar/revisão por entrada duplicada | `FhirTransactionCandidate.bundle_candidate` | schema `ReconciliationResult` | nenhuma |
| 9 | Validação de evidência | `pipe/grounding_validator/service.py` | `validate_grounding` | Confirma span existe no texto pré-normalização | `FhirTransactionCandidate` + `DocumentPreparationResult` | schema `GroundingValidationResult` | nenhuma |
| 10 | Validação de perfil | `pipe/ig_profile_validator/service.py` | `validate_fhir` | Checa estrutura do Bundle + decisões pendentes (**não** valida contra um IG FHIR real — ver seção 5) | `FhirTransactionCandidate` + `ReconciliationResult` + `GroundingValidationResult` | schema `FhirValidationResult` | nenhuma |
| 11 | Publicação | `pipe/fhir_upsert_service/service.py` | `publish` | Publica Bundle validado no `FHIR_STORE_URL` | `FhirValidationResult` + `FhirTransactionCandidate` | schema `FhirPublicationReceipt` | `httpx` |

**Fato confirmado:** o rótulo de UI vem de `next-frontend/lib/workflow.ts:38`
(`ai_extraction_assertions: "Detecção de Periferias"`) e `:24` (`AssertionResultSet:
"Periferias"`) — mapeamentos estáticos de string, não derivados de nenhum estado real da
pipeline.

---

## 2. Modelo atual de assertions e atributos contextuais — confirmado campo a campo

Fonte: `pipe/ai_extraction/agent/tools.py:492-514` (retorno de `assertion_for_concept`).

| Campo pedido na exploração | Existe hoje? | Onde | Valores possíveis confirmados |
|---|---|---|---|
| presença/ausência | **Sim** | `assertion_status` | `"present"`, `"absent"`, `"possible"` (só estes três — `resolve_context` também pode devolver `"probable"`, `"historical"`, `"resolved"` vindos do léxico, mas **não há mapeamento de certainty pra esses no código**, ver Limitação 1) |
| negação | Sim | mesma `assertion_status="absent"` | — |
| incerteza | Sim | `certainty` | `"certain"`, `"possible"`, `"uncertain"` |
| probabilidade | **Parcial** | o léxico tem `assertion_status: "probable"` (`uncertainty_provavel`/`uncertainty_provável`, `pt_br_context_lexicon.json`), mas `_assertion_from_lexicon` (`tools.py:398`) só trata `"possible"` explicitamente — `"probable"` passa como `status`, mas `certainty` fica `"certain"` (bug potencial, ver Limitação 1) |
| temporalidade | Sim | `temporality` | `"current"`, `"historical"` confirmados em uso; léxico também define `"past"`/`"resolved"` que não são normalizados pro mesmo vocabulário (ver Limitação 1) |
| experiencer | Sim (corrigido nesta sessão) | `experiencer` | `"patient"` ou o que `resolve_context` resolver (`"mother"`, `"father"`, `"sibling"`, `"family_member"`) |
| histórico familiar | Parcial | mesmo campo `experiencer`, só 4 valores familiares cobertos pelo léxico, com rede de segurança (`possible_unresolved_family_mention`) para o resto | — |
| resolução (`resolved`) | **Não usado hoje** | o léxico tem `temporality: "resolved"` mas `assertion_for_concept` não expõe esse estado separadamente | — |
| condicionalidade | **Não existe** | nenhum campo `conditionality`/`conditional` em nenhum lugar do código de `ai_extraction` nem do léxico | — |
| evidência textual | Sim | `source_span` (`{text, start, end}`), herdado do `candidate` | — |
| escopo contextual | Sim, mas não exposto no resultado final | `resolve_context` calcula `scope_start`/`scope_end` (`context_lexicon.py:300-301`) mas `_assertion_from_lexicon` **descarta** esses dois campos antes de devolver (`tools.py:404-410`) |
| outros atributos | `cue_text`, `context_confidence`, `requires_human_review`, `review_flags`, `review_reason`, `fhir_mapping` (sempre `disabled: true`) | `tools.py:492-514` | — |

**Fato confirmado, achado nesta exploração:** `conditionality` não existe em nenhum lugar do
código (`grep -ri "condition" pipe/ai_extraction` só retorna `Conditions`/`conditional` em
comentários de terceiros, nenhum campo de domínio). Se a arquitetura híbrida for exigir esse
campo, ele precisa ser criado do zero, tanto no léxico quanto no contrato da LLM.

---

## 3. Funcionamento atual do mecanismo determinístico

Fonte: `pipe/ai_extraction/agent/context_lexicon.py` (leitura completa) + léxico de 60 regras.

### O que ele consegue fazer (confirmado)

- **Tipos de assertion**: `negation` (13 regras), `uncertainty` (10), `temporality` (11),
  `lexicalized_negation` (8), `experiencer` (7), mais `pseudo_cue` (5), `terminator` (4),
  `exception` (1), `section_boundary` (1) — contagem exata obtida via
  `Counter(e["category"] for e in entries)` sobre o JSON nesta sessão.
- **Escopo por frase**: `_scope_for_cue` (`context_lexicon.py:210-240`) usa `.`, `!`, `?`, `\n`
  como fronteira de frase — testado nesta sessão: negação não vaza para a frase seguinte
  (`tests/test_ai_extraction_context_lexicon.py:test_negation_does_not_leak_into_next_sentence`).
- **Escopo por seção**: `_SECTION_BOUNDARY_RE` (`context_lexicon.py:41-44`) reconhece cabeçalhos
  conhecidos (HDA, antecedentes, exame físico, conduta, alergias, aparelho cardiovascular/
  pulmonar, abdômen, extremidades) como fronteira adicional que a regra não atravessa.
- **Escopo por token**: `max_scope_tokens` por regra, resolvido em `_forward_token_limit`/
  `_backward_token_limit` — testado com alvo a 92 caracteres de distância na mesma frase
  (`test_negation_reaches_distant_target_in_same_sentence`), continua funcionando.
- **Prioridade entre regras concorrentes**: `_find_context_cues` ordena candidatos por
  `(priority, comprimento do match)` decrescente e descarta sobreposições de prioridade menor
  (`context_lexicon.py:167-173`); `resolve_context` faz o mesmo na escolha final
  (`:290`).
- **Acento/caixa**: `_fold` (`_strip_accents` + `casefold`) normaliza antes de casar padrão —
  `"não"` e `"nao"` casam a mesma regra quando o léxico tem as duas variantes cadastradas
  (confirmei: `neg_direct_nao` e `neg_direct_não` são regras **separadas** no JSON, não uma
  normalização automática — isso significa que qualquer variante de acentuação não prevista
  explicitamente como regra própria não é coberta, ver Limitação 4).

### O que ele NÃO consegue fazer hoje (confirmado por teste, não hipótese)

Testado nesta sessão em `tests/test_ai_extraction_context_lexicon.py`, classe
`KnownGapRegressionTests`, todas marcadas `@unittest.expectedFailure` (ou seja, falham hoje, de
propósito, documentado):

1. **Negação lexicalizada não cria entidade implícita.** `"Paciente afebril."` deveria implicar
   `Fever=absent` mesmo sem a palavra "febre" existir no texto — o motor original
   (`pipe/agent/clinical_context/assertion.py:745-794`,
   `_implicit_entities_from_lexicalized_cues`) cria uma entidade nova a partir da cue; a versão
   em `ai_extraction` só resolve contexto pra spans que **já existem** como conceito extraído —
   não inventa conceito novo. Impacto: qualquer achado só mencionado por termo lexicalizado
   (afebril, indolor, assintomático, anictérico, acianótico — 8 regras da categoria
   `lexicalized_negation`) nunca vira uma entidade de assertion, porque nunca virou um conceito
   em primeiro lugar (a extração de conceitos em `intl_clinical_terms` também não sabe fazer
   isso).
2. **Dupla negação não é tratada.** `"Paciente não nega febre."` deveria anular a negação
   (`expected_status: "unknown"` no exemplo do próprio léxico, entrada `pseudo_nao_nega`); hoje
   o padrão simples `"nega"` casa igual e marca `absent`, incorreto.
3. **Cobertura de padrão de menção familiar é estreita.** Confirmado com frase real do
   repositório (`data/Ex 2.txt`): `"MÃE CA DE TIREÓIDE"` não bate no padrão `"mãe com X"` do
   léxico. Mitigado nesta sessão com uma rede de segurança heurística
   (`_has_nearby_family_mention`, `tools.py:455-457`) que força revisão em vez de assumir
   paciente — mas não resolve o `experiencer` corretamente, só sinaliza.

### Comportamento quando nenhuma regra se aplica

Confirmado: `resolve_context` devolve `None` (`context_lexicon.py:287-288`); `_assertion_from_lexicon`
trata isso como `status="present", certainty="certain", temporality="current",
experiencer="patient"` (`tools.py:396-397`) — ou seja, **ausência de regra equivale a "presente,
certo, atual, do paciente"**. Este é o valor padrão mais otimista possível — não há um estado
`"unknown"` real no sistema hoje.

### Auditoria/evidência preservada

`review_flags` (`tools.py:482-489`) é a única estrutura de auditoria: um dicionário booleano por
motivo (`missing_source_span`, `possible_assertion`, `unresolved_abbreviation`,
`heading_only_mention`, `non_patient_experiencer`, `possible_unresolved_family_mention`). Não há
registro de **quais regras foram avaliadas e descartadas** nem de **qual cue concorrente perdeu**
— só a regra vencedora (`cue_text`) fica visível. O motor legado (`assertion.py:872-890`,
`debug_decisions`) guarda mais informação de auditoria do que a versão portada — isso é uma
lacuna real se o objetivo é comparar decisões da LLM com "todas as regras que quase bateram", não
só a vencedora.

---

## 4. Ancoragem e offsets

Fonte: `pipe/ai_extraction/agent/tools.py:144-166` (`_find_span_offsets`),
`pipe/ai_extraction/agent/graph.py:102-166` (`concepts`).

### Como o span é escolhido hoje

1. O prompt `INTL_CLINICAL_TERMS_PROMPT_TEMPLATE` (`pipe/ai_extraction/agent/prompts.py`) pede à
   LLM `source=<exact contiguous Portuguese span copied from the input>` — **o span vem da
   própria LLM copiando texto**, não de um algoritmo de extração determinístico.
2. `_find_span_offsets` tenta achar esse span literal no texto normalizado, em três passadas:
   exato → minúsculo → sem acento (`tools.py:147-160`).
3. **Correção adicionada nesta sessão**: se o `start` cair no meio de uma palavra (span "roubou"
   a última letra da palavra anterior), `_snap_span_start` avança pro início da palavra seguinte
   (`tools.py:127-141`) — corrige o bug relatado e reproduzido nesta sessão (`"Allergy
   (finding)"` ancorado como `"a alergias"` em vez de `"alergias"`).
4. Se nenhuma das três buscas encontra o span, o conceito é **rejeitado** (`reason:
   "source_span_not_found"`, `tools.py:334-338`) — não aparece nem em `concepts_anchored`.

### Texto original vs. normalizado — confirmado

Os offsets são **sempre relativos ao texto do chunk no momento em que `intl_clinical_terms` foi
chamado** (`normalized_text`, que já passou por `normalize_segments`) — **não** ao texto bruto
original. Desde a correção de segmentação por entrada feita nesta sessão
(`pipe/document_preparation/agent/graph.py:288-366`), cada chunk corresponde a **uma entrada
atômica** (um `#` ou um rótulo de campo como `AR:`, mais suas linhas de continuação), então o
"texto normalizado" de um chunk é geralmente curto e próximo do texto original daquela entrada —
mas ainda assim é o texto **pós-`expand_medical_terms`**, que pode ter sido reescrito livremente
pela LLM (ver `pipe/ai_extraction/README.md`, seção "Limitações conhecidas", sobre
`NORMALIZE_PROMPT`). Cada chunk também carrega `source_text`/`raw` com o texto **anterior à
normalização** (mas posterior à anonimização — ver limitação já documentada em
`pipe/document_preparation/README.md`), preservado desde `document_preparation`, mas
`assertion_for_concept` não usa esse campo — só `normalized_text`/`anon`
(`tools.py:465`).

### Garantias que faltam hoje (confirmado, não hipótese)

- **Nenhuma validação de fronteira de palavra antes desta sessão** — corrigido agora, mas só
  para o caso "span começa no meio da palavra anterior". O caso simétrico (span termina no meio
  da palavra seguinte) **não foi verificado nem corrigido** — não há evidência de que aconteça,
  mas também não há teste que prove que não acontece.
- **Nenhuma validação de que o span pertence à sentença/seção esperada** — `assertion_for_concept`
  confia cegamente no offset que veio de `concepts`, sem revalidar contra o texto no momento da
  detecção de periferia.
- **Nenhuma deduplicação de ocorrências múltiplas do mesmo termo.** `_find_span_offsets` usa
  `text.find()`, que sempre acha a **primeira** ocorrência — se o mesmo termo aparecer duas vezes
  no chunk (raro dado que chunks agora são entradas atômicas curtas, mas possível), a segunda
  ocorrência do termo nunca seria ancorada corretamente por um span que aponta pra ela.

**Recomendação para a etapa de validação de âncoras (só depois de entender o código — não é
formato definitivo, é ponto de partida):** antes de qualquer conceito ser avaliado por regra ou
por LLM, validar que (a) o span existe literalmente no texto usado, (b) o span respeita fronteira
de palavra nos dois lados, (c) o span está contido numa única sentença (não atravessa `.`/`\n`
sem motivo). Isso poderia virar um `anchor_status: "valid" | "snapped" | "rejected"` explícito no
contrato do detector determinístico (seção 9).

---

## 5. Limitações encontradas — formato completo

### Limitação 1 — `certainty`/`temporality` não cobrem todos os valores que o léxico pode produzir

**Evidência observada:** o léxico tem regras com `assertion_status: "probable"`
(`uncertainty_provavel`) e `temporality: "resolved"` (`temporality_resolvido`,
`temporality_melhorado`), mas `_assertion_from_lexicon` (`tools.py:388-410`) só trata
explicitamente `status == "possible"` pra ajustar `certainty`, e só copia `match.get("temporality")`
sem normalizar contra um enum fechado.
**Local no código:** `pipe/ai_extraction/agent/tools.py:398-402`.
**Como reproduzir:** chamar `resolve_context("Provável pneumonia.", ...)` — devolve
`assertion_status: "probable"`; passar isso por `_assertion_from_lexicon` — `certainty` fica
`"certain"` (deveria refletir incerteza, já que "provável" não é uma afirmação certa).
**Impacto:** um achado "provável" pode ser tratado, rio abaixo, como equivalente a um achado
certo, se algum consumidor olhar só `certainty`.
**Causa provável:** a função foi escrita pensando só em `absent`/`present`/`possible`; as regras
`probable`/`resolved` foram adicionadas ao léxico (ou herdadas do léxico legado) sem atualizar o
código que consome.
**Alternativas de solução:** (a) mapear todos os `assertion_status` do léxico para um enum fechado
único, documentado, com `certainty` derivado por tabela, não por `if`; (b) adicionar
`resolved`/`probable` como primeira classe no schema de saída.
**Solução recomendada:** (a), como parte da definição do contrato estruturado (seção 9) — é o
momento natural de fechar esse enum de qualquer forma.
**Testes necessários:** caso `"Provável pneumonia."` → `certainty` correto; caso `"Dor
resolvida."` → status `resolved` visível no resultado final, não descartado.

### Limitação 2 — escopo (`scope_start`/`scope_end`) é calculado mas descartado

**Evidência observada:** `resolve_context` devolve `scope_start`/`scope_end`
(`context_lexicon.py:300-301`), mas `_assertion_from_lexicon` não lê esses campos do `match`
(`tools.py:398-410`) — eles morrem ali.
**Local no código:** `pipe/ai_extraction/agent/tools.py:390-410`.
**Como reproduzir:** chamar `resolve_context` diretamente e comparar com o retorno de
`_assertion_from_lexicon`/`assertion_for_concept` para o mesmo caso — o segundo nunca tem
`scope_start`/`scope_end`.
**Impacto:** não dá para auditar, a partir do `AssertionResultSet` final, **qual trecho de texto**
sustentou a decisão de negação/incerteza/temporalidade — só o `cue_text` (a palavra-gatilho), não
o escopo inteiro que ela cobriu. Isso é relevante diretamente para a arquitetura híbrida: o
reconciliador (seção 11) via precisar desse escopo para comparar "a LLM concorda com a regra
olhando pro mesmo trecho de evidência".
**Causa provável:** oversight ao portar o motor — o motor original também expõe
`assertion_scope` no resultado (`assertion.py:718-722`).
**Alternativas de solução:** adicionar `scope_start`/`scope_end` (ou um objeto `assertion_scope`)
ao retorno de `_assertion_from_lexicon` e ao contrato final.
**Solução recomendada:** incluir no contrato do detector determinístico (seção 9) desde o início
— é exatamente a peça que falta pra alimentar o reconciliador com evidência comparável.
**Testes necessários:** para cada categoria coberta, verificar que `assertion_scope.text` contém
literalmente o `cue_text` e o texto entre ele e o conceito.

### Limitação 3 — sem estado "desconhecido"/abstention no motor determinístico

**Evidência observada:** ausência de regra aplicável sempre vira `"present"` (ver seção 3, "O que
ele NÃO consegue fazer"). Não existe, em nenhum lugar do código de `ai_extraction`, um valor
`"unknown"` sendo produzido pelo motor determinístico (só aparece como `expected_status` dentro
dos exemplos do léxico, nunca como saída real do código).
**Local no código:** `pipe/ai_extraction/agent/tools.py:396-397` (o `return` de fallback).
**Como reproduzir:** qualquer conceito sem nenhuma cue de periferia por perto — status sai
`"present"` com `certainty: "certain"`, o par de valores **mais confiante possível**, quando na
verdade é justamente o caso de menos informação (nenhuma regra decidiu nada).
**Impacto:** é o inverso do que a arquitetura híbrida pede (nunca assumir presença por falta de
evidência) — hoje o sistema já faz exatamente isso.
**Causa provável:** decisão original de design — "se não há negação/incerteza, é presente" é uma
heurística clínica razoável em ConText-like systems, mas conflita com "abstention" como estado de
primeira classe.
**Alternativas de solução:** (a) manter `"present"` como default, mas separar `certainty` em um
valor tipo `"assumed"` diferente de `"certain"` quando nenhuma regra decidiu; (b) introduzir
`"unknown"` como status real quando não há regra e o mecanismo de fato não sabe.
**Solução recomendada:** (a) — clinicamente, "não há negação" é uma evidência real de presença na
maioria das notas SOAP; o problema não é o valor de `assertion_status`, é `certainty` mentir que é
`"certain"` quando na verdade é "nenhuma regra avaliou isso". É exatamente o tipo de caso que a
LLM paralela (seção 6) deveria conseguir contestar.
**Testes necessários:** conceito sem cue nenhuma por perto → `certainty` diferente de `"certain"`
no novo contrato.

### Limitação 4 — cobertura de acento/variante é por regra explícita, não normalização automática

**Evidência observada:** `neg_direct_nao` (padrão `"nao"`) e `neg_direct_não` (padrão `"não"`) são
duas entradas **separadas** no léxico (confirmado por contagem de `id`s únicos), não uma
normalização automática de acento aplicada a uma regra só.
**Local no código:** `pipe/ai_extraction/agent/lexicon/pt_br_context_lexicon.json`.
**Como reproduzir:** qualquer variante de escrita não antecipada como regra própria (ex.: erro de
digitação, abreviação regional) não casa com nada, mesmo que `_fold` normalize maiúscula/acento —
a normalização só ajuda regras que já existem nas duas formas.
**Impacto:** baixo pra alto conforme a variedade real dos documentos — cada nova forma de escrever
uma cue clínica exige uma nova entrada no léxico, manualmente.
**Causa provável:** design deliberado (regras explícitas são auditáveis; normalização automática
de morfologia teria falsos positivos).
**Alternativas de solução:** manter como está (é defensável) ou adicionar uma camada de
normalização morfológica leve (stemming) só para as poucas cues mais frequentes.
**Solução recomendada:** manter como está por enquanto — é exatamente o tipo de gap que a LLM
paralela cobre naturalmente (ela não depende de lista fechada de padrões), então a arquitetura
híbrida já mitiga isso sem precisar mexer no léxico.
**Testes necessários:** nenhum adicional — já coberto pela decisão de manter.

### Limitação 5 — `AssertionLLMValidator` existe como conceito, mas é um stub não-funcional com filosofia oposta ao pedido

**Evidência observada:** classe completa, com docstring explícita ("regras continuam sendo a
fonte de verdade primária"), método `should_validate()` que só retorna `True` para casos já
marcados como ambíguos (`requires_human_review`, `pseudo_cue`, `low_context_confidence`,
`assertion_conflict`), e `validate_assertion_with_llm()` que devolve um dicionário fixo com
`"reason": "llm_validator_disabled_or_not_implemented"` — nunca chama LLM nenhuma.
**Local no código:** `pipe/agent/clinical_context/validator.py:1-42` (pipeline legado, não
`ai_extraction`).
**Como reproduzir:** ler o arquivo — não há chamada de rede, não há prompt, não há parsing de
resposta.
**Impacto:** não há impacto funcional (não é usado por `ai_extraction`), mas é um precedente de
design importante: **a única tentativa de "LLM + regras" que já existiu no repositório segue
exatamente o modelo "LLM só valida caso ambíguo"** — o oposto do que você pediu (LLM roda pra
todos os conceitos, análise independente, não fallback). Qualquer arquitetura nova precisa se
posicionar explicitamente contra esse precedente, não construir em cima dele.
**Causa provável:** decisão de design de uma fase anterior do projeto, coerente com o resto da
filosofia "human-in-the-loop restrito"/"LLM como assistente de baixa confiança" documentada em
`docs/` para a pipeline legada.
**Alternativas de solução:** (a) ignorar esse código, construir do zero em `ai_extraction`; (b)
reaproveitar a interface (`should_validate`/`validate_assertion_with_llm`) mas invertendo a
condição (chamar sempre, não só quando ambíguo).
**Solução recomendada:** (a). O nome e a filosofia da classe (`should_validate` como um gate) não
combinam com "executar sempre" — tentar adaptar geraria confusão de nomenclatura. Construir a
peça nova em `pipe/ai_extraction/agent/`, sem depender de `pipe.agent` (mesma restrição
arquitetural já confirmada em `tests/test_services_runner.py`).
**Testes necessários:** nenhum sobre este arquivo — é só um achado de precedente, registrado para
não ser reinventado por engano.

### Limitação 6 — schemas de contrato não fixam o formato de assertion

**Evidência observada:** `pipe/contracts/assertion_result_set.v1.schema.json` define
`"assertions": {"type": "array", "items": {"type": "object"}}` — **sem nenhum campo obrigatório
dentro de cada assertion**. O mesmo vale para `concept_candidate_set` e
`terminology_mapping_result`.
**Local no código:** os três arquivos `.schema.json` citados, lidos integralmente nesta sessão.
**Como reproduzir:** ler os schemas — `additionalProperties: false` só se aplica ao objeto de
nível superior (`run_id`, `status`, etc.), nunca aos itens de `assertions[]`.
**Impacto:** o contrato real de cada assertion existe **só implicitamente**, no código Python que
escreve (`assertion_for_concept`) e no código que lê (frontend, `terminology_mapper`). Qualquer
mudança de campo não quebra validação de schema — só quebra em runtime, silenciosamente, se algum
consumidor esperar um campo que sumiu.
**Causa provável:** decisão de manter os contratos "abertos" na primeira fase do projeto,
provavelmente para não travar iteração rápida.
**Alternativas de solução:** (a) manter aberto, aceitar o risco; (b) apertar o schema JSON com os
campos mínimos hoje confirmados; (c) usar um modelo Pydantic como fonte de verdade e gerar o JSON
Schema a partir dele.
**Solução recomendada:** (c), no momento de introduzir o contrato estruturado da LLM e do
detector determinístico (seções 9-10) — é a oportunidade natural de fechar isso, porque os dois
contratos novos precisam de validação forte para o reconciliador funcionar (comparar campo a
campo só é seguro se o formato for garantido).
**Testes necessários:** validação de schema rejeitando um payload com campo faltando ou tipo
errado, para os dois contratos novos.

---

## 6. Arquitetura híbrida proposta

### Alternativas de "quando a LLM vê o resultado determinístico" — comparadas

| | **A — independente** | **B — informada** | **C — duas etapas** |
|---|---|---|---|
| Viés de confirmação | Nenhum — a LLM nunca vê a regra antes de decidir | Alto — mostrar o resultado da regra antes de pedir a opinião da LLM tende a ancorar a resposta nele, especialmente em modelos como `gpt-4o-mini` com temperatura 0 (já em uso, `tools.py:90`) | Nenhum na primeira chamada; a segunda chamada é uma reconciliação deliberada, não uma "segunda opinião disfarçada" |
| Independência estatística das duas fontes | Alta — é o requisito 3 do seu pedido ("não usar só como confirmação") | Baixa | Alta na 1ª chamada, propositalmente correlacionada na 2ª (é o reconciliador) |
| Custo | 1 chamada de LLM por conceito | 1 chamada de LLM por conceito (mesmo custo, mais tokens de contexto) | 1 chamada de LLM por conceito + 1 chamada de reconciliação só quando há divergência |
| Latência | Baixa/média | Baixa/média (levemente maior por causa do contexto extra) | Média — a 2ª chamada só roda condicionalmente, mas quando roda soma latência |
| Auditabilidade | Alta — dá pra provar que a LLM nunca "copiou" a regra | Média — sempre existe a dúvida "a LLM só concordou porque viu a resposta" | Alta — a divergência real fica registrada antes de qualquer reconciliação |
| Risco de propagar erro do léxico | Baixo (a LLM não herda erro do léxico, porque não o vê) | Alto (se o léxico errar, a LLM tende a confirmar o erro) | Baixo na 1ª chamada; controlado na 2ª (a reconciliação é onde o erro pode ser detectado, não onde ele se propaga) |

**Recomendação, com justificativa:** **Alternativa A para a chamada principal**, com a
reconciliação (seção 11) funcionando como uma etapa de **código determinístico**, não uma
terceira chamada de LLM — pelo menos nesta primeira fase. Isso atende diretamente ao requisito
explícito "a LLM não seja usada só como fallback" e evita o viés de confirmação que a Alternativa
B introduz por construção. A Alternativa C fica como evolução natural se, depois de medir a taxa
de divergência real (seção 18), fizer sentido ter uma "segunda opinião" só para os casos de
conflito genuíno — mas começar por aí seria otimização prematura sem dado de divergência real
ainda coletado.

---

## 7. Local recomendado para a execução da LLM

**Fato confirmado:** hoje, toda chamada de LLM do serviço `ai_extraction` passa por `_llm()`
(`tools.py:84-90`), que lê `OPENAI_API_KEY`/`ANON_MODEL`/`MODEL` do ambiente e devolve um
`ChatOpenAI` com `temperature=0.0`. Esse padrão já existe e é reaproveitável.

**Recomendação:** a chamada de LLM para periferia deve viver **dentro do mesmo serviço
`ai_extraction`**, como uma nova tool (`assertion_for_concept_llm` ou nome equivalente,
seção 24), executada no mesmo nó `assertion_detection` do grafo
(`pipe/ai_extraction/agent/graph.py:178-186`), não como um serviço novo. Justificativa: (a) o
conceito, o texto do chunk e o resultado determinístico já estão todos disponíveis nesse ponto,
sem precisar serializar/desserializar entre serviços; (b) criar um microsserviço novo só para
isso adicionaria uma chamada de rede por conceito, multiplicando a latência sem benefício
arquitetural claro (não há razão de escala diferente entre o determinístico e o LLM aqui); (c)
mantém a mesma fronteira "não importar `pipe.agent`" que já existe.

---

## 8. Granularidade das chamadas da LLM

**Fato de contexto confirmado:** hoje `intl_clinical_terms` já roda **uma chamada por chunk**
(não por conceito) e devolve todos os conceitos daquele chunk numa resposta só
(`tools.py:256-289`); já `assertion_for_concept` roda **uma vez por conceito**
(`graph.py:178-186`, um loop chamando a tool por candidato). Ou seja, o padrão de "1 conceito por
chamada" já existe hoje para assertion — só que é uma chamada de função Python determinística,
não de LLM.

| | Por conceito | Por sentença | Por segmento (chunk) | Lote com validação individual |
|---|---|---|---|---|
| Isolamento | Total | Conceitos da mesma sentença competem pela mesma resposta | Idem, pior (chunk pode ter mais de uma sentença) | Total, mesmo em lote |
| Repetição de contexto | Alta — se 3 conceitos estão na mesma frase, o texto da frase é enviado 3x | Baixa | Baixa | Baixa (contexto comum enviado 1x) |
| Custo por documento | Alto (mais chamadas, mais overhead de prompt fixo repetido) | Médio | Baixo | Médio-baixo |
| Retry granular | Trivial — refaz 1 conceito | Precisa refazer a sentença inteira, reprocessando conceitos que já responderam certo | Pior ainda | Possível por item, mas exige reenviar o lote |
| Risco de omissão (LLM esquece 1 conceito) | Nenhum — cada chamada só tem 1 pra responder | Real — LLM pode responder 2 de 3 conceitos pedidos | Real, maior | Real, mitigável exigindo resposta obrigatória por `concept_id` |
| Associação resposta↔conceito | Trivial (1:1) | Precisa de `concept_id` no schema de saída pra não misturar | Idem, pior | Precisa de `concept_id`, mas é o desenho natural do formato |
| Coordenação entre conceitos da mesma frase (ex.: "nega febre e dor" — dois conceitos, uma negação) | **Pior caso** — a LLM não vê o conceito irmão, perde a chance de raciocinar sobre a coordenação | Melhor — os dois conceitos aparecem juntos | Melhor ainda | Depende de como o lote é agrupado |
| Complexidade de schema | Mínima | Precisa de lista com id | Precisa de lista com id | Precisa de lista com id + garantia de cobertura total |

**Trade-off central:** granularidade fina (por conceito) maximiza isolamento e facilidade de
retry, mas perde justamente o tipo de coordenação linguística que a exploração pediu pra avaliar
(múltiplos conceitos na mesma sentença, coordenação, contraste). Granularidade grossa (por
segmento) resolve a coordenação mas herda o risco de omissão e overhead se o schema não obrigar
resposta por item.

**Recomendação principal:** **lote por chunk, com resposta obrigatória por `concept_id` e
validação individual** — ou seja, uma chamada de LLM por chunk (não por conceito, não por
documento inteiro), pedindo uma lista de resultados, um por conceito daquele chunk, com
`concept_id` correspondendo 1:1 ao `entity_id`/índice que `concepts` já gera. Isso:
- preserva a coordenação entre conceitos da mesma sentença (motivo explícito de ter descartado
  "por conceito" como principal);
- mantém o custo comparável ao que `intl_clinical_terms` já paga hoje por chunk (mesmo padrão de
  1 chamada por chunk já em produção);
- permite validação/retry individual por `concept_id` sem re-chamar a LLM pro chunk inteiro,
  desde que a resposta inválida seja só de 1 item — só precisa reprocessar o chunk inteiro se o
  JSON inteiro vier malformado (ver seção 15).
- exige, no contrato (seção 10), um campo de cobertura obrigatória: se a LLM devolver menos itens
  do que conceitos pedidos, isso é um estado de falha parcial explícito (seção 15), não um
  "silêncio" interpretado como concordância.

---

## 9. Contrato estruturado do detector determinístico

Baseado nos campos que **hoje existem de fato** (seção 2) mais os que a seção 5 identificou como
calculados-mas-descartados (escopo) — proposta, não implementação:

```json
{
  "concept_id": "ent-12-345678",
  "method": "deterministic",
  "assertion": "absent",
  "certainty": "certain",
  "temporality": "current",
  "experiencer": "patient",
  "conditionality": "unconditional",
  "matched_rule_id": "neg_direct_nega",
  "candidate_rule_ids": ["neg_direct_nega", "pseudo_nao_nega"],
  "cue_text": "Nega",
  "assertion_scope": { "text": "Nega alergias", "start": 0, "end": 13 },
  "concept_span": { "text": "alergias", "start": 5, "end": 13 },
  "anchor_status": "valid",
  "rule_set_version": "pt_br_context_lexicon.json@<hash do arquivo>"
}
```

Diferenças propositais em relação ao `{matched_rules, selected_rule, cues, scope,
concept_span, anchor_status, conflicts, method}` sugerido no pedido original:
- `concept_id` em vez de reaproveitar `entity_id` cru — o `entity_id` atual é gerado por hash
  (`tools.py:481`) e não é estável entre reprocessamentos do mesmo texto se qualquer coisa
  upstream mudar minimamente; um `concept_id` estável (por exemplo, `chunk_id` + índice do
  conceito dentro do chunk) é necessário pra casar resposta da LLM com o conceito certo em lote
  (seção 8).
- `candidate_rule_ids` em vez de `conflicts` — mais direto: lista todas as regras que bateram no
  texto e tinham escopo compatível, não só as que "conflitaram" (esse dado já existe em
  `_find_context_cues`, só não é exposto hoje — Limitação 2).
- `conditionality` incluído mesmo sem existir hoje (Limitação, seção 2) — como campo com valor
  fixo `"unconditional"` até o léxico ganhar uma categoria própria pra isso; documentar
  explicitamente que é um valor placeholder, não uma classificação real.
- `rule_set_version` — não existe hoje nenhum versionamento do arquivo de léxico; é pré-requisito
  pra observabilidade (seção 16), então entra aqui como parte do contrato desde o início.

---

## 10. Contrato estruturado da LLM

A referência do pedido original já é sólida; ajustada com os enums confirmados existentes no
motor determinístico (pra permitir comparação campo a campo direta), mais os campos exigidos
pelo desenho de lote (seção 8):

```json
{
  "concept_id": "ent-12-345678",
  "method": "llm",
  "assertion": "absent",
  "certainty": "certain",
  "temporality": "current",
  "experiencer": "patient",
  "conditionality": "unconditional",
  "evidence": [
    { "text": "Nega alergias", "start": 0, "end": 13 }
  ],
  "abstained": false,
  "reason": "Cue 'Nega' aplica-se diretamente ao conceito, mesma frase.",
  "model_version": "gpt-4o-mini",
  "prompt_version": "assertion_llm.v1"
}
```

Enums propostos, fechados, compartilhados entre os dois contratos (determinístico e LLM) —
condição necessária para o reconciliador comparar campo a campo em vez de string livre:

- `assertion`: `present | absent | possible | probable | historical | resolved` (os seis valores
  que **já existem** espalhados entre `tools.py` e o léxico — hoje sem um enum único que os
  junte, Limitação 1).
- `certainty`: `certain | uncertain | possible | unknown`.
- `temporality`: `current | historical | resolved | unknown`.
- `experiencer`: `patient | mother | father | sibling | family_member | other | unknown` (os
  quatro valores familiares que o léxico já cobre, mais `other`/`unknown` novos).
- `conditionality`: `unconditional | conditional | unknown` (campo novo, seção 2).

Regras de prompt (a maioria já é uma prática existente no repositório — `evidence` copiada
literalmente e validada por `anchor_concepts_to_text` já é o padrão usado em
`intl_clinical_terms`, seção 4):

- analisar só o `concept_id` pedido, nunca inventar conceito novo (mesma regra que já existe pra
  `intl_clinical_terms`, `prompts.py`);
- `evidence[].text` precisa bater literalmente no texto fornecido — validar com a mesma função
  `_find_span_offsets`/`_snap_span_start` já existente (reaproveitar, não duplicar);
- `abstained: true` sempre que a evidência não permitir decidir — em vez de forçar um valor
  (é o estado "desconhecido" que falta hoje, Limitação 3);
- `reason` curto (uma frase, não um raciocínio passo a passo) — evita gastar tokens com
  chain-of-thought desnecessário e reduz o que precisa ser armazenado pra auditoria (seção 16
  pede explicitamente para não guardar raciocínio extenso);
- proibições explícitas de escopo, batendo com as restrições do pedido original: não gerar
  código SNOMED, não mapear pra FHIR, não inventar conceito — nenhuma dessas ações é
  responsabilidade desta chamada.

---

## 11. Reconciliação automática

### Classificações operacionais propostas

A lista do pedido original já cobre bem os casos; adicionei dois que a exploração do código
tornou evidentes (offsets/schema são riscos reais, não hipotéticos — Limitação 6 mostra que o
schema hoje não protege contra isso):

```text
agreement                  — determinístico e LLM concordam em todos os campos
partial_agreement          — concordam em assertion, divergem em certainty/temporality/experiencer/conditionality
assertion_conflict         — divergem no campo mais crítico (assertion em si)
deterministic_only         — LLM abstained ou falhou, só o resultado da regra existe
llm_only                   — motor determinístico não aplicou nenhuma regra (equivalente a "None" hoje)
llm_abstained              — LLM devolveu abstained=true explicitamente
invalid_evidence           — evidence da LLM não bate literalmente no texto (falha de ancoragem)
schema_invalid             — resposta da LLM não valida contra o contrato (seção 10)
processing_failure         — timeout, erro de rede, exceção não tratada
```

### Política de decisão, por caso

| Caso | Decisão do reconciliador |
|---|---|
| `agreement` | Usa o resultado (os dois concordam); `clinical_validation_status: not_reviewed` sempre (seção 12) |
| `partial_agreement` | Usa `assertion` (concordante); preserva os dois resultados originais; marca `requires_clinical_review: true` |
| `assertion_conflict` | **Nunca decide sozinho o valor final** — usa o valor do motor determinístico como `final_context` provisório (é o que já é auditável e testado, seção 3), mas marca `requires_clinical_review: true` com prioridade alta e preserva os dois resultados lado a lado |
| `deterministic_only` (LLM abstida/falhou) | Usa o resultado determinístico; `processing_status: completed`, `requires_clinical_review` conforme os `review_flags` que já existem hoje |
| `llm_only` (regra não aplicou) | Usa o resultado da LLM, mas com `requires_clinical_review: true` — é justamente o caso onde hoje o sistema assume `"present"/"certain"` sem nenhuma evidência real (Limitação 3); ter uma segunda fonte de decisão aqui é uma melhoria direta, mas ainda não é validação clínica |
| `invalid_evidence` / `schema_invalid` | Descarta a resposta da LLM inteira para aquele conceito; trata como `deterministic_only`; registra o erro para observabilidade (seção 16) |
| `processing_failure` (timeout etc.) | Mesmo tratamento de `deterministic_only`; a pipeline **nunca para** por isso (requisito explícito) |

**Fato confirmado que fundamenta essa política:** o motor determinístico já é o único testado
exaustivamente nesta sessão (12 testes, 60 regras verificadas contra seus próprios exemplos) —
faz sentido que ele continue como base de decisão automática enquanto não houver dado real de
quão confiável a LLM é nesse domínio especificamente. A LLM entra como **checagem independente
que expande cobertura** (pega os casos que o léxico não tem regra pra cobrir — `llm_only`), não
como substituta.

---

## 12. Continuidade sem humano no loop — `processado` vs `validado clinicamente`

**Fato confirmado, achado nesta exploração:** os campos `requires_clinical_review`,
`review_reason` (no sentido de revisão *clínica*, distinto do `review_reason` técnico que já
existe em `tools.py:506`), `validation_status` e `clinical_validation_status` **não existem em
nenhum lugar do código hoje**. O que existe é `requires_human_review`/`review_flags`/
`review_reason` (`tools.py:482-506`), que é um sinal técnico de "esta decisão automática tem um
motivo estrutural pra ser revisada" — não um registro de que alguém revisou.

Proposta de separação explícita de dois campos, nunca um só:

```json
{
  "processing_status": "completed",
  "clinical_validation_status": "not_reviewed"
}
```

- `processing_status`: `completed | failed | partial` — sobre a execução automática (determinístico
  + LLM + reconciliação rodaram e produziram um `final_context`, mesmo que com conflito).
- `clinical_validation_status`: `not_reviewed | reviewed_confirmed | reviewed_corrected` — só
  muda quando um médico interage, fora do escopo da execução automática da pipeline. Nesta fase,
  **sempre** `not_reviewed` na saída da pipeline — nenhum código nesta fase teria autoridade pra
  escrever `reviewed_*`.

A pipeline continua para SNOMED/FHIR com `processing_status: completed` mesmo em
`assertion_conflict`/`llm_abstained`/`processing_failure` — o requisito "não interromper" já é
compatível com o desenho do runner atual (`backend/workflow/runner.py`), que já trata
`status: "review_required"` como um status que **não bloqueia**, só marca (confirmado:
`PipelineStageExecution` grava `review_required` e o run continua, `runner.py` não tem nenhum
ponto de espera bloqueante nesse status).

---

## 13. Propagação para SNOMED

**Fato confirmado:** `terminology_mapper/agent/graph.py:snomed` (lido integralmente nesta
sessão) já **nunca** deixa o código SNOMED alterar `assertion_status` — o campo é só copiado
adiante (`"assertion_status": entity.get("assertion_status")`, sem lógica condicional). Isso já
está certo hoje e não precisa mudar.

**O que muda com a arquitetura híbrida:** hoje o conceito que chega em `/snomed` vem de um único
resultado (`AssertionResultSet.assertions`). Com reconciliação, o que chega precisa ser o
`final_context` do reconciliador, não o resultado bruto de nenhuma das duas fontes isoladas —
`terminology_mapper` não muda de responsabilidade (**não deveria decidir nada sobre assertion**),
só passa a receber um payload com mais proveniência (`reconciliation` embutido ou referenciado).

**Confirma-se também:** todo conceito é buscado no SNOMED hoje, independente de
`assertion_status` (não há filtro por status antes da chamada a `search_snomed` em
`terminology_mapper/agent/graph.py:70-98`) — isso já é o comportamento correto pro requisito "o
mesmo conceito pode ser mapeado independentemente de estar presente, negado ou histórico" (o
código SNOMED representa o *conceito*, a assertion representa o *que se afirma sobre ele* — já
são tratados como dimensões separadas, coerente com "não misturar assertion com o código SNOMED"
do pedido).

**Recomendação:** manter esse desacoplamento; só adicionar ao payload de entrada de
`terminology_mapper` os campos de reconciliação (`reconciliation.classification`,
`clinical_validation_status`) para que fiquem disponíveis a jusante sem forçar
`terminology_mapper` a decidir nada sobre eles — ele só encaminha.

---

## 14. Propagação para FHIR

**Fatos confirmados** (lidos integralmente nesta sessão):

- `fhir_transaction_factory/service.py:_resource_for_mapping` só gera **um tipo de recurso**:
  `Observation` — `resourceType` é uma string fixa no código (`"resourceType": "Observation"`),
  não depende de `assertion_status`/tipo semântico do conceito.
- `_resource_for_mapping` **bloqueia** (não gera recurso) qualquer entrada com
  `assertion_status in {"absent", "possible"}` (`service.py:16`) — ou seja, hoje **achados
  ausentes e possíveis simplesmente não viram FHIR nenhum**, nem um `Observation` com
  `valueBoolean: false`. Isso é uma decisão de design já existente, não um bug encontrado agora,
  mas é diretamente relevante: se a arquitetura híbrida aumentar a confiança nas negações
  detectadas, ainda assim elas continuariam sem representação FHIR até essa regra mudar — fora do
  escopo desta exploração de periferia, mas registrado porque afeta o valor prático da melhoria.
- Não existe validação contra nenhum **perfil FHIR/Implementation Guide real** em
  `ig_profile_validator/service.py` — as quatro checagens ali são estruturais (Bundle bem-formado,
  grounding válido, sem decisão pendente, cada `entry` tem `resourceType`+`request`), não contra
  um `StructureDefinition` (já documentado em `pipe/ig_profile_validator/README.md`, escrito
  nesta sessão).
- `fhir_mapping` já existe no resultado de assertion hoje, mas **sempre desabilitado**
  (`"disabled": true`, `tools.py:507-513`) — reflete a mesma trava de segurança documentada em
  `docs/roadmap_assertion_para_fhir.md`.

**Recomendação, sem alterar responsabilidade sem justificar (conforme pedido):** não mudar
`fhir_transaction_factory` nesta fase. A saída da reconciliação (`final_context` +
`clinical_validation_status`) deveria propagar como metadado adicional (`extension` FHIR, seguindo
o mesmo padrão já usado para `source-span`, `service.py:35-40`), mas **gerar recurso FHIR pra
achados negados/possíveis continua sendo uma decisão de política clínica separada**, já
identificada e não resolvida em `docs/roadmap_assertion_para_fhir.md` seção 7 — não é escopo
desta exploração de periferia resolver isso também.

---

## 15. Resiliência da integração com LLM

Como hoje a LLM roda condicionalmente (só quando há `OPENAI_API_KEY`, sempre com `try/except`
silencioso, `_llm()`/chamadas em `tools.py`), a nova chamada obrigatória precisa de uma postura
diferente — hoje uma falha de LLM em `expand_medical_terms`/`intl_clinical_terms` já cai
silenciosamente pro fallback determinístico (`tools.py:233-245`, `265-277`); a mesma filosofia
serve de base:

- **Timeout + retry**: reaproveitar o padrão de `ChatOpenAI` (já usado, aceita `timeout`/
  `max_retries` como parâmetro — não configurado explicitamente hoje em `_llm()`,
  `tools.py:84-90`) — definir um teto curto (poucos segundos) por chamada, já que é por chunk, não
  por documento.
- **Validação de JSON**: reaproveitar `_extract_json_object`-equivalente já usado em
  `document_preparation/agent/tools.py:segmentar_em_blocos_ia` (extrai o objeto JSON de dentro de
  possíveis fences de markdown) — mesmo padrão, aplicado ao novo contrato.
- **Reparo ou rejeição**: se o JSON não validar contra o contrato (seção 10) mesmo após tentativa
  de extração, tratar como `schema_invalid` (seção 11) — nunca tentar "adivinhar" o campo que
  faltou.
- **Falha da LLM deve**: manter o resultado determinístico (`deterministic_only`, seção 11) e
  **seguir automaticamente** — nunca impedir a pipeline, conforme requisito 7 do pedido.
- **Versionamento de prompt/modelo**: hoje **não existe** nenhum versionamento de prompt em
  produção (confirmado: os prompts em `pipe/ai_extraction/agent/prompts.py` não carregam versão;
  a feature de prompts editáveis construída nesta sessão — `PromptTemplate`/`PromptVersion`,
  `backend/workflow/models.py` — já resolve isso parcialmente para os 5 prompts hoje cadastrados,
  mas um prompt novo de assertion precisaria ser adicionado ao catálogo,
  `backend/workflow/prompt_catalog.py`, para herdar esse versionamento de graça).
- **Cache/idempotência**: não existe hoje nenhum cache de chamada de LLM em `ai_extraction`. Pra
  chamada obrigatória-por-chunk, um cache chaveado por `(rule_set_version, prompt_version,
  model_version, hash do texto do chunk)` evitaria rechamar a LLM em reprocessamento do mesmo
  documento sem mudança de conteúdo — não existe infraestrutura de cache no repositório hoje
  (nenhum Redis/memcached referenciado), então isso é uma adição de infraestrutura, não só de
  código.

---

## 16. Observabilidade e auditoria

Proposta de estrutura por conceito, ajustada aos campos que **já existem e podem ser
reaproveitados** em vez de inventados do zero:

```json
{
  "concept_id": "ent-12-345678",
  "source_span": { "text": "alergias", "start": 5, "end": 13 },
  "anchor_validation": { "status": "valid", "snapped": false },
  "deterministic_result": { "...": "contrato da seção 9" },
  "llm_result": { "...": "contrato da seção 10" },
  "reconciliation": { "classification": "agreement", "final_context": { "...": "..." } },
  "rule_set_version": "pt_br_context_lexicon.json@<hash>",
  "prompt_version": "assertion_llm.v1",
  "model_version": "gpt-4o-mini",
  "pipeline_run_id": "<run_id já existente em todo o pipeline>",
  "processing_status": "completed",
  "clinical_validation_status": "not_reviewed"
}
```

`pipeline_run_id`/`document_id`/`correlation_id` **já existem** e já se propagam por toda a
pipeline (confirmado em todos os `service.py` lidos nesta sessão — é o padrão universal de
rastreabilidade do projeto); reaproveitar, não reinventar. `write_debug_snapshot`
(`pipe/contracts/artifacts.py:121-152`) já é o mecanismo existente de persistir esse tipo de
estado por serviço — o registro por conceito poderia entrar como parte do `summary`/payload que
já é gravado ali, sem precisar de um mecanismo de storage novo.

**Não armazenar** (conforme requisito explícito): texto de raciocínio estendido da LLM — o
contrato da seção 10 já limita isso ao pedir `reason` curto, então não há nada de raciocínio
interno para vazar pra auditoria, por construção do prompt.

---

## 17. Matriz de testes

Construída a partir de casos **reais** confirmados no repositório nesta sessão, não hipotéticos —
cada linha cita a fonte:

| Categoria pedida | Caso real usado | Fonte |
|---|---|---|
| Afirmação positiva | `"Paciente com diabetes."` | `tests/test_ai_extraction_span_anchoring.py` |
| Negação | `"Nega alergias."` / `"Nega comorbidades."` | Exemplo original do usuário, `tests/test_ai_extraction_context_lexicon.py` |
| Incerteza | `"Possível pneumonia."` | `pt_br_context_lexicon.json`, `uncertainty_possivel` |
| Probabilidade | `"Provável pneumonia."` | `pt_br_context_lexicon.json`, `uncertainty_provavel` (Limitação 1 — hoje mal tratado) |
| Histórico | `"História de asma."` | `pt_br_context_lexicon.json`, `temporality_historia_de` |
| Resolução | `"Dor resolvida."` | `pt_br_context_lexicon.json`, `temporality_resolvido` (Limitação 1) |
| Experiencer familiar | `"Mãe com diabetes."` / `"HMF: TIO CA DE INTESTINO. MÃE CA DE TIREÓIDE E ÚTERO"` | `pt_br_context_lexicon.json` + `data/Ex 2.txt` (caso real de gap de cobertura) |
| Contexto condicional | **Não há caso real no repositório** — campo não existe hoje (Limitação, seção 2); só pode ser testado depois que a categoria for criada | — |
| Múltiplos conceitos, mesma sentença | `"AR: MV diminuído em base D, com estertores crepitantes, SEM sibilos"` (chunk real do caso Marcos Vinícius, sessão anterior) | histórico desta conversa |
| Coordenação/contraste | `"Nega febre, porém refere dor."` | `pt_br_context_lexicon.json`, `terminator_porem` |
| Exceção | `"Sem lesão, exceto escoriação."` | `pt_br_context_lexicon.json`, `exception_exceto` (Limitação — não implementado no motor portado) |
| Mudança de sentença | `"Nega alergias. Paciente procura atendimento por dor intensa..."` | `tests/test_ai_extraction_context_lexicon.py:test_negation_does_not_leak_into_next_sentence` |
| Mudança de seção | `_SECTION_BOUNDARY_RE` sobre texto com dois cabeçalhos conhecidos | `context_lexicon.py:41-44` — **sem teste automatizado hoje**, gap a preencher |
| Abreviações | `"AR:"`, `"ACV:"`, `"HDA 29/10:"` | `data/Ex 1.txt`, `data/Ex 2.txt` |
| Acento / sem acento | `"não"` vs `"nao"` | `pt_br_context_lexicon.json` (regras separadas, Limitação 4) |
| Frase incompleta | **Não identificado nenhum caso real tratado explicitamente** — hipótese: `_find_sentence_bounds`-equivalente do motor legado nunca foi portado para tratar frase sem pontuação final | Marcado como hipótese, não fato |
| Spans inválidos | `"a alergias"` em vez de `"alergias"` | Caso real corrigido nesta sessão, `tests/test_ai_extraction_span_anchoring.py` |
| Ocorrência múltipla do mesmo termo | **Sem teste hoje** — `_find_span_offsets` usa `.find()` (primeira ocorrência só) | Gap identificado, sem caso real testado |
| Conflito regra × LLM | **Não aplicável hoje** — não há LLM na etapa; será o primeiro teste possível só depois da implementação | — |
| Timeout / JSON inválido / resposta parcial / reexecução | **Não aplicável hoje** — mesma razão | — |

---

## 18. Métricas de avaliação

Separadas por dimensão, coerente com os campos que o contrato final (seção 9-11) produziria —
nenhuma dessas métricas existe hoje calculada em produção (`evaluate_assertion_predictions`
existe no motor **legado**, `pipe/agent/clinical_context/metrics.py`, mas não é chamada fora de
teste unitário isolado — mesmo achado já registrado em `docs/roadmap_assertion_para_fhir.md`):

- **Ancoragem**: taxa de `anchor_status: valid` vs `snapped` vs `rejected` por documento.
- **Assertion / certainty / temporality / experiencer / conditionality**: acurácia individual
  contra gold set (quando existir — hoje não há gold set anotado para `ai_extraction`, só os
  `examples_positive`/`examples_negative` embutidos no léxico, que servem de proxy, não de gold
  set clínico real).
- **Concordância regra × LLM**: taxa de `agreement`/`partial_agreement`/`assertion_conflict` —
  a métrica mais nova e mais importante pra decidir se vale evoluir pra Alternativa C (seção 6).
- **Taxa de abstention da LLM**: `llm_abstained` / total.
- **Taxa de "sem regra aplicável"**: `llm_only` / total — mede diretamente o quanto a LLM está
  cobrindo gap real de cobertura do léxico (relevante dado o achado da Limitação de cobertura de
  padrão familiar, seção 3).
- **Evidências inválidas / falhas de schema**: `invalid_evidence` + `schema_invalid` / total.
- **Custo/latência por conceito e por documento**: novo, não existe hoje nenhuma medição de custo
  de LLM em `ai_extraction` (nenhum contador de token nem custo em nenhum lugar do código lido).
- **Taxa de falha parcial / estabilidade entre reexecuções**: novo.

**Atenção especial pedida (negado/incerto/histórico/familiar virando ativo do paciente):**
é exatamente o que `assertion_conflict` mede quando o campo divergente é `assertion` ou
`experiencer` — recomendo tratar esses dois campos com peso/prioridade maior que
`certainty`/`temporality` na política de reconciliação (seção 11), porque são os dois que, se
errados, mudam o fato clínico em si (quem tem o quê), não só a confiança sobre o fato.

---

## 19. Plano incremental de implementação

Nesta ordem, cada fase só depende da anterior:

1. **Fechar os contratos** (seções 9-10) como modelos Pydantic dentro de
   `pipe/ai_extraction/agent/` — sem mudar comportamento, só formalizar o que já existe
   implicitamente (Limitação 6) e adicionar os campos hoje descartados (escopo, Limitação 2).
2. **Corrigir Limitações 1 e 3** no motor determinístico existente (mapear
   `probable`/`resolved`/estado sem regra pro enum novo) — melhora o lado determinístico antes
   de ter algo para compará-lo.
3. **Implementar a chamada de LLM** (contrato da seção 10, granularidade por chunk/lote da seção
   8, local de execução da seção 7) — sem reconciliação ainda, só gravando os dois resultados
   lado a lado pra começar a coletar dado real de concordância (métrica da seção 18).
4. **Implementar o reconciliador** (seção 11) como função determinística pura, testável sem LLM
   real (usando fixtures dos dois contratos).
5. **Adicionar `processing_status`/`clinical_validation_status`** (seção 12) ao contrato final e
   propagar pra frente (SNOMED/FHIR) como metadado, sem mudar a lógica de negócio dessas etapas
   (seções 13-14).
6. **Observabilidade** (seção 16) — pode entrar em paralelo com qualquer fase acima, já que
   reaproveita `write_debug_snapshot` existente.
7. **Medir e decidir sobre Alternativa C** (seção 6) — só depois de ter dado real de taxa de
   conflito da fase 3-4.

---

## 20. Arquivos que precisariam ser alterados

Confirmados como os pontos de mudança, dado o mapeamento das seções 1-9 (nenhum arquivo fora
desta lista foi identificado como necessário nesta exploração):

- `pipe/ai_extraction/agent/context_lexicon.py` — expor `scope_start`/`scope_end` (Limitação 2),
  normalizar enum de `assertion`/`certainty`/`temporality` (Limitação 1).
- `pipe/ai_extraction/agent/tools.py` — nova tool de LLM para periferia; `assertion_for_concept`
  passa a orquestrar determinístico + LLM + reconciliação (ou delega a um novo módulo).
- `pipe/ai_extraction/agent/graph.py` — nó `assertion_detection` passa a chamar em lote por chunk
  em vez de em loop por conceito (mudança de granularidade, seção 8).
- `pipe/ai_extraction/agent/prompts.py` — novo template de prompt para a chamada de assertion.
- Novo arquivo — módulo do reconciliador (proposta: `pipe/ai_extraction/agent/reconciliation.py`,
  nome não confirmado no repositório, é sugestão).
- `pipe/contracts/assertion_result_set.v1.schema.json` — apertar o schema dos itens (Limitação 6).
- `backend/workflow/prompt_catalog.py` — cadastrar o novo prompt para herdar o versionamento já
  construído nesta sessão.
- `pipe/ai_extraction/README.md` — documentar a arquitetura híbrida nova (mesmo padrão já mantido
  atualizado ao longo desta sessão).
- `tests/test_ai_extraction_context_lexicon.py` / novo arquivo de teste — cobrir reconciliador e
  contratos.

---

## 21. Riscos e trade-offs

- **Custo real desconhecido**: não há hoje nenhuma medição de custo de LLM em produção neste
  serviço — rodar a LLM para 100% dos conceitos (não só fallback) multiplica esse custo por um
  fator hoje não medido. Mitigação: medir na fase 3 do plano antes de decidir sobre granularidade
  final ou sobre a Alternativa C.
- **Latência por documento**: com chunks já granulares (uma entrada clínica por chunk, desde a
  correção desta sessão), um documento típico gera dezenas de chunks — dezenas de chamadas de LLM
  em série ou paralelo por documento. Mitigação: paralelismo com limite de concorrência (seção
  15), medir latência real na fase 3.
- **Dependência de disponibilidade da OpenAI**: hoje toda falha de LLM já cai em fallback
  determinístico silencioso — a "obrigatoriedade" da LLM não deve virar uma dependência dura;
  reforça a necessidade da política de resiliência (seção 15) desde o primeiro incremento.
- **Risco already confirmed de over-flagging**: a rede de segurança de menção familiar adicionada
  nesta sessão (`possible_unresolved_family_mention`) já pode gerar falsos positivos de revisão
  se um documento mencionar "familiar" fora de contexto clínico — com LLM rodando em paralelo,
  esse tipo de sinal de baixa precisão poderia, em tese, ser substituído por uma checagem mais
  precisa da própria LLM; mas isso só deveria acontecer depois de medir a precisão real da LLM
  nesse ponto específico (não presumir que é melhor sem medir, mesmo pedido de rigor desta
  exploração).
- **Risco de o schema apertado (Limitação 6) quebrar consumidores existentes**: `frontend`
  (`AssertionResultSetView.tsx`) e `terminology_mapper` leem campos hoje sem validação de schema
  — apertar o schema é seguro para escrita nova, mas precisa de um plano de migração se algum
  consumidor depender de um campo que for renomeado (nenhuma renomeação foi proposta nas seções
  9-10, só adição — risco baixo, mas registrado).

---

## 22. Sugestões de nomenclatura para "Detecção de Periferias"

O termo "periferia" já é usado consistentemente em `docs/metodologia_periferias_ebers_brateca_fhir.md`
e foi adotado nesta sessão no rótulo de UI — não há evidência no código de que o termo cause
confusão hoje. Se a arquitetura híbrida for adiante, o nome pode continuar servindo — a mudança
de mecanismo (determinístico → híbrido) não muda o que a etapa representa conceitualmente
(contexto ao redor do conceito: negação, incerteza, tempo, sujeito). Alternativas consideradas,
sem recomendação forte de troca:

- **"Detecção de Periferias"** (atual) — mantém consistência com a documentação já existente.
- **"Contexto Clínico"** — mais genérico, alinhado ao nome do módulo legado
  (`clinical_context`), mas perderia a ligação já estabelecida com "periferia" no vocabulário do
  projeto.
- **"Assertion & Contexto"** — mais técnico, provavelmente pior para uma UI voltada a médicos.

**Recomendação:** manter "Detecção de Periferias" — não há motivo técnico encontrado nesta
exploração para trocar, e trocar geraria descontinuidade com a documentação e com a decisão já
tomada nesta mesma sessão.

---

## 23. Fatos vs. hipóteses vs. recomendações — resumo

**Fatos confirmados diretamente no código** (a imensa maioria deste documento): todo o mapeamento
da seção 1, os campos da seção 2, o comportamento do motor da seção 3, a mecânica de ancoragem da
seção 4, as seis limitações da seção 5 (cada uma com uma forma de reprodução real, a maioria com
teste automatizado já escrito nesta sessão), os fatos das seções 13-14 sobre SNOMED/FHIR.

**Hipóteses explicitamente marcadas como tal** (não confirmadas): comportamento com frase
incompleta (seção 17), se `_find_sentence_bounds`-equivalente do motor legado resolveria isso caso
portado — não testado.

**Recomendações arquiteturais** (opinião fundamentada nos fatos acima, não fato em si): toda a
seção 6 em diante — arquitetura híbrida, granularidade, contratos, reconciliador, plano de fases.

---

## 24. Recomendação final — arquitetura mínima inicial

A versão mais simples que atende aos 10 requisitos do pedido, sem construir nada que os fatos
desta exploração não sustentem como necessário agora:

1. Motor determinístico atual (seção 3) continua rodando, sem mudança de comportamento, só com as
   Limitações 1-2 corrigidas (enum fechado, escopo exposto) — pré-requisito pra comparação justa.
2. Uma chamada de LLM por chunk (não por conceito, não por documento), Alternativa A (análise
   independente, seção 6), local de execução dentro de `ai_extraction` (seção 7), contrato
   estrito da seção 10.
3. Reconciliador determinístico (sem LLM), política da seção 11, com `assertion`/`experiencer`
   como campos de prioridade máxima (seção 18).
4. `processing_status`/`clinical_validation_status` como campos novos e sempre distintos (seção
   12) — nunca inferir validação clínica de execução automática.
5. Nenhuma mudança em `terminology_mapper`/`fhir_transaction_factory` além de propagar os campos
   novos como metadado (seções 13-14) — a política de "o que vira recurso FHIR" é um problema
   identificado, mas separado, já registrado em `docs/roadmap_assertion_para_fhir.md`.

Isso cobre os 10 requisitos originais sem introduzir Alternativa C, cache, ou reforma de schema
além do estritamente necessário para o reconciliador funcionar — tudo o que essas peças extras
resolveriam pode ser adicionado depois, com dado real de concordância/custo em mãos (fase 7 do
plano, seção 19), em vez de decidido especulativamente agora.
