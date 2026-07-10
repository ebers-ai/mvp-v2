# Métricas da Ebers — Assertion Detection e Contexto Clínico

Este documento separa as métricas da Ebers em duas categorias:

1. **Métricas de engenharia/operacionais**: usadas para monitorar execução, bloqueios, revisão humana, falhas técnicas e qualidade operacional da pipeline.
2. **Métricas científicas/acadêmicas**: usadas para avaliar desempenho contra um gold set anotado, comparar abordagens e sustentar validação acadêmica.

A separação é importante porque uma métrica operacional pode indicar que a pipeline está funcionando, mas não prova desempenho científico. Para validação acadêmica, é necessário comparar a saída da Ebers com uma base anotada manualmente.

---

## 1. Métricas de Engenharia / Operacionais

| Métrica | Definição | Como calcular | Interpretação | Uso principal |
|---|---|---|---|---|
| `total_entities` | Número total de entidades clínicas finais produzidas pela execução. | Contar todas as entidades em `clinical_entities`. | Mede o volume de entidades extraídas por documento/execução. | Monitorar produção geral da pipeline. |
| `entities_with_span` | Número de entidades clínicas com `source_span`, `character_offsets` ou `span_group` rastreável. | Contar entidades que possuem evidência textual válida. | Deve ser igual a `total_entities` em entidades finais. | Garantir o P0: sem span, sem entidade final. |
| `entities_without_span` | Número de entidades finais sem evidência textual rastreável. | `total_entities - entities_with_span`. | Deve ser sempre `0`. Qualquer valor acima disso indica erro crítico. | Detectar expansão semântica indevida ou falha de ancoragem. |
| `reviewed_entities` | Número de entidades marcadas com `requires_human_review=true`. | Contar entidades que exigem revisão humana. | Mostra quanto da saída não pode seguir automaticamente. | Monitorar carga de revisão humana. |
| `review_rate` | Proporção de entidades enviadas para revisão humana. | `reviewed_entities / total_entities`. | Taxa alta pode indicar regras rígidas demais ou baixa confiança do pipeline. Taxa muito baixa pode indicar excesso de automação arriscada. | Balancear segurança e automação. |
| `fhir_blocked_count` | Número de entidades bloqueadas para exportação FHIR automática. | Contar entidades com `blocking_reason` ou flag equivalente de bloqueio FHIR. | Mostra quantos achados não puderam ser exportados com segurança. | Controlar segurança na interoperabilidade. |
| `missing_snomed_candidate` | Número de entidades sem candidato SNOMED aceitável. | Contar entidades sem `selected_snomed` ou com `review_reason=missing_snomed_candidate`. | Pode indicar lacuna no linker SNOMED, normalização fraca ou entidade fora do vocabulário esperado. | Melhorar cobertura terminológica. |
| `assertion_conflicts` | Número de entidades com conflito entre regras, modelo, LLM validator ou pós-processamento. | Contar entidades com `review_reason` relacionado a conflito de assertion. | Mede instabilidade na classificação contextual. | Identificar pontos ambíguos da camada ConText-like. |
| `scope_errors_detected` | Número de erros de escopo detectados internamente pela pipeline. | Contar casos marcados como `scope_error`, `ambiguous_scope` ou equivalente. | Mostra onde a cue pode ter afetado entidade errada ou ultrapassado limite de escopo. | Depurar regras de escopo. |
| `low_confidence_entities` | Número de entidades abaixo do limiar mínimo de confiança contextual ou terminológica. | Contar entidades com `context_confidence` ou `linking_confidence` abaixo do threshold definido. | Taxa alta pode indicar texto difícil, cue ambígua ou linker fraco. | Acionar revisão humana e calibrar thresholds. |
| `semantic_expansion_rejections` | Número de conceitos rejeitados por não terem span textual correspondente. | Contar itens rejeitados em `concepts_audit` com motivo como `source_span_not_found` ou `semantic_expansion_without_span`. | Mede o quanto o sistema bloqueou possíveis alucinações ou inferências indevidas. | Avaliar impacto do P0. |
| `llm_validator_calls` | Número de vezes em que o validador LLM opcional foi acionado. | Contar chamadas ao validator, quando habilitado. | Ajuda a medir dependência de LLM para casos ambíguos. | Controlar custo, latência e risco. |
| `llm_validator_override_rate` | Proporção de casos em que o LLM validator alterou a decisão determinística. | `llm_overrides / llm_validator_calls`. | Taxa alta pode indicar regras determinísticas insuficientes ou LLM agressivo demais. | Auditar uso do LLM como validador. |
| `processing_errors` | Número de erros técnicos durante a execução. | Contar erros capturados em `status`, `error`, logs ou metadata. | Mede estabilidade operacional da pipeline. | Observabilidade e confiabilidade. |
| `processing_time_ms` | Tempo total de processamento da pipeline ou da etapa de assertion detection. | Medir tempo em milissegundos por documento/chunk/etapa. | Permite acompanhar custo computacional e gargalos. | Performance e escalabilidade. |

---

## 2. Métricas Científicas / Acadêmicas

Estas métricas exigem comparação contra um **gold set anotado manualmente**, contendo pelo menos:

- texto clínico;
- spans esperados;
- tipo da entidade;
- `assertion_status` esperado;
- temporalidade esperada;
- experienciador esperado;
- SNOMED esperado, quando aplicável.

| Métrica | Definição | Como calcular | Interpretação | Uso acadêmico |
|---|---|---|---|---|
| `entity_precision` | Proporção de entidades extraídas que estão corretas em relação ao gold set. | `TP_entities / (TP_entities + FP_entities)`. | Alta precisão significa que a Ebers gera poucas entidades indevidas. | Avaliar segurança da extração de entidades. |
| `entity_recall` | Proporção de entidades do gold set que foram encontradas pela Ebers. | `TP_entities / (TP_entities + FN_entities)`. | Alto recall significa que a Ebers perde poucas entidades relevantes. | Avaliar cobertura da extração. |
| `entity_f1` | Média harmônica entre precisão e recall de entidade. | `2 * precision * recall / (precision + recall)`. | Resume equilíbrio entre extrair demais e extrair de menos. | Comparar métodos de NER/entity extraction. |
| `span_exact_match_rate` | Proporção de entidades cujo span bate exatamente com o span anotado no gold set. | `exact_span_matches / gold_entities`. | Métrica rígida; penaliza offsets ou limites incorretos. | Avaliar ancoragem textual. |
| `span_partial_match_rate` | Proporção de entidades cujo span sobrepõe parcialmente o span esperado. | `partial_span_matches / gold_entities`. | Mais tolerante que exact match; útil em entidades compostas. | Avaliar aproximação de span em texto clínico real. |
| `assertion_accuracy` | Proporção de entidades corretamente classificadas quanto ao `assertion_status`. | `correct_assertions / matched_entities`. | Mede se a Ebers acertou status como present, absent, possible etc. | Avaliar assertion/context detection. |
| `assertion_macro_f1` | F1 médio entre as classes de assertion, dando o mesmo peso para cada classe. | Média do F1 por classe. | Evita que classes frequentes, como `present`, escondam erro em classes raras. | Comparar desempenho global de assertion detection. |
| `assertion_f1_present` | F1 específico para entidades presentes. | F1 considerando `present` como classe alvo. | Mede capacidade de reconhecer afirmações positivas. | Avaliar classe majoritária e controle de falso negativo. |
| `assertion_f1_absent` | F1 específico para entidades negadas/ausentes. | F1 considerando `absent` como classe alvo. | Métrica crítica: erro aqui pode transformar ausência em presença. | Avaliar segurança clínica em negação. |
| `assertion_f1_possible` | F1 específico para hipóteses/incerteza. | F1 considerando `possible` como classe alvo. | Mede reconhecimento de incerteza, como `não descarta pneumonia`. | Avaliar speculation/uncertainty detection. |
| `assertion_f1_historical` | F1 específico para condições históricas/passadas. | F1 considerando `historical` como classe alvo. | Mede distinção entre condição atual e pregressa. | Avaliar temporalidade clínica. |
| `assertion_f1_family` | F1 específico para histórico familiar/experienciador não paciente. | F1 considerando `family` ou experienciador familiar como classe alvo. | Mede se a doença foi atribuída corretamente ao familiar, não ao paciente. | Avaliar experiencer detection. |
| `assertion_f1_resolved` | F1 específico para condições resolvidas. | F1 considerando `resolved` como classe alvo. | Mede reconhecimento de resolução clínica. | Avaliar temporalidade e status clínico. |
| `assertion_f1_refuted` | F1 específico para diagnósticos refutados/descartados. | F1 considerando `refuted` como classe alvo. | Mede distinção entre diagnóstico descartado e diagnóstico presente. | Avaliar segurança em diagnóstico. |
| `temporality_accuracy` | Proporção de entidades com temporalidade correta. | `correct_temporality / matched_entities`. | Mede se a entidade é atual, passada, futura ou resolvida. | Avaliar dimensão temporal. |
| `experiencer_accuracy` | Proporção de entidades com experienciador correto. | `correct_experiencer / matched_entities`. | Mede se a condição pertence ao paciente, mãe, pai, familiar etc. | Avaliar atribuição correta do sujeito clínico. |
| `scope_error_rate_against_gold` | Proporção de entidades cujo erro ocorreu por aplicação incorreta de escopo. | `scope_errors / matched_entities` ou por cue anotada. | Mede se cues como `nega`, `sem`, `exceto`, `mas` afetaram entidade errada. | Avaliar regras ConText-like. |
| `negation_scope_f1` | F1 da detecção do escopo de negação, quando o gold set tiver escopos anotados. | Comparar intervalo de escopo previsto com escopo anotado. | Mede qualidade da resolução de escopo, não apenas status final. | Avaliar robustez linguística. |
| `hallucination_rate` | Proporção de entidades finais sem correspondência no gold set ou sem evidência textual válida. | `hallucinated_entities / predicted_entities`. | Deve tender a 0. Alta taxa indica expansão semântica ou inferência indevida. | Avaliar bloqueio de alucinações. |
| `critical_error_rate` | Proporção de erros clinicamente críticos. | `critical_errors / evaluated_entities`. | Mede erros de alto risco, não apenas erro médio. | Avaliar segurança clínica. |
| `negated_as_present_rate` | Taxa de entidades negadas classificadas como presentes. | `negated_predicted_present / gold_negated_entities`. | Erro crítico: transforma ausência em presença. | Medir risco clínico de falso positivo. |
| `present_as_negated_rate` | Taxa de entidades presentes classificadas como negadas. | `present_predicted_negated / gold_present_entities`. | Erro crítico: apaga achado real. | Medir risco clínico de falso negativo contextual. |
| `family_as_patient_rate` | Taxa de condições familiares atribuídas incorretamente ao paciente. | `family_predicted_patient / gold_family_entities`. | Erro crítico em histórico familiar. | Avaliar experienciador. |
| `snomed_accuracy` | Proporção de entidades cujo SNOMED selecionado corresponde ao esperado no gold set. | `correct_snomed / entities_with_gold_snomed`. | Mede qualidade do entity linking terminológico. | Avaliar mapeamento SNOMED CT. |
| `fhir_mapping_accuracy` | Proporção de entidades mapeadas para o recurso FHIR correto. | `correct_fhir_resource / entities_with_gold_fhir`. | Mede se a entidade virou Observation, Condition, FamilyMemberHistory etc. corretamente. | Avaliar interoperabilidade. |
| `inter_annotator_agreement` | Grau de concordância entre anotadores humanos do gold set. | Cohen’s Kappa, Fleiss’ Kappa ou Krippendorff’s Alpha. | Mede confiabilidade do próprio gold set. | Validar qualidade da anotação acadêmica. |
| `baseline_delta_f1` | Diferença de F1 entre a Ebers e um baseline. | `F1_Ebers - F1_baseline`. | Mostra ganho real da metodologia proposta. | Demonstrar contribuição científica. |

---

## 3. Erros Críticos Mínimos

A métrica `critical_error_rate` deve considerar, no mínimo, os seguintes eventos:

| Erro crítico | Exemplo | Por que é grave |
|---|---|---|
| Entidade negada classificada como presente | `Nega vômitos` → `Vomiting = present` | Cria achado clínico falso. |
| Entidade presente classificada como negada | `Queixa de dor abdominal` → `Abdominal pain = absent` | Apaga achado relevante. |
| Diagnóstico refutado classificado como confirmado | `Pneumonia descartada` → `Condition confirmed` | Pode induzir diagnóstico inexistente. |
| Hipótese classificada como certeza | `Não descarta pneumonia` → `Pneumonia confirmed` | Remove incerteza clínica. |
| Histórico familiar atribuído ao paciente | `Mãe com diabetes` → `Patient has diabetes` | Erro de experienciador. |
| Entidade sem span vira entidade final | `Vômitos` → também gera `Nausea` | Expansão semântica indevida. |
| Negação simples vira Condition positiva | `Nega febre` → `Condition: Fever` | Erro de representação clínica/FHIR. |

---

## 4. Recomendação de uso

Para desenvolvimento diário, acompanhar principalmente:

- `entities_without_span`
- `semantic_expansion_rejections`
- `review_rate`
- `fhir_blocked_count`
- `missing_snomed_candidate`
- `processing_errors`

Para validação acadêmica, priorizar:

- `entity_precision`
- `entity_recall`
- `entity_f1`
- `assertion_macro_f1`
- `assertion_f1_absent`
- `assertion_f1_possible`
- `scope_error_rate_against_gold`
- `hallucination_rate`
- `critical_error_rate`
- `baseline_delta_f1`


---

## 5. To-do List Acadêmica

Esta lista organiza os próximos marcos para transformar a implementação atual da Ebers em uma avaliação acadêmica defensável. A prioridade não é adicionar mais regras ao léxico imediatamente, mas criar evidência experimental sobre desempenho, segurança e limites do método.

| Prioridade | Tarefa | Objetivo | Entregável esperado | Métricas relacionadas | Critério de conclusão |
|---|---|---|---|---|---|
| P0 | Consolidar o gold set anotado | Criar uma base de referência para avaliar extração de entidades, assertion, escopo, temporalidade e experienciador. | Gold set com 200 a 500 frases clínicas brasileiras anotadas manualmente. | `entity_precision`, `entity_recall`, `entity_f1`, `assertion_macro_f1`, `temporality_accuracy`, `experiencer_accuracy`. | Gold set versionado, revisável e carregável por testes automatizados. |
| P0 | Definir guia de anotação | Garantir consistência entre anotadores e reduzir ambiguidade no gold set. | Documento com regras de anotação para span, entidade, assertion_status, temporality, experiencer, scope e SNOMED esperado. | `inter_annotator_agreement`. | Guia permite que dois anotadores classifiquem os mesmos exemplos com critérios claros. |
| P0 | Medir concordância entre anotadores | Validar a qualidade da base anotada antes de usá-la como referência científica. | Cálculo de Cohen’s Kappa, Fleiss’ Kappa ou Krippendorff’s Alpha. | `inter_annotator_agreement`. | Concordância aceitável documentada; divergências revisadas e resolvidas. |
| P0 | Implementar avaliação contra gold set | Comparar automaticamente a saída da Ebers com a anotação humana. | Script ou módulo de avaliação reproduzível. | `entity_f1`, `assertion_accuracy`, `assertion_macro_f1`, `scope_error_rate_against_gold`, `hallucination_rate`, `critical_error_rate`. | Avaliação roda localmente e gera relatório de métricas por classe. |
| P0 | Separar avaliação por classe de assertion | Evitar que a classe `present` esconda erros em classes mais raras e críticas. | Relatório com F1 por classe: present, absent, possible, historical, family, resolved, refuted. | `assertion_f1_present`, `assertion_f1_absent`, `assertion_f1_possible`, `assertion_f1_historical`, `assertion_f1_family`, `assertion_f1_resolved`, `assertion_f1_refuted`. | Relatório mostra desempenho por classe e macro-F1. |
| P0 | Medir erros críticos | Medir risco clínico, não apenas desempenho médio. | Módulo que calcula erros críticos mínimos. | `critical_error_rate`, `negated_as_present_rate`, `present_as_negated_rate`, `family_as_patient_rate`. | Todos os erros críticos são contados e apresentados separadamente. |
| P1 | Criar baselines comparativos | Demonstrar contribuição real da metodologia da Ebers. | Experimentos comparando pipeline antiga, P0 apenas, NegEx-like simples, P1 ConText-like, LLM direto e P1 + LLM validator. | `baseline_delta_f1`, `assertion_macro_f1`, `critical_error_rate`, `hallucination_rate`. | Relatório mostra ganhos e perdas de cada abordagem. |
| P1 | Avaliar P0 separadamente | Medir o impacto do bloqueio de expansão semântica indevida. | Experimento antes/depois do `concept_guard`. | `hallucination_rate`, `semantic_expansion_rejections`, `entities_without_span`. | Redução mensurável de entidades sem span e conceitos alucinados. |
| P1 | Avaliar escopo multi-label | Testar frases com múltiplos status na mesma sentença. | Subconjunto do gold set com frases como: `Nega febre e vômitos, mas refere dor abdominal e possível diarreia.` | `scope_error_rate_against_gold`, `negation_scope_f1`, `assertion_macro_f1`. | Erros de escopo são medidos contra anotação humana, não apenas logs internos. |
| P1 | Melhorar sentence splitting e tokenização clínica | Reduzir erros em abreviações, pontuação clínica e frases telegráficas. | Tokenizador/sentence splitter clínico ou camada de normalização específica. | `span_exact_match_rate`, `span_partial_match_rate`, `scope_error_rate_against_gold`. | Casos como `s/ febre`, `nega febre/vômitos`, `dor abd. + náuseas`, `HDA:`, `HD:` e `CD:` são cobertos por testes. |
| P1 | Formalizar política de entidades lexicalizadas | Garantir que casos como `afebril` sejam tratados como derivados lexicalizados, não como entidades inventadas. | Documentação e testes para `derivation_type`, `surface_span`, `normalized_entity` e `derivation_rule_id`. | `entities_with_span`, `entities_without_span`, `hallucination_rate`. | `afebril -> febre absent` é rastreável por span e regra; `assintomático` não expande para sintomas específicos. |
| P1 | Validar política FHIR por contexto | Garantir que o recurso FHIR seja consequência de entidade + assertion/context. | Conjunto de testes e avaliação para Observation, Condition e FamilyMemberHistory. | `fhir_mapping_accuracy`, `critical_error_rate`, `fhir_blocked_count`. | Negação simples não vira Condition positiva; histórico familiar vira FamilyMemberHistory; diagnóstico confirmado/refutado usa verificationStatus correto. |
| P1 | Avaliar SNOMED linking separadamente | Medir se a codificação terminológica está correta sem confundir com erro de assertion. | Relatório de acurácia SNOMED em entidades com gold SNOMED esperado. | `snomed_accuracy`, `missing_snomed_candidate`. | Erros de SNOMED são separados de erros de entidade e assertion. |
| P1 | Calibrar gate de revisão humana | Medir se o sistema envia os casos certos para revisão humana. | Relatório de revisão humana por tipo de entidade, assertion e motivo. | `review_rate`, `critical_error_rate`, `low_confidence_entities`, `fhir_blocked_count`. | Casos críticos de baixa confiança são bloqueados; taxa de revisão não é excessiva nem arriscadamente baixa. |
| P2 | Adicionar LLM validator controlado | Usar LLM como validador em casos ambíguos sem substituir a camada determinística. | Validador configurável, desabilitado por padrão, com logs de quando altera ou confirma decisão. | `llm_validator_calls`, `llm_validator_override_rate`, `assertion_macro_f1`, `critical_error_rate`. | LLM só é chamado em baixa confiança, pseudo-cue, conflito, frase longa, escopo ambíguo ou candidatos SNOMED próximos. |
| P2 | Comparar LLM direto vs. pipeline híbrida | Avaliar se LLM sozinho aumenta alucinação ou melhora recall/assertion. | Experimento controlado com prompts fixos e mesma base gold. | `entity_f1`, `assertion_macro_f1`, `hallucination_rate`, `critical_error_rate`, `baseline_delta_f1`. | Resultado mostra se a abordagem híbrida é mais segura que LLM direto. |
| P2 | Investigar dependency parsing | Melhorar casos onde a negação afeta o alvo errado. | Protótipo ou estudo para frases como `Não houve piora da dor`, `Sem controle adequado da glicemia`, `Sem sinais indiretos de fratura`. | `scope_error_rate_against_gold`, `negation_scope_f1`, `assertion_f1_absent`. | Evidência de ganho ou decisão documentada de manter regra ConText-like. |
| P2 | Avaliar por especialidade/seção clínica | Medir se o desempenho muda entre HDA, exame físico, antecedentes, conduta, laudos etc. | Relatório estratificado por seção clínica ou tipo documental. | `assertion_macro_f1`, `scope_error_rate_against_gold`, `review_rate`, `critical_error_rate`. | O desempenho é apresentado por seção e não apenas como média global. |
| P3 | Preparar relatório acadêmico reproduzível | Transformar os experimentos em material defensável para mestrado. | Notebook/script + relatório com metodologia, baselines, resultados, limitações e ameaças à validade. | Todas as métricas científicas principais. | Outra pessoa consegue reproduzir os resultados com os mesmos dados e comandos. |

### Ordem recomendada dos próximos marcos

1. Finalizar guia de anotação.
2. Criar gold set inicial com 200 frases.
3. Medir concordância entre anotadores.
4. Implementar avaliação automática contra gold set.
5. Rodar baselines comparativos.
6. Calcular erros críticos e métricas por classe.
7. Melhorar tokenização/sentence splitting onde os erros forem mais frequentes.
8. Avaliar LLM validator apenas depois da baseline determinística estar medida.
9. Preparar relatório acadêmico reproduzível.

### Observação metodológica

A implementação atual da Ebers já possui valor de engenharia, mas a validação acadêmica depende de avaliação contra referência humana. Testes unitários e e2e mockados protegem contra regressões, mas não substituem métricas científicas em um gold set anotado.
