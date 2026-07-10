# Do Assertion Detection ao FHIR: roadmap completo e critério de sucesso

> Documento de referência única para entender **tudo** que acontece entre o texto clínico bruto
> e um recurso FHIR válido — e o que falta construir para chegar lá.
>
> Leitura recomendada em conjunto com:
> - [`assertion_detection.md`](./assertion_detection.md) — detalhe técnico do que já roda hoje.
> - [`metodologia_periferias_ebers_brateca_fhir.md`](./metodologia_periferias_ebers_brateca_fhir.md) — a metodologia e o roadmap em fases que este documento operacionaliza.
> - [`deep-research-result.md`](./deep-research-result.md) — a pesquisa que fundamenta as decisões de assertion/context e SNOMED/FHIR.

---

## 1. Resumo executivo

**O critério de sucesso do projeto é gerar um recurso FHIR (`Observation`, `Condition`,
`MedicationStatement`, `FamilyMemberHistory`, etc.) que seja clinicamente correto,
rastreável até o texto original e validado contra o schema oficial.** Isso é o *fim* da
pipeline, não uma etapa qualquer no meio dela.

Hoje, a Ebers já resolve a parte mais difícil e mais arriscada do problema — **saber o que o
texto realmente afirma** (assertion detection). Ela ainda não resolve a parte final —
**transformar isso em FHIR de forma segura**. O motivo de ainda não termos FHIR não é falta de
código de exportação; é que **gerar FHIR direto de um chunk de texto isolado é uma decisão
clinicamente perigosa**, e o projeto decidiu, corretamente, bloquear essa etapa até ter uma base
sólida por baixo dela.

Este documento explica, em ordem, com exemplos:

1. O que já existe e funciona (`assertion_detection`).
2. Por que FHIR não pode nascer direto disso.
3. Os 5 estágios que faltam para chegar ao FHIR.
4. O plano de ação, em fases, com entregáveis concretos.
5. Como saber que "terminamos" — o critério de sucesso, com exemplo de Bundle FHIR final.

---

## 2. Glossário rápido (termos usados neste documento)

| Termo | O que significa, em uma frase |
|---|---|
| **Entidade clínica** | Um conceito clínico identificado no texto (ex.: "edema", "febre", "vancomicina"). |
| **Assertion status** | O que foi afirmado sobre a entidade: presente, ausente, possível, histórico etc. |
| **Periferia / contexto** | A palavra ou construção que muda o significado da entidade (ex.: "sem" em "sem edema"). |
| **Semantic role** | Se a entidade é um achado clínico, um cabeçalho de seção, ou um qualificador de outro achado. |
| **Chunk** | Um pedaço de texto processado pela pipeline (parágrafo/frase segmentada). |
| **Consolidação de corpus** | Juntar entidades de vários chunks/notas da mesma internação numa linha do tempo única. |
| **HITL** | *Human-in-the-loop*: revisão humana que valida ou corrige o que o sistema decidiu. |
| **Gold set** | Conjunto de exemplos revisados por humano, usado para medir a qualidade do sistema. |
| **FHIR candidate** | Uma entidade que já tem tudo que precisa para virar um recurso FHIR — mas ainda não virou. |
| **FHIR Bundle** | O pacote final de recursos FHIR gerados para uma admissão/paciente. |

---

## 3. O pipeline completo, do início ao fim

```text
texto clínico bruto
   │
   ▼
preprocess ──► anonymize ──► segment ──► categorize ──► normalize ──► concepts
   │                                                                     │
   │                                                                     ▼
   │                                                          assertion_detection  ✅ FUNCIONA
   │                                                                     │
   │                              ┌──────────────────────────────────────┘
   │                              ▼
   │                     consolidação de corpus            ⛔ NÃO EXISTE (Fase 1A)
   │                              │
   │                              ▼
   │                     revisão humana (HITL)              ⛔ NÃO EXISTE (Fase 2A)
   │                              │
   │                              ▼
   │                     SNOMED definitivo (pós-consolidação) 🚧 EXISTE POR CHUNK, NÃO POR ENTIDADE CONSOLIDADA
   │                              │
   │                              ▼
   │                     política de decisão FHIR           ⛔ NÃO EXISTE (Fase 3A/3B)
   │                              │
   │                              ▼
   │                     geração do Bundle FHIR             🔒 DESABILITADO DE PROPÓSITO (Fase 4A)
   │                              │
   │                              ▼
   └────────────────────►  validação FHIR + relatório       ⛔ NÃO EXISTE (Fase 4A)
                                  │
                                  ▼
                     ══════ SUCESSO DO PROJETO ══════
```

Legenda de status:

- ✅ **Funciona hoje** e é a base de tudo o que vem depois.
- 🚧 **Existe parcialmente**, mas precisa mudar de nível (de "por chunk" para "por entidade consolidada").
- ⛔ **Não existe ainda** — é o que este roadmap constrói.
- 🔒 **Existe, mas está desabilitado de propósito** — é uma trava de segurança, não um bug.

Este diagrama descreve o **Track A** (texto narrativo — ver seção 6.2). O **Track B**
(`Admission`/`Exam`/`Prescription`, já estruturados) entra direto na "política de decisão FHIR",
pulando `assertion_detection`, consolidação e HITL, porque o dado já vem sem ambiguidade —
detalhado na seção 6.2 e nas fases 1B-3B (seção 8).

---

## 4. O que já funciona hoje (a fundação)

A camada `assertion_detection` (`pipe/agent/clinical_context/`) já resolve o problema mais
arriscado de todos: **não deixar o sistema inventar ou "positivar" achados clínicos**. Ela roda
depois de `concepts` e antes de `snomed`, e faz isto, por entidade:

1. **Ancora tudo no texto.** Nenhuma entidade existe sem `source_span` (o trecho exato do texto
   que a originou). Isso está implementado em `build_entities_from_anchored_concepts`
   (`pipe/agent/clinical_context/assertion.py:296`).
2. **Detecta negação e contexto.** Um léxico de gatilhos clínicos em português
   (`sem`, `nega`, `não apresenta`, `afebril`, `indolor`...) marca `assertion_status`,
   `temporality`, `experiencer` e `certainty` — ver `apply_context_to_entities`
   (`assertion.py:827`).
3. **Separa achado de contexto.** Cabeçalhos de seção (`Aparelho Cardiovascular:`) e
   qualificadores (`ar ambiente`) recebem `semantic_role="section_header"` ou `"qualifier"` e são
   marcados para **nunca** virar um recurso clínico sozinhos (`_normalize_semantic_entity`,
   `assertion.py:180`).
4. **Bloqueia FHIR de propósito.** Toda entidade recebe um `fhir_mapping` com
   `resource_type=None` e `disabled=True`, vindo de `_fhir_mapping_for`
   (`assertion.py:650-657`). Essa é a trava central: **nada vira FHIR nesta camada, por design.**
5. **Mede o próprio comportamento.** `context_metrics` (`clinical_context/metrics.py`) já conta
   quantas entidades foram bloqueadas, quantas são cabeçalho, quantas são qualificador etc.

**Exemplo real do que já sai da pipeline hoje** (simplificado a partir de
`debug_states/assertion_detection.json`):

```json
{
  "original_text": "edema",
  "assertion_status": "absent",
  "cue_text": "sem",
  "semantic_role": "clinical_finding",
  "temporality": "current",
  "experiencer": "patient",
  "fhir_mapping": {
    "resource_type": null,
    "disabled": true,
    "reason": "FHIR mapping temporarily disabled at assertion_detection layer"
  }
}
```

Isso já é muito mais seguro do que uma extração plana de conceitos — mas ainda não é FHIR, e não
deveria virar FHIR neste ponto. É isso que a próxima seção explica.

---

## 5. Por que o FHIR não pode nascer direto daqui

Imagine três chunks da **mesma internação**, vindos de notas diferentes ao longo dos dias:

```text
dia 1:  "sem edema"
dia 3:  "evoluiu com edema em MMII"
dia 6:  "edema resolvido"
```

Cada chunk, isolado, está correto: dia 1 é `absent`, dia 3 é `present`, dia 6 é `resolved`. Mas se
a pipeline gerasse um recurso FHIR por chunk, o resultado seria **três `Observation` conflitantes
sobre o mesmo achado**, sem relação temporal entre elas — um FHIR sintaticamente válido, mas
clinicamente errado e inútil para quem for consultar o histórico do paciente.

**Regra central do projeto:**

```text
FHIR não nasce de chunk.
FHIR nasce de entidade consolidada no corpus, revisada, com contexto resolvido.
```

Por isso existem os três estágios entre `assertion_detection` e `fhir` descritos a seguir.

---

## 6. BRATECA no repositório: o que já está disponível hoje

Diferente do que a versão anterior deste roadmap assumia, **o BRATECA já está no repositório**,
em `data/brateca-brazilian-tertiary-care-dataset-a-clinical-information-dataset-for-the-portuguese-language-1.0/`.
Isso muda a ordem prática do plano: não é preciso esperar aprovação de acesso para começar a
ingestão — é preciso, sim, respeitar a licença e entender **exatamente o que este subconjunto
contém**, porque ele não é uniforme.

### 6.1 O que tem na pasta

| Arquivo | Linhas (sem header) | Tamanho | Conteúdo |
|---|---|---|---|
| `B1_Admission.csv` | 72.085 | 8,1 MB | 1 linha por internação: `Hospital_ID`, `Patient_ID`, `Admission_ID`, `Birth_Date`, `Admission_Date`, `Skin_Color`, `Sex`, `Weight`, `Height`, `Discharge_Date`, `Discharge_Motive` |
| `B1_ClinicalNote_demo.csv` | **9** | 4 KB | Texto livre de evolução/nota clínica — **amostra de demonstração**, não o corpus completo |
| `B1_Exam.csv` | 2.372.089 | 144 MB | Resultados de exames: `Exam_Name`, `Exam_Date`, `Value`, `Unit` |
| `B1_Prescription.csv` | 518.421 | 96 MB | Metadados de prescrição: scores de risco, flags (antibiótico, alta vigilância, controlado etc.) |
| `B1_PrescriptionItem.csv` | 5.737.708 | 1,4 GB | Item de prescrição: `Drug_Name`, `Dosage`, `Daily_Frequency`, `Administration_Route`, `Suspension_Date` etc. |

Dados cobrem **10 hospitais** (`H1`...`H10`) e ~72 mil internações. As datas já vêm deslocadas
para o futuro (ex.: internações em `2027`, `2030`, `2031`) — essa é a técnica de
de-identificação do próprio BRATECA (date-shifting), não um erro de dado.

### 6.2 O achado mais importante: texto livre é uma amostra, dado estruturado é o corpus inteiro

`B1_ClinicalNote_demo.csv` tem **apenas 9 linhas, todas da mesma internação**
(`Hospital_ID=H10`, `Patient_ID=1`, `Admission_ID=1`). Ou seja: hoje, na prática, existe **uma
única internação real com nota de texto livre** para rodar a pipeline de NLP
(`assertion_detection`) de ponta a ponta. As outras ~72 mil internações têm dado **estruturado**
(exame, prescrição, admissão), mas não têm texto narrativo disponível neste release.

Isso não é um problema do plano — é uma característica do dataset que muda a estratégia:

**Track A — dado narrativo (precisa de NLP completo).**
Roda `preprocess → … → assertion_detection → consolidação → HITL` sobre `B1_ClinicalNote_demo.csv`.
Hoje isso vale para 1 internação (9 fragmentos de nota). É pouco para gold set, mas é **real e
já testável agora** — dá para validar o `corpus_consolidator.py` (Estágio 1) contra uma internação
de verdade, não só fixture sintética.

**Track B — dado estruturado (não precisa de NLP nenhum).**
`B1_Admission.csv`, `B1_Exam.csv` e `B1_Prescription*.csv` já vêm com campo, valor, unidade e data
prontos. Isso significa que dá para gerar candidatos FHIR **sem passar pelo `assertion_detection`
de jeito nenhum**:

| Tabela BRATECA | Recurso FHIR direto | Precisa de NLP? |
|---|---|---|
| `B1_Admission` | `Patient` + `Encounter` | Não — mapeamento de coluna direto |
| `B1_Exam` (`Exam_Name`, `Value`, `Unit`, `Exam_Date`) | `Observation` (laboratorial) | Não — precisa só de linking `Exam_Name` → LOINC/SNOMED |
| `B1_PrescriptionItem` (`Drug_Name`, `Dosage`, `Suspension_Date`) | `MedicationStatement`/`MedicationRequest` | Não — `Suspension_Date` já indica status ativo/suspenso |
| `B1_ClinicalNote_demo` | `Observation`/`Condition` a partir de achado narrativo | **Sim** — precisa do pipeline completo |

Essa é uma via **muito mais rápida** para ter os primeiros recursos FHIR reais do projeto: o
plano (seção 8) prioriza o Track B (estruturado, em escala, sem risco de alucinação de NLP) antes
de depender de mais dados narrativos para o Track A.

### 6.3 Licença e obrigações (PhysioNet Credentialed Health Data License v1.5.0)

O `LICENSE.txt` dentro da pasta do BRATECA é explícito e vale para qualquer pessoa que rodar
este pipeline sobre esses dados:

- Não tentar identificar nenhum indivíduo ou instituição referenciada.
- Não compartilhar acesso aos dados com mais ninguém.
- Manter segurança física e eletrônica dos dados.
- Reportar a `PHI-report@physionet.org` qualquer informação que pareça permitir identificação.
- Usar os dados só para pesquisa científica lícita.

### 6.4 Risco de compliance encontrado no repositório (corrigir antes de ingerir em escala)

Duas verificações feitas neste levantamento, uma boa e uma que precisa de correção:

- ✅ **`data/` já está no `.gitignore`** (linha 20) — o CSV do BRATECA não é versionado. Certo,
  manter assim.
- ⚠️ **`debug_states/*.json` está versionado no git e não está no `.gitignore`.**
  `save_partial_state_to_file` (`workflow.py:129-145`) grava o estado inteiro do chunk — incluindo
  `raw`, `anon` e `normalized` — em `debug_states/{stage}.json` a cada execução. Se qualquer nota
  do BRATECA (mesmo a de demonstração) passar pela pipeline hoje, o texto da nota **é escrito num
  arquivo rastreado pelo git**. Isso viola o espírito da licença (item 3, "não compartilhar
  acesso") assim que o repositório for enviado a um remoto compartilhado.
  **Ação obrigatória antes da Fase 0 tocar em qualquer CSV do BRATECA:** adicionar
  `debug_states/` ao `.gitignore` e, se já houver histórico com dado de paciente, avaliar
  limpeza do histórico do git.

---

## 7. Os 5 estágios que faltam, um por um

### Estágio 1 — Consolidação de corpus

**O que faz:** junta as entidades de todos os chunks/notas de uma mesma internação
(`admission_id`) numa linha do tempo por entidade, resolvendo duplicidade e conflito.

- **Entra:** listas de `clinical_entities` de vários chunks/notas.
- **Sai:** uma lista de `consolidated_entities`, cada uma com histórico temporal e uma lista de
  `source_span`/`chunk_id`/`note_id` de onde ela veio (rastreabilidade total).
- **Exemplo do resultado**, usando o caso acima:

```json
{
  "entity": "edema (MMII)",
  "timeline": [
    { "date": "dia 1", "assertion_status": "absent",  "chunk_id": "note1_chunk3" },
    { "date": "dia 3", "assertion_status": "present", "chunk_id": "note2_chunk1" },
    { "date": "dia 6", "assertion_status": "resolved","chunk_id": "note3_chunk5" }
  ],
  "current_status": "resolved"
}
```
- **Status atual:** não existe. Módulo novo: `corpus_consolidator.py`.
- **Pode ser construído e testado já** com fixtures sintéticas e, em seguida, contra a única
  internação real disponível no BRATECA local (`B1_ClinicalNote_demo.csv`, seção 6.2) — o
  algoritmo de consolidação não depende da escala dos dados, só da qualidade dos casos de teste.

### Estágio 2 — Revisão humana (HITL)

**O que faz:** um humano confirma ou corrige o que o sistema decidiu, para os casos que
importam mais (conflitos, baixa confiança, diagnósticos prováveis, medicação ambígua).

- **Entra:** `consolidated_entities` + motivo da revisão (ex.: `assertion_conflict`).
- **Sai:** a mesma entidade, com `exportable_to_fhir` e `fhir_resource_type` definidos por humano.
- **O que o revisor vê e decide**, por campo (já especificado na metodologia, seção 5.2):
  `source_span`, `assertion_status`, `semantic_type`, `semantic_role`, `temporality`,
  `experiencer`, `exportable`, `fhir_candidate`.
- **Toda correção vira dado de treino** para o gold set (próxima seção).
- **Status atual:** não existe. Módulos novos: `hitl_queue.py`, `gold_exporter.py`.

### Estágio 3 — Linking terminológico final (SNOMED)

**O que faz:** hoje o nó `snomed` (`workflow.py:507-650`) já codifica cada entidade por chunk,
sem nunca deixar o código SNOMED alterar o `assertion_status` (isso já está correto e não muda).
O que falta é rodar esse mesmo linking **de novo, sobre a entidade já consolidada e aprovada**,
para garantir que o código SNOMED representa o estado final da linha do tempo, não o de um chunk
isolado que pode ter sido superado por um chunk mais recente.

- **Status atual:** existe por chunk (🚧), falta a segunda passada sobre entidade consolidada.

### Estágio 4 — Política de decisão FHIR

**O que faz:** decide, para cada entidade consolidada e aprovada, **se** e **qual** recurso FHIR
ela deve virar — sem ainda gerar o recurso. É uma tabela de decisão pura, sem efeitos colaterais.

| Entidade consolidada | Condição | Recurso FHIR | Exemplo |
|---|---|---|---|
| Achado presente | `semantic_role=clinical_finding`, `status=present` | `Observation` | dor, edema presente |
| Achado ausente | `status=absent` | `Observation` | sem edema, afebril |
| Diagnóstico confirmado | tipo `disorder`, confirmado no corpus | `Condition` | diarreia por C. difficile |
| Diagnóstico suspeito | `status=possible/probable` | `Condition` (status apropriado) | sugestivo de pneumonia |
| Medicação ativa | prescrição/nota indica uso atual | `MedicationStatement`/`MedicationRequest` | mantém vancomicina |
| Medicação suspensa | nota indica suspensão | `MedicationStatement` (status suspenso) | suspende aciclovir |
| Histórico familiar | achado de familiar | `FamilyMemberHistory` | mãe com diabetes |
| Cabeçalho de seção | `semantic_role=section_header` | **nenhum** | "Aparelho Pulmonar:" nunca vira recurso |
| Qualificador isolado | `semantic_role=qualifier` | **nenhum**, ou anexado a outro achado | "ar ambiente" não vira recurso sozinho |

- **Pré-requisito obrigatório** antes de qualquer linha desta tabela valer: `source_span`
  rastreável, `assertion_status` resolvido, `semantic_type`/`semantic_role` validados,
  não ser `section_header` nem `qualifier` isolado, não estar bloqueada, e ter revisão HITL ou
  confiança suficiente.
- **Status atual:** não existe. Módulo novo: `fhir_candidate_policy.py`. Também pode ser
  construído e testado antes do BRATECA chegar.

### Estágio 5 — Geração e validação do Bundle FHIR

**O que faz:** para cada `fhir_candidate` aprovado, gera o recurso FHIR real
(`Observation`, `Condition`, etc.), monta o `Bundle` da admissão, valida contra o schema oficial
e produz um relatório de erro para os casos que falharam.

- **Este é o ponto de chegada do projeto.** É aqui que `state["fhir_bundle"]`
  (declarado em `state.py:98`, hoje nunca preenchido por nenhum nó) finalmente ganha conteúdo.
- **Status atual:** não existe. Módulos novos: `fhir_bundle_builder.py`, `fhir_validator.py`.

---

## 8. Plano de ação em fases

> O BRATECA já está local (seção 6), então a ordem muda em relação à primeira versão deste
> roadmap: não há mais "esperar acesso externo". Em vez disso, o plano segue duas trilhas que
> podem correr em paralelo — **Track B (estruturado, 72 mil internações, sem NLP)** dá o primeiro
> FHIR real mais rápido; **Track A (narrativo, 1 internação demo, com NLP completo)** valida o
> caminho difícil (`assertion_detection` → consolidação → HITL) descrito nas seções 4-7.

### Fase 0 — Preparação e compliance (fazer antes de tocar em qualquer dado do BRATECA)
- **Corrigir o `.gitignore`:** adicionar `debug_states/` (hoje versionado — ver seção 6.4) antes
  de rodar a pipeline sobre qualquer nota do BRATECA, mesmo a de demonstração.
- Separar o grafo (`graph.py`) para permitir rodar `preprocess…assertion_detection` de forma
  independente de `snomed`/`fhir`, já que este último par precisará rodar **depois** da
  consolidação, não logo em seguida por chunk.
- Remover ou marcar como legado o mapeamento `FHIR_CATEGORY_TO_RESOURCE` em `constants.py` —
  conflita com a tabela de decisão do Estágio 4 e pode confundir a implementação.
- **Entregável:** `debug_states/` fora do git, grafo modular, sem mudança de comportamento visível.

### Track B — dado estruturado (Admission / Exam / Prescription), sem depender de NLP

### Fase 1B — `brateca_structured_ingest.py`
- Ler `B1_Admission.csv`, `B1_Exam.csv`, `B1_Prescription.csv`, `B1_PrescriptionItem.csv` com
  pandas/chunked read (o `PrescriptionItem` sozinho tem 1,4 GB — não carregar tudo em memória de
  uma vez).
- Mapear `Admission` → `Patient` + `Encounter`, `Exam` → `Observation`, `PrescriptionItem`
  (com `Suspension_Date`) → `MedicationStatement`/`MedicationRequest` com status ativo/suspenso.
- **Entregável:** os 72 mil registros de `B1_Admission` viram candidatos `Patient`/`Encounter`
  auditáveis, sem qualquer dependência do pipeline de NLP.

### Fase 2B — Linking terminológico do dado estruturado
- `Exam_Name` (texto livre curto, ex.: "Bilirrubina Direta") precisa de linking para
  LOINC/SNOMED antes de virar `Observation.code` — reaproveitar `search_snomed`/`postcoord_sn`
  já usados no nó `snomed` (`workflow.py:507-650`), mas sobre os nomes de exame, não sobre texto
  narrativo.
- `Drug_Name` precisa de linking equivalente para RxNorm/ANVISA ou ao menos um catálogo local.
- **Entregável:** tabela de-para `Exam_Name`/`Drug_Name` → código terminológico, versionada.

### Fase 3B — `fhir_candidate_policy.py` + `fhir_bundle_builder.py` aplicados ao estruturado
- Estes são os **mesmos módulos do Estágio 4/5** (seção 7), só que a entrada é uma linha
  estruturada já inequívoca, não uma entidade consolidada de texto — por isso não precisa de
  HITL para liberar, só validação de schema.
- **Entregável: primeiro `fhir_bundle` real do projeto**, construído a partir de dado estruturado
  do BRATECA, sem depender de nenhuma das fases de NLP abaixo.

### Track A — dado narrativo (a 1 internação com nota de texto livre), com NLP completo

### Fase 1A — Consolidação de corpus (`corpus_consolidator.py`)
- Implementar as regras de agrupamento/conflito/timeline da seção 6.4 da metodologia
  (`metodologia_periferias_ebers_brateca_fhir.md`).
- Testar primeiro com fixtures sintéticas de 2-3 notas com evolução temporal do mesmo achado, e
  depois contra o caso real disponível: `B1_ClinicalNote_demo.csv`
  (`H10`/paciente `1`/internação `1`, 9 fragmentos de nota).
- **Entregável:** função pura que recebe `list[chunk]` de uma admissão e devolve
  `consolidated_entities` com timeline e rastreabilidade, validada contra 1 internação real.

### Fase 2A — HITL (`hitl_queue.py`, `gold_exporter.py`)
- Fila de revisão + persistência (nova tabela `hitl_reviews`, seguindo o padrão dual
  Postgres/SQLite já usado em `persistence.py`).
- Endpoints em `webapp.py`: `GET /hitl/queue`, `POST /hitl/review`, `GET /hitl/gold-export`.
- Extensão simples da UI (`AssertionDashboard.tsx`) para aprovar/corrigir por entidade.
- **Entregável:** toda correção humana vira uma linha de gold set exportável em `.jsonl`. Com
  apenas 1 internação real disponível, o gold set inicial será pequeno — tratar isso como
  esperado, não como bloqueio: o valor da Fase 2A é validar o *mecanismo* de revisão, não atingir
  as 100-200 internações da metodologia (seção 5.1, etapa 6), que só virão se/quando houver mais
  acesso a texto narrativo do BRATECA (ou outra fonte de notas em português).

### Fase 3A — Política de decisão FHIR sobre entidade narrativa (`fhir_candidate_policy.py`)
- Mesmo módulo da Fase 3B, mas recebendo `consolidated_entities` do Track A em vez de linha
  estruturada — reforça que a política deve ser agnóstica à origem do dado.
- **Entregável:** `fhir_candidates` calculado também para achados de texto livre, com motivo de
  bloqueio quando aplicável.

### Fase 4A — Geração e validação (`fhir_bundle_builder.py`, `fhir_validator.py`)
- Gerar os recursos FHIR reais só para candidatos aprovados (estruturados ou narrativos).
- Validar contra schema oficial (ex.: biblioteca `fhir.resources`), com relatório de erro.
- Conectar isso a um novo ponto de entrada no grafo (`fhir_corpus`), sem alterar o nó `fhir`
  atual usado no fluxo interativo por chunk.
- **Entregável:** `state["fhir_bundle"]` populado de verdade, unificando Track A e Track B no
  mesmo Bundle por admissão.

### Métricas científicas (transversal, ativa a partir da Fase 2A)
- `evaluate_assertion_predictions()` já existe em `clinical_context/metrics.py:209`, mas nunca é
  chamada fora de teste unitário isolado. Assim que houver gold set real (Fase 2A), passar a
  rodá-la periodicamente contra as predições, preenchendo `entity_precision`, `entity_recall`,
  `entity_f1`, `assertion_accuracy` e `critical_error_rate` — hoje todos `null`.

---

## 9. Critério de sucesso do projeto

O projeto atinge seu objetivo quando o pipeline consegue transformar o exemplo da seção 5
("sem edema" → "evoluiu com edema em MMII" → "edema resolvido") num recurso FHIR único,
coerente e rastreável, por exemplo:

```json
{
  "resourceType": "Observation",
  "status": "final",
  "code": { "text": "Edema em membros inferiores" },
  "subject": { "reference": "Patient/deidentified_patient_id" },
  "encounter": { "reference": "Encounter/admission_123" },
  "effectivePeriod": { "start": "dia 3", "end": "dia 6" },
  "valueCodeableConcept": { "text": "Resolvido" },
  "note": [
    { "text": "Consolidado a partir de 3 registros: ausente (dia 1) → presente (dia 3) → resolvido (dia 6)" }
  ],
  "extension": [
    {
      "url": "https://ebers.health/fhir/StructureDefinition/source-trace",
      "valueString": "note1_chunk3, note2_chunk1, note3_chunk5"
    }
  ]
}
```

Ou seja: **um recurso, uma verdade clínica consolidada, rastreável até o texto original, validado
contra o schema FHIR**. Quando isso acontece de ponta a ponta — do texto bruto até este JSON,
passando por consolidação e HITL — o projeto entrega o que se propôs a entregar.

---

## 10. Guardrails (não negociáveis)

- Não alterar os nós anteriores a `assertion_detection`.
- Não reativar `fhir_mapping` dentro de `clinical_context/assertion.py` — a decisão de
  exportação vive exclusivamente em `fhir_candidate_policy.py`, sobre entidade consolidada.
- Nenhum `Bundle` FHIR nasce de chunk isolado, nunca.
- Toda decisão de consolidação, HITL e FHIR mantém `source_span`, `chunk_id`, `note_id` e
  `admission_id` — se não dá para rastrear até o texto, não vira FHIR.
- BRATECA é base para corpus, gold set e política de exportação — não é "só mais texto para
  testar".
- **`debug_states/` precisa entrar no `.gitignore` antes de qualquer BRATECA passar pela
  pipeline.** Hoje esses arquivos são versionados e `save_partial_state_to_file` grava texto de
  nota completo neles a cada execução — isso viola a licença do PhysioNet (item 3) assim que o
  repositório tiver um remoto compartilhado. `data/` já está corretamente ignorado; manter assim.
- Não tratar as 9 linhas de `B1_ClinicalNote_demo.csv` como um gold set representativo — é uma
  única internação, suficiente para validar mecanismo (Fase 1A/2A), insuficiente para medir
  qualidade científica (seção 9 da metodologia exige 100-200 internações revisadas).
