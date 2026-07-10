# Metodologia de Periferias Clínicas da Ebers e Próximos Passos com BRATECA, HITL e FHIR

> Documento de consolidação metodológica para a camada `assertion_detection` da Ebers.
>
> Estado atual: a camada de *assertion/context detection* identifica entidades clínicas ancoradas, negações, negações lexicalizadas, papéis semânticos e bloqueios de exportação. O FHIR foi temporariamente desabilitado nessa camada para evitar exportação prematura de contexto clínico ainda não consolidado.

---

## 1. Contexto: por que BRATECA entra agora

A BRATECA (*Brazilian Tertiary Care Dataset*) é um dataset clínico brasileiro em português, construído a partir de dados hospitalares reais de cuidado terciário. Ele é relevante para a Ebers porque permite sair de testes pontuais em frases isoladas e avançar para uma validação sobre corpus clínico longitudinal por admissão.

A ideia central para a Ebers deve ser:

```text
assertion_detection em chunks
→ consolidação por admissão/documento/paciente
→ revisão humana assistida (HITL)
→ gold set brasileiro
→ política de exportação
→ FHIR somente depois
```

BRATECA não deve ser usado apenas como “mais texto para testar”. Ele deve ser usado como base para consolidar um corpus clínico brasileiro realista, com notas clínicas, prescrições, exames e admissões.

---

# 2. Resumo da metodologia implementada para “periferias” clínicas

| Camada metodológica | Objetivo | O que foi implementado | Exemplo | Status atual |
|---|---|---|---|---|
| **1. Ancoragem textual da entidade** | Impedir que conceitos clínicos sejam criados sem evidência textual. | Cada entidade mantém `source_span`, `surface_span`, offsets e frase de evidência. | `edema` vem de `sem edema`, com `cue_span="sem"` e `target_span="edema"`. | Implementado |
| **2. Separação entre entidade e contexto** | Separar “o que foi mencionado” de “o que foi afirmado sobre isso”. | Entidades recebem `assertion_status`, `cue_id`, `cue_text`, `temporality`, `experiencer` e `certainty`. | `Sopros` é a entidade; `sem` é a periferia de negação. | Implementado |
| **3. Detecção de negação direta** | Identificar entidades negadas por cues como `sem`, `nega`, `não apresenta`. | Cues são registradas com `cue_span`, `target_span`, `rule_ids_applied` e confiança contextual. | `sem edema` → `edema` com `assertion_status="absent"`. | Implementado |
| **4. Negação lexicalizada** | Tratar palavras clínicas que já indicam ausência de algo. | Termos como `afebril` e `indolor` são tratados como `lexicalized_negation`. | `afebril` → `Fever` com `assertion_status="absent"`. | Implementado |
| **5. Derivação lexical rastreável** | Permitir que entidade normalizada difira do span, sem perder rastreabilidade. | `derivation_type`, `derivation_rule_id` e `surface_span` documentam a derivação. | `indolor` → `Pain absent`, com regra `lex_neg_indolor`. | Implementado |
| **6. Classificação de papéis semânticos** | Diferenciar achado clínico, seção, qualificador e contexto anatômico. | Foi criado `semantic_role`, com valores como `clinical_finding`, `section_header` e `qualifier`. | `Aparelho Cardiovascular` → `section_header`. | Implementado |
| **7. Correção de tipo semântico em exame físico** | Evitar classificar achados físicos como laboratório. | Alguns termos foram corrigidos para `physical_exam_finding`. | `eupneica` → `physical_exam_finding`. | Parcialmente implementado |
| **8. Qualificadores contextuais** | Evitar transformar contexto em entidade clínica independente. | `ar ambiente` foi classificado como `respiratory_support_context` e `semantic_role="qualifier"`. | `ar ambiente` não vira medicação. | Implementado |
| **9. Seções anatômicas como contexto** | Evitar que cabeçalhos anatômicos virem achados clínicos. | `Aparelho Cardiovascular`, `Aparelho Pulmonar`, `Abdomen` e `Extremidades` são `section_header`. | `Abdomen:` → contexto de seção, não Observation. | Implementado |
| **10. Bloqueio temporário de FHIR** | Impedir exportação FHIR antes da consolidação clínica. | `fhir_mapping` foi desabilitado na camada `assertion_detection`. | Todas as entidades têm `resource_type=null` e `disabled=true`. | Implementado |
| **11. Métricas operacionais de contexto** | Medir comportamento interno da camada. | Métricas como `fhir_disabled_count`, `section_header_count`, `qualifier_count` e `semantic_type_corrected_count`. | Execução com `fhir_disabled_count=16`. | Implementado |
| **12. Métricas científicas futuras** | Preparar avaliação contra gold set anotado. | Campos científicos foram previstos, mas ainda dependem de gold set: `entity_precision`, `entity_recall`, `entity_f1`, `assertion_accuracy`, `critical_error_rate`. | Métricas ficam `null` até haver corpus anotado. | Planejado |

---

# 3. Tabela por tipo de “periferia” clínica

| Periferia clínica | Pergunta que resolve | Campos usados | Exemplo atual | Resultado esperado |
|---|---|---|---|---|
| **Negação direta** | A entidade foi negada? | `cue_id`, `cue_text`, `cue_span`, `target_span`, `assertion_status` | `sem Sopros` | `Sopros = absent` |
| **Negação lexicalizada** | A própria palavra já indica ausência? | `derivation_type`, `derivation_rule_id`, `surface_span`, `assertion_status` | `afebril` | `Fever = absent` |
| **Contexto anatômico** | Esse termo é local, seção ou achado? | `semantic_type`, `semantic_role`, `blocking_reason` | `Aparelho Pulmonar` | `section_header`, não achado |
| **Qualificador contextual** | O termo modifica outro achado? | `semantic_role="qualifier"` | `ar ambiente` | contexto respiratório, não medicação |
| **Achado físico presente** | O exame descreve algo observado? | `semantic_type="physical_exam_finding"`, `assertion_status="present"` | `Ritmo Regular` | achado presente |
| **Achado físico ausente** | O exame nega um achado? | `cue_span`, `target_span`, `assertion_status="absent"` | `sem edema` | edema ausente |
| **Bloqueio de exportação** | A entidade ainda não deve virar FHIR? | `fhir_mapping.disabled`, `blocking_reason` | `section_header`, `qualifier` | não exportar |
| **Rastreabilidade** | Qual texto originou a entidade? | `source_span`, `surface_span`, `character_offsets`, `evidence_sentence` | `afebril`, `sem edema` | auditável |

---

# 4. Síntese metodológica

A metodologia implementada saiu de uma extração plana de conceitos para uma representação contextualizada:

```text
span textual
→ entidade clínica ancorada
→ detecção de cue/periferia
→ assertion_status
→ semantic_type
→ semantic_role
→ bloqueio/revisão quando necessário
→ FHIR desabilitado temporariamente
```

A virada principal foi separar três dimensões:

| Dimensão | Exemplo | Interpretação |
|---|---|---|
| **Entidade** | `edema` | conceito clínico |
| **Periferia/assertion** | `sem` | negação |
| **Papel semântico** | `clinical_finding` | achado clínico exportável no futuro |

Essa separação torna a Ebers mais auditável, testável e defensável academicamente.

---

# 5. Próximos passos usando BRATECA

## Visão geral

Na sua visão, os próximos passos passam por:

1. **BRATECA + HITL**
2. **Consolidação do texto inteiro / corpus**
3. **FHIR somente depois da consolidação**

Essa ordem está correta.

A Ebers não deve voltar a gerar FHIR diretamente a partir de um chunk isolado. O FHIR deve nascer de uma entidade consolidada no corpus, revisada ou validada por política, e com contexto resolvido.

```text
Chunk isolado
→ entidade contextualizada
→ consolidação no corpus
→ revisão HITL
→ entidade clínica canônica
→ decisão de recurso FHIR
→ geração FHIR
```

---

## 5.1 BRATECA + HITL

| Etapa | O que fazer | Por quê | Entregável |
|---|---|---|---|
| **1. Obter acesso adequado ao BRATECA** | Seguir fluxo de acesso do PhysioNet, treinamento exigido, DUA e revisão do contribuidor quando aplicável. | BRATECA é recurso de acesso controlado. | Acesso aprovado e ambiente local seguro. |
| **2. Criar ambiente restrito de processamento** | Processar BRATECA fora de ambientes públicos e sem logs com conteúdo sensível. | Mesmo deidentificado, deve ser tratado como dado clínico sensível. | Pasta/DB local restrito e política de logs. |
| **3. Ingerir tabelas principais** | Carregar Admission, Exam, Clinical Note, Prescription e Prescription Item. | A consolidação exige texto, exames, prescrições e contexto de admissão. | Camada `brateca_ingest`. |
| **4. Definir unidade de corpus** | Usar `admission_id` como unidade inicial. | BRATECA é naturalmente ligado por admissão. | `CorpusCase(admission_id=...)`. |
| **5. Rodar pipeline em notas clínicas** | Aplicar pipeline atual até `assertion_detection`, sem FHIR. | Testar periferias em texto clínico real. | Entidades por chunk. |
| **6. Criar fila HITL** | Revisores humanos validam spans, assertion, semantic_type, semantic_role e exportabilidade. | Transforma execução em gold set. | Interface/arquivo de revisão. |
| **7. Registrar correções humanas** | Toda correção vira exemplo anotado. | Alimenta métrica científica e melhora regras. | `gold_assertion_brateca.jsonl`. |
| **8. Medir desempenho** | Calcular precisão, recall, F1, assertion accuracy e critical error rate. | Sair de avaliação qualitativa para quantitativa. | Relatório de métricas. |

---

## 5.2 O que o HITL deve revisar

| Campo | Pergunta para o revisor | Exemplo | Decisão humana esperada |
|---|---|---|---|
| `source_span` | O trecho destacado realmente sustenta a entidade? | `sem edema` | Sim |
| `target_span` | O alvo da cue foi separado corretamente? | `edema` em `sem edema` | Sim |
| `normalized_entity` | A entidade normalizada está correta? | `Ritmo Regular` → `Regular heart rhythm` | Sim |
| `assertion_status` | A entidade está presente, ausente, possível, histórica etc.? | `sem sopros` | `absent` |
| `semantic_type` | O tipo clínico está correto? | `eupneica` | `physical_exam_finding` |
| `semantic_role` | É achado, seção, qualificador ou contexto? | `Aparelho Pulmonar` | `section_header` |
| `temporality` | O evento é atual, passado, resolvido ou planejado? | `Vanco VO 06/03 - atual` | `current/active` |
| `experiencer` | Refere-se ao paciente ou familiar? | `mãe com diabetes` | `family_member` |
| `exportable` | Pode virar FHIR depois? | `ar ambiente` | Não isoladamente |
| `fhir_candidate` | Se exportável, qual recurso FHIR provável? | `Diarreia por C. difficile` | `Condition` |

---

# 6. Consolidação do texto inteiro / corpus

## 6.1 Por que consolidar antes de FHIR

O erro mais perigoso seria gerar FHIR a partir de chunks isolados. Um chunk pode dizer:

```text
sem edema
```

Outro chunk posterior pode dizer:

```text
evoluiu com edema em MMII
```

Outro pode dizer:

```text
edema resolvido
```

FHIR precisa representar o estado consolidado, temporal e clinicamente coerente. Por isso, antes do FHIR, a Ebers precisa de uma camada de consolidação.

---

## 6.2 Unidade de consolidação recomendada

| Unidade | Uso | Recomendação |
|---|---|---|
| **Chunk** | Saída local da extração. | Não gerar FHIR final diretamente. |
| **Nota clínica** | Consolida achados dentro de uma evolução/registro. | Bom para avaliação intermediária. |
| **Admissão** | Consolida notas, exames e prescrições de uma internação. | Melhor unidade inicial com BRATECA. |
| **Paciente** | Consolida múltiplas admissões. | Mais complexo; deixar para fase posterior. |

Recomendação inicial:

```text
CorpusCase = uma admissão BRATECA
```

---

## 6.3 Modelo de objeto para corpus consolidado

```json
{
  "corpus_case_id": "admission_123",
  "source": "BRATECA",
  "patient_id": "deidentified_patient_id",
  "admission_id": "deidentified_admission_id",
  "notes": [],
  "exams": [],
  "prescriptions": [],
  "entities_by_chunk": [],
  "consolidated_entities": [],
  "hitl_reviews": [],
  "fhir_candidates": []
}
```

---

## 6.4 Regras de consolidação

| Problema | Exemplo | Regra de consolidação |
|---|---|---|
| Duplicidade | `febre`, `afebril`, `nega febre` | Agrupar por entidade canônica + tempo + seção. |
| Conflito | `sem edema` vs `edema presente` | Resolver por temporalidade, data da nota e seção. |
| Evolução temporal | `diarreia` → `melhora da diarreia` | Criar timeline da entidade. |
| Medicação ativa/suspensa | `Mantenho vanco` vs `Suspendo aciclovir` | Consolidar status terapêutico. |
| Diagnóstico vs sintoma | `Diarreia por C. difficile` vs `diarreia` | Diferenciar `Condition` de `Observation`. |
| Seção/cabeçalho | `Aparelho Pulmonar:` | Usar como contexto, não como entidade final. |
| Qualificador | `ar ambiente` | Anexar a achado respiratório, não exportar isolado. |
| Body site | `epigastro` | Anexar a dor/localização, não exportar isolado. |

---

# 7. Caminho para FHIR depois da consolidação

## 7.1 Política: FHIR só para entidades consolidadas

Antes de gerar FHIR, uma entidade precisa ter:

| Critério | Obrigatório? |
|---|---:|
| `source_span` rastreável | Sim |
| `assertion_status` resolvido | Sim |
| `semantic_type` validado | Sim |
| `semantic_role` validado | Sim |
| `temporality` resolvida | Sim |
| Não ser `section_header` | Sim |
| Não ser `qualifier` isolado | Sim |
| Não estar bloqueada | Sim |
| Ter revisão HITL ou confiança suficiente | Sim |
| Ter recurso FHIR candidato definido por política | Sim |

---

## 7.2 Tabela de decisão FHIR futura

| Entidade consolidada | Condição para exportar | Recurso FHIR provável | Observação |
|---|---|---|---|
| Sintoma/achado presente | `semantic_role=clinical_finding`, `assertion_status=present` | `Observation` | Ex.: dor, edema, sopro presente. |
| Sintoma/achado ausente | `assertion_status=absent` | `Observation` | Ex.: sem edema, afebril, sem sopros. |
| Diagnóstico confirmado | `semantic_type=disorder/condition`, confirmado no corpus | `Condition` | Ex.: diarreia por C. difficile. |
| Diagnóstico suspeito | `assertion_status=possible/probable` | `Condition` com status apropriado | Exige política específica. |
| Medicação ativa | prescrição ou nota indica uso atual | `MedicationStatement` ou `MedicationRequest` | Depende da fonte: nota vs prescrição. |
| Medicação suspensa | nota indica suspensão | `MedicationStatement` com status apropriado | Ex.: suspendo aciclovir. |
| Exame laboratorial | vem da tabela Exam ou nota com valor | `Observation` | Preferir tabela estruturada quando disponível. |
| Body site | usado como localização de achado | campo `bodySite` | Não exportar isolado. |
| Qualificador | modifica outro achado | componente/extensão/código complementar | Não exportar isolado. |
| Section header | organiza texto | nenhum | Nunca exportar como recurso clínico. |

---

## 7.3 Pipeline FHIR recomendado

```text
BRATECA tables
→ CorpusCase por admission_id
→ notes/exams/prescriptions timeline
→ pipeline por nota/chunk até assertion_detection
→ consolidated_entities
→ HITL review
→ terminology linking final
→ FHIR candidate policy
→ FHIR bundle
→ FHIR validation
→ error report
```

---

# 8. Arquitetura sugerida

## 8.1 Novos módulos

| Módulo | Responsabilidade |
|---|---|
| `brateca_ingest.py` | Ler e normalizar tabelas BRATECA. |
| `corpus_builder.py` | Agrupar notas, exames e prescrições por admissão. |
| `corpus_consolidator.py` | Consolidar entidades entre chunks/notas. |
| `hitl_queue.py` | Criar fila de revisão humana. |
| `gold_exporter.py` | Exportar correções HITL como gold set. |
| `fhir_candidate_policy.py` | Sugerir recurso FHIR depois da consolidação. |
| `fhir_bundle_builder.py` | Gerar Bundle FHIR somente quando liberado. |
| `fhir_validator.py` | Validar recursos e produzir relatório de erro. |

---

## 8.2 Estado novo recomendado

```json
{
  "corpus_case": {
    "source": "BRATECA",
    "admission_id": "...",
    "patient_id": "...",
    "notes": [],
    "exams": [],
    "prescriptions": [],
    "chunks": [],
    "clinical_entities": [],
    "consolidated_entities": [],
    "hitl_status": "pending|reviewed|approved",
    "fhir_candidates": [],
    "fhir_bundle": null
  }
}
```

---

# 9. HITL: critérios de revisão

## 9.1 O que deve ir para revisão humana

| Motivo | Exemplo | Prioridade |
|---|---|---|
| Conflito entre chunks | `sem edema` e depois `edema presente` | Alta |
| Entidade sem tipo claro | `Sinais vitais` | Média |
| Qualificador isolado | `ar ambiente` | Média |
| Diagnóstico provável | `sugestivo de pneumonia` | Alta |
| Medicação com status ambíguo | `vanco atual`, `suspendo aciclovir` | Alta |
| Entidade com SNOMED incerto | múltiplos candidatos | Alta |
| Exportação FHIR incerta | body site/qualifier/section | Alta |
| Baixa confiança | `context_confidence < threshold` | Média/Alta |
| Erro crítico potencial | negado como presente, presente como negado | Altíssima |

---

## 9.2 Decisão humana mínima

Cada item revisado deve gerar:

```json
{
  "entity_id": "...",
  "is_correct": true,
  "corrected_span": null,
  "corrected_entity": null,
  "corrected_assertion_status": null,
  "corrected_semantic_type": null,
  "corrected_semantic_role": null,
  "exportable_to_fhir": true,
  "fhir_resource_type": "Observation",
  "reviewer_id": "...",
  "reviewed_at": "..."
}
```

---

# 10. Métricas para validação com BRATECA

| Métrica | Definição | Quando calcular |
|---|---|---|
| `entity_precision` | Proporção de entidades extraídas que estão corretas. | Após gold set HITL. |
| `entity_recall` | Proporção de entidades do gold set recuperadas pelo sistema. | Após gold set HITL. |
| `entity_f1` | Média harmônica entre precisão e recall. | Após gold set HITL. |
| `assertion_accuracy` | Proporção de assertions corretas. | Após revisão. |
| `assertion_macro_f1` | F1 médio por classe de assertion. | Após gold set balanceado. |
| `semantic_type_accuracy` | Proporção de tipos semânticos corretos. | Após revisão. |
| `semantic_role_accuracy` | Proporção de papéis semânticos corretos. | Após revisão. |
| `critical_error_rate` | Taxa de erros clinicamente perigosos. | Relatório principal. |
| `fhir_candidate_accuracy` | Proporção de candidatos FHIR corretos. | Depois da política FHIR. |
| `hitl_correction_rate` | Percentual de entidades corrigidas por humano. | Durante curadoria. |

---

# 11. Roadmap recomendado

## Fase 1 — BRATECA + ingestão segura

- [ ] Obter acesso PhysioNet/BRATECA.
- [ ] Criar ambiente local restrito.
- [ ] Ingerir as cinco tabelas principais.
- [ ] Criar `CorpusCase` por admissão.
- [ ] Não gerar FHIR nesta fase.

## Fase 2 — Corpus inteiro

- [ ] Agrupar notas por admissão.
- [ ] Relacionar prescrições e exames.
- [ ] Rodar pipeline até `assertion_detection`.
- [ ] Criar `consolidated_entities`.
- [ ] Resolver duplicidade, conflito e temporalidade.
- [ ] Manter body site, seção e qualificador como contexto.

## Fase 3 — HITL

- [ ] Criar fila de revisão.
- [ ] Revisar 100–200 admissões inicialmente.
- [ ] Exportar gold set.
- [ ] Calcular métricas científicas.
- [ ] Corrigir regras com base em erros reais.

## Fase 4 — Política FHIR

- [ ] Definir tabela de decisão FHIR.
- [ ] Criar `fhir_candidates`, ainda sem gerar Bundle final.
- [ ] Validar candidatos com HITL.
- [ ] Medir `fhir_candidate_accuracy`.

## Fase 5 — Geração FHIR

- [ ] Gerar recursos FHIR somente para entidades aprovadas.
- [ ] Validar recursos com validador FHIR.
- [ ] Produzir relatório de erro.
- [ ] Revisar casos bloqueados.

---

# 12. Regra central

A regra central da próxima etapa deve ser:

```text
FHIR não nasce de chunk.
FHIR nasce de entidade consolidada no corpus.
```

E a regra metodológica complementar:

```text
BRATECA não é apenas base de teste.
BRATECA é a base para criar corpus, gold set e política HITL de exportação.
```

---

# 13. Próximo prompt de implementação recomendado

```text
Implemente uma camada inicial de consolidação de corpus usando BRATECA como referência metodológica.

Não gere FHIR ainda.

Objetivo:
1. Criar um modelo CorpusCase agrupado por admission_id.
2. Reunir notas clínicas, exames e prescrições em uma unidade longitudinal.
3. Rodar ou receber a saída da pipeline até assertion_detection.
4. Consolidar entidades entre chunks/notas.
5. Marcar conflitos, duplicidades, qualificadores, section_headers e body_sites.
6. Criar uma fila HITL para revisão.
7. Exportar revisões humanas como gold set.
8. Preparar fhir_candidates, mas sem gerar recursos FHIR reais.

Restrições:
- Não mexer nos nodos anteriores a assertion_detection.
- Não reativar fhir_mapping na assertion_detection.
- Não gerar Bundle FHIR.
- Toda decisão deve manter rastreabilidade para source_span, chunk_id, note_id e admission_id.

Critérios de aceite:
- CorpusCase por admission_id.
- Entidades consolidadas por admissão.
- Conflitos detectados.
- Revisão HITL serializável.
- Gold set exportável.
- FHIR apenas como candidato, sem recurso final.
```

---

# 14. Referências

- BRATECA PhysioNet: https://physionet.org/content/brateca/
- BRATECA v1.0: https://physionet.org/content/brateca/1.0/
- BRATECA v1.1: https://physionet.org/content/brateca/1.1/
- GitHub BRATECA: https://github.com/noharm-ai/brateca
