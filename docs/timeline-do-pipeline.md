# Timeline do pipeline Ebers

Este documento explica o que cada etapa exibida em **Timeline do pipeline** faz na interface `next-frontend`.

A timeline e a ordem das etapas vêm do orquestrador Django em `backend/workflow/runner.py`. Cada etapa chama um serviço, recebe artefatos de entrada, gera um artefato de saída e grava o status da execução.

## Como ler a timeline

Cada item da timeline representa um checkpoint do pipeline clínico:

- **stage**: nome lógico da etapa na orquestração.
- **service**: microserviço chamado pelo Django.
- **endpoint**: rota HTTP chamada no serviço.
- **attempts**: quantas vezes o stage foi executado naquela run.
- **duration**: tempo entre `started_at` e `finished_at`.
- **status**: estado operacional do stage.
- **error_message**: erro retornado quando a etapa falha.
- **artifact**: arquivo JSON versionado que carrega a transformação feita pela etapa.

Status principais:

- `pending`: etapa ainda não executada.
- `running`: etapa em execução.
- `completed`: etapa terminou sem revisão obrigatória.
- `review_required`: etapa produziu resultado, mas precisa de decisão humana antes de ser confiável para publicação.
- `failed`: erro fatal na etapa.
- `blocked`: etapa produziu artefato, mas bloqueou publicação por validação, revisão pendente ou configuração ausente.

## Resumo das etapas

| Ordem | Stage | Service | Endpoint | Entrada principal | Saída |
| --- | --- | --- | --- | --- | --- |
| 01 | `ingestion_api` | `ingestion_api` | `/documents` | texto clínico | `IngestionResult` |
| 02 | `document_preparation` | `document_preparation` | `/prepare` | `IngestionResult` | `DocumentPreparationResult` |
| 03 | `ai_extraction_concepts` | `ai_extraction` | `/concepts` | `DocumentPreparationResult` | `ConceptCandidateSet` |
| 04 | `ai_extraction_assertions` | `ai_extraction` | `/assertions` | `ConceptCandidateSet` | `AssertionResultSet` |
| 05 | `terminology_mapper_snomed` | `terminology_mapper` | `/snomed` | `AssertionResultSet` | `TerminologyMappingResult` |
| 06 | `fhir_transaction_factory` | `fhir_transaction_factory` | `/transactions` | `TerminologyMappingResult` | `FhirTransactionCandidate` |
| 07 | `entity_reconciliation` | `entity_reconciliation` | `/reconcile` | `FhirTransactionCandidate` | `ReconciliationResult` |
| 08 | `grounding_validator` | `grounding_validator` | `/validate` | `FhirTransactionCandidate`, `DocumentPreparationResult` | `GroundingValidationResult` |
| 09 | `ig_profile_validator` | `ig_profile_validator` | `/validate` | `FhirTransactionCandidate`, `ReconciliationResult`, `GroundingValidationResult` | `FhirValidationResult` |
| 10 | `fhir_upsert_service` | `fhir_upsert_service` | `/upsert` | `FhirValidationResult`, `FhirTransactionCandidate`, `ReconciliationResult` | `FhirPublicationReceipt` |

## 01. `ingestion_api`

Recebe o texto clínico bruto enviado pelo frontend ou por outro cliente.

O que faz:

- valida se existe texto clínico;
- usa ou recebe `run_id`, `document_id` e `correlation_id`;
- calcula `text_sha256` do texto original;
- registra a origem da entrada;
- grava o primeiro artefato da run.

Entrada:

- texto clínico (`text` ou `clinical_text_raw`).

Saída:

- `IngestionResult`.

Conteúdo importante:

- `raw_document.text`;
- `raw_document.text_sha256`;
- `summary.chars`;
- `summary.lines`.

Quando falha:

- texto vazio ou ausente.

Papel na revisão humana:

- é a referência original da run;
- serve para comparar se as etapas seguintes preservaram o sentido do texto.

## 02. `document_preparation`

Prepara o texto para extração clínica.

O que faz:

- lê o `IngestionResult`;
- segmenta o texto em linhas e blocos estruturais;
- tenta detectar seções clínicas como HDA, OBJETIVO, CONDUTA, PLANO;
- anonimiza ou mascara possíveis PHI;
- gera chunks menores para as próximas etapas.

Entrada:

- `IngestionResult`.

Saída:

- `DocumentPreparationResult`.

Conteúdo importante:

- `prepared_document.block_count`;
- `anonymized_document.text`;
- `anonymized_document.phi_map`;
- `chunks`.

Quando falha:

- texto bruto vazio;
- erro no preparo, segmentação ou anonimização.

Papel na revisão humana:

- permite conferir se o texto foi segmentado corretamente;
- permite checar se nenhum trecho clinicamente importante foi perdido;
- ajuda a diagnosticar falhas posteriores de grounding.

## 03. `ai_extraction_concepts`

Normaliza cada segmento e extrai candidatos a conceitos clínicos a partir do texto preparado.

O que faz:

- lê os chunks preparados;
- normaliza cada segmento, expandindo siglas e abreviações;
- infere categoria apenas internamente, sem gerar uma etapa `CategorySet` na pipeline;
- extrai conceitos apenas dos trechos `Clinical` e `Diagnostics`;
- extrai termos candidatos;
- ancora os conceitos no texto para preservar evidência.

Entrada:

- `DocumentPreparationResult`.

Saída:

- `ConceptCandidateSet`.

Conteúdo importante:

- texto original ou anonimizado do chunk;
- conceito candidato;
- categoria clínica;
- span ou evidência no texto;
- auditoria de conceitos quando não há candidato aceito.

Quando falha:

- artefato de preparação ausente ou inválido;
- erro de normalização, extração ou ancoragem.

Papel na revisão humana:

- mostra quais entidades clínicas serão avaliadas nas próximas etapas;
- mostra a normalização aplicada a cada segmento;
- se um conceito importante não aparece aqui, ele não chegará ao SNOMED nem ao FHIR.

## 04. `ai_extraction_assertions`

Decide se cada conceito está presente, ausente ou incerto no texto.

O que faz:

- lê os conceitos candidatos;
- avalia contexto linguístico;
- detecta negação e incerteza;
- marca cada entidade como `present`, `absent` ou `possible`;
- pode marcar entidades para revisão humana.

Entrada:

- `ConceptCandidateSet`.

Saída:

- `AssertionResultSet`.

Conteúdo importante:

- `assertions[].source_concept`;
- `assertions[].assertion_status`;
- `assertions[].source_span`;
- `assertions[].requires_human_review`;
- `assertions[].review_reason`.

Quando entra em revisão:

- existe ao menos uma assertion com `requires_human_review`.

Papel na revisão humana:

- é onde o revisor confirma se uma entidade foi afirmada, negada ou apenas sugerida;
- exemplo: "Nega febre" deve ser `absent`, não `present`.

## 05. `terminology_mapper_snomed`

Mapeia conceitos/assertions para códigos SNOMED.

O que faz:

- lê as assertions;
- pesquisa candidatos SNOMED;
- escolhe um `selected_snomed` quando encontra candidato confiável;
- preserva a evidência textual;
- marca revisão quando não encontra candidato ou quando a etapa anterior já exigia revisão.

Entrada:

- `AssertionResultSet`.

Saída:

- `TerminologyMappingResult`.

Conteúdo importante:

- `terminology_mappings[].source_concept`;
- `terminology_mappings[].assertion_status`;
- `terminology_mappings[].snomed_candidates`;
- `terminology_mappings[].selected_snomed`;
- `terminology_mappings[].requires_human_review`;
- `terminology_mappings[].review_reason`.

Quando entra em revisão:

- não há candidato SNOMED;
- `selected_snomed` é `null`;
- a razão costuma ser `missing_snomed_candidate`;
- a assertion anterior já exigia revisão.

Papel na revisão humana:

- é o principal ponto de humano no loop hoje;
- o revisor pode preencher código SNOMED, display e marcar a entidade como revisada;
- ao salvar e reprocessar, as etapas posteriores são invalidadas e recalculadas.

Observação operacional:

- em ambiente local, se `SNOMED_VECTOR_DB` não estiver habilitado/configurado, a busca SNOMED retorna vazia e esta etapa tende a ficar em `review_required`.

## 06. `fhir_transaction_factory`

Transforma mapeamentos SNOMED revisados em uma transação FHIR candidata.

O que faz:

- lê o `TerminologyMappingResult`;
- cria recursos FHIR para mapeamentos publicáveis;
- hoje gera principalmente `Observation`;
- cria uma `Bundle` FHIR do tipo `transaction`;
- bloqueia entidades que não podem ser publicadas.

Entrada:

- `TerminologyMappingResult`.

Saída:

- `FhirTransactionCandidate`.

Conteúdo importante:

- `bundle_candidate.resourceType`;
- `bundle_candidate.type`;
- `bundle_candidate.entry`;
- `bundle_candidate.blocked_entities`;
- `provenance_draft`.

Quando entra em revisão:

- algum mapeamento ainda tem `requires_human_review`;
- não há `selected_snomed`;
- assertion está `absent` ou `possible`;
- a entidade não é publicável antes da reconciliação.

Papel na revisão humana:

- mostra o que será convertido em FHIR;
- mostra quais entidades foram bloqueadas e por qual motivo.

## 07. `entity_reconciliation`

Decide como os recursos candidatos devem se relacionar com entidades já existentes ou com episódios clínicos.

O que faz:

- lê a transação FHIR candidata;
- agrupa entradas por chave clínica;
- decide se deve criar recurso, criar novo episódio ou exigir revisão;
- propaga entidades bloqueadas como `revisaoHumana`.

Entrada:

- `FhirTransactionCandidate`.

Saída:

- `ReconciliationResult`.

Conteúdo importante:

- `decisions[].decision`;
- `decisions[].reason`;
- `decisions[].entries`;
- `decisions[].entity_id`.

Quando entra em revisão:

- há decisão `revisaoHumana`;
- geralmente isso vem de `blocked_entities` da etapa FHIR.

Papel na revisão humana:

- informa se a entidade deve virar recurso novo, episódio novo, evidência ou revisão;
- evita publicar algo antes de resolver ambiguidade clínica.

## 08. `grounding_validator`

Valida se os recursos FHIR candidatos continuam ancorados no texto preparado.

O que faz:

- lê a transação FHIR candidata;
- lê os chunks preparados;
- verifica se o `source_span` de cada recurso existe no texto preparado;
- produz achados de grounding por entidade.

Entrada:

- `FhirTransactionCandidate`;
- `DocumentPreparationResult`.

Saída:

- `GroundingValidationResult`.

Conteúdo importante:

- `valid`;
- `findings[].entity_id`;
- `findings[].valid`;
- `findings[].source_span`;
- `findings[].reason`.

Quando bloqueia:

- algum `source_span` não é encontrado no documento preparado;
- status pode ser `blocked`.

Papel na revisão humana:

- protege contra recurso FHIR sem evidência textual;
- ajuda a detectar erro de chunking, ancoragem ou transformação.

## 09. `ig_profile_validator`

Valida o bundle FHIR candidato contra regras mínimas de perfil e gates anteriores.

O que faz:

- lê a transação FHIR;
- lê a reconciliação;
- lê o grounding;
- verifica se o bundle é uma transação FHIR;
- verifica se cada entry tem `resourceType` e `request`;
- bloqueia se há grounding inválido;
- bloqueia se há revisão humana pendente.

Entrada:

- `FhirTransactionCandidate`;
- `ReconciliationResult`;
- `GroundingValidationResult`.

Saída:

- `FhirValidationResult`.

Conteúdo importante:

- `valid`;
- `issues[].severity`;
- `issues[].code`;
- `issues[].message`.

Quando bloqueia:

- bundle FHIR inválido;
- grounding inválido;
- revisão humana pendente;
- entry sem `resourceType`;
- entry sem `request`.

Papel na revisão humana:

- concentra os motivos técnicos e clínicos que impedem publicação;
- ajuda a separar erro de modelagem FHIR de revisão clínica pendente.

## 10. `fhir_upsert_service`

Publica a transação FHIR no destino configurado, quando todos os gates anteriores permitem.

O que faz:

- lê a validação FHIR;
- lê a transação candidata;
- lê a reconciliação;
- bloqueia publicação se a validação falhou;
- bloqueia publicação se há revisão humana pendente;
- bloqueia publicação se `FHIR_STORE_URL` não estiver configurado;
- quando permitido, envia o bundle para o FHIR Store;
- grava um recibo de publicação.

Entrada:

- `FhirValidationResult`;
- `FhirTransactionCandidate`;
- `ReconciliationResult`.

Saída:

- `FhirPublicationReceipt`.

Conteúdo importante:

- `published`;
- `receipt.fhir_store_url_configured`;
- `receipt.blocked_reasons`;
- `receipt.response`.

Quando bloqueia:

- `fhir_validation_failed`;
- `human_review_pending`;
- `missing_fhir_store_url`;
- `fhir_store_rejected_transaction`;
- `fhir_store_request_failed`.

Papel na revisão humana:

- confirma se houve publicação real;
- se não houve, mostra a razão de bloqueio;
- em desenvolvimento local, é esperado bloquear quando `FHIR_STORE_URL` não está configurado.

## Como a correção humana afeta a timeline

Quando o revisor corrige um artefato no frontend:

1. O Next envia o payload corrigido para o Django.
2. O Django valida o JSON contra o contrato do schema.
3. Um novo artefato é gravado com novo SHA-256.
4. A revisão é registrada em `run.metadata.human_reviews`.
5. Os stages posteriores ao artefato corrigido voltam para `pending`.
6. Ao escolher **Salvar e reprocessar**, o pipeline retoma a partir do checkpoint corrigido.

Exemplo comum:

- correção em `TerminologyMappingResult`;
- `fhir_transaction_factory`, `entity_reconciliation`, `grounding_validator`, `ig_profile_validator` e `fhir_upsert_service` são invalidados;
- o pipeline recalcula FHIR, reconciliação, validações e recibo de publicação com o SNOMED corrigido.

## Regra prática para depuração

Use a timeline assim:

1. Primeiro olhe o primeiro stage em `failed`, `blocked` ou `review_required`.
2. Abra o artefato desse stage.
3. Se for `TerminologyMappingResult`, revise SNOMED no formulário estruturado.
4. Se for `FhirTransactionCandidate`, veja `blocked_entities`.
5. Se for `ReconciliationResult`, veja decisões `revisaoHumana`.
6. Se for `GroundingValidationResult`, confira spans ausentes.
7. Se for `FhirValidationResult`, leia `issues`.
8. Se for `FhirPublicationReceipt`, veja `blocked_reasons`.

O `correlation_id` exibido no cabeçalho da run serve para cruzar a execução do frontend com logs do Django e dos serviços.
