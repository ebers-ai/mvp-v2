# Backlog - Diagnostico do Problema

Fonte: `docs/deep-research-result.md`.

## Objetivo

Resolver a falha em que o pipeline transforma entidades negadas, hipoteticas, historicas ou de outro experienciador em conceitos positivos antes de SNOMED/FHIR. A solucao deve garantir que toda entidade clinica tenha span textual, evidencia, status de assertion e contexto antes de qualquer codificacao terminologica.

## Diagnostico resumido

O pipeline atual extrai `concepts_text` como lista plana e envia esses conceitos para SNOMED. Isso causa dois erros criticos: positivacao de achados negados, como `NEGA VOMITOS`, e expansao semantica indevida, como gerar `Nausea` sem span no texto. A correcao e inserir uma camada de entidade clinica contextualizada entre normalizacao/conceitos e SNOMED/FHIR.

Fluxo-alvo:

```text
preprocess -> anonymize -> segment -> categorize -> normalize
-> entity_extraction -> assertion_detection -> snomed -> structure -> fhir
```

## Backlog priorizado

### P0 - Contrato de entidade clinica contextualizada

Criar em cada chunk o campo `clinical_entities`, preservando `concepts_text` apenas como compatibilidade temporaria. O contrato deve cobrir explicitamente todos os campos previstos no schema minimo de `docs/deep-research-result.md`.

Campos obrigatorios por chunk:

- `chunk_id`: identificador estavel do chunk, mesmo que inicialmente espelhe `id`.
- `raw`: texto bruto de origem.
- `anon`: texto anonimo do chunk.
- `normalized`: texto normalizado usado para extracao.
- `clinical_category`: categoria clinica usada para decidir processamento.
- `clinical_entities`: lista de entidades clinicas contextualizadas.
- `status`: `ok`, `warning` ou `error`, ou status operacional equivalente mapeavel para esses valores.
- `error`: erro do chunk, ou `null`.

Campos obrigatorios por entidade:

- `entity_id`: identificador estavel da entidade dentro do chunk.
- `original_text`: span literal como aparece no texto-fonte usado.
- `normalized_text`: forma normalizada do mesmo span, sem criar entidade nova.
- `semantic_type`: `finding`, `symptom`, `disorder`, `procedure`, `medication`, `lab`, `body_site` ou `other`.
- `assertion_status`: `present`, `absent`, `possible`, `conditional`, `planned`, `historical`, `resolved`, `family_history`, `associated_with_someone_else`, `refuted` ou `unknown`.
- `assertion_scope.text`, `assertion_scope.start`, `assertion_scope.end`.
- `negation_cue.text`, `negation_cue.start`, `negation_cue.end`; usar `null`/sentinela quando nao houver cue.
- `temporality`: `current`, `past`, `future`, `historical`, `resolved` ou `unknown`.
- `experiencer`: `patient`, `family_member`, `caregiver`, `other` ou `unknown`.
- `certainty`: `certain`, `probable`, `possible`, `hypothetical` ou `unknown`.
- `onset_date`: data ISO `YYYY-MM-DD` ou `null`.
- `evidence_sentence`
- `character_offsets.start`, `character_offsets.end`.
- `snomed_candidates[]`: cada candidato contem `code`, `display`, `match_type` (`exact`, `normalized` ou `approximate`) e `score`.
- `selected_snomed.code`, `selected_snomed.display`; permitir `null` quando nao houver selecao segura.
- `fhir_mapping.resource_type`: `Observation`, `Condition`, `FamilyMemberHistory` ou `null`.
- `fhir_mapping.status_hint` e `fhir_mapping.verification_hint`.
- `confidence`: numero calibrado entre `0.0` e `1.0`.
- `requires_human_review`: booleano.

Critérios de aceite:

- Uma validacao automatizada compara a estrutura emitida com o contrato acima.
- Toda entidade retornada possui span ancorado em `normalized` ou `anon`.
- `character_offsets` e os offsets de `assertion_scope`/`negation_cue` apontam para trechos existentes no texto usado como evidencia.
- Nenhum conceito sem span textual entra em `clinical_entities`.
- `NEGA VOMITOS` gera uma entidade `VOMITOS` com `assertion_status=absent`.
- `QUEIXA DE DOR ABDOMINAL...ESTUFAMENTO` gera entidades presentes para dor abdominal e estufamento.
- `Nausea` nao aparece se nao houver span equivalente no texto.
- O estado persistido continua legivel pelos endpoints existentes.

### P0 - Etapa de assertion detection antes de SNOMED

Adicionar um no explicito de `assertion_detection` imediatamente antes de `snomed`. Como implantacao incremental, o `structure` atual pode preencher `clinical_entities` antes de `snomed`, desde que essa responsabilidade fique isolada para futura renomeacao/reordenacao. O no deve classificar status, escopo, temporalidade, experienciador e certeza por entidade.

Critérios de aceite:

- O grafo nao executa busca SNOMED para entidades sem `assertion_status`.
- O status default so pode ser `present` quando nao houver cue de negacao, incerteza, historico, condicao ou experienciador externo no escopo.
- O escopo de `nega` termina em ponto, quebra forte ou terminador configurado.
- Um unico cue nega itens coordenados: `Nega febre, vomitos e diarreia`.
- Uma negacao nao vaza para a sentenca seguinte: `Nega vomitos. Refere nauseas`.
- Casos ambiguos recebem `requires_human_review=true`.

### P0 - Bloqueio de expansao semantica indevida

Impedir que LLM, SNOMED ou pos-processamento promovam sinonimos, sintomas associados ou inferencias nao mencionadas a entidade final.

Critérios de aceite:

- `selected_snomed` so existe para entidade com span.
- Candidatos SNOMED podem sugerir sinonimos, mas nao podem criar novas entidades.
- A taxa de entidades sem span em testes automatizados e 0%.
- O caso `NEGA VOMITOS...DOR ABDOMINAL...ESTUFAMENTO` nao retorna `Nausea`.
- Logs/debug mostram qual span originou cada codigo SNOMED.

### P1 - Lexico ConText-like em portugues clinico

Criar um lexico versionado de cues, pseudo-cues e terminadores para portugues clinico brasileiro.

Escopo inicial:

- negacao direta: `nega`, `nao`, `sem`, `ausencia de`, `nao apresenta`, `nao refere`, `sem sinais de`, `sem evidencia de`
- negacao lexicalizada: `afebril`, `assintomatico`, `indolor`, `anicterico`, `acianotico`
- incerteza: `possivel`, `provavel`, `sugestivo de`, `compativel com`, `nao descarta`, `a esclarecer`
- historico/tempo: `historia de`, `previo`, `pregresso`, `resolvido`, `melhorado`
- experienciador: `mae com`, `pai com`, `irmao com`, `historia familiar de`
- terminadores/pseudo-cues: `porem`, `mas`, `exceto`, ponto final, novo titulo clinico

Critérios de aceite:

- O lexico fica em arquivo versionado e testavel, nao embutido apenas em prompt.
- Cada cue possui tipo, direcao, limite de escopo e exemplos positivos/negativos.
- `Sem melhora da dor` nao nega dor.
- `Nao descarta pneumonia` vira `possible`, nao `absent`.
- `Afebril` representa ausencia de febre com evidencia textual.

### P1 - Regras de escopo e coordenacao

Implementar regras deterministicas para sentenca, janela, coordenacao curta e terminadores.

Critérios de aceite:

- `Nega febre, vomitos e diarreia` marca as tres entidades como `absent`.
- `Nega vomitos. Queixa de dor abdominal` marca vomitos como `absent` e dor como `present`.
- `Sem lesao, exceto escoriacao` nao nega `escoriacao`.
- `Dor nao relacionada a alimentacao` nao nega `dor`.
- Erros de escopo sao reportados em metrica propria.

### P1 - Politica SNOMED e FHIR orientada por contexto

Manter internamente `conceito base + assertion/context` e usar o contexto para decidir mapeamento FHIR.

Critérios de aceite:

- SNOMED nao muda `assertion_status`.
- Sintoma pontual presente ou ausente em HDA mapeia preferencialmente para `Observation`.
- Diagnostico confirmado/provisorio/refutado mapeia para `Condition` com `verificationStatus` adequado.
- Historia familiar mapeia para `FamilyMemberHistory`.
- Negacao simples em narrativa nao vira `Condition` positiva.
- Toda saida FHIR mantem referencia ao `chunk_id` e `entity_id`.

### P1 - Gate de confianca e revisao humana

Definir quando uma entidade pode seguir automaticamente e quando deve ir para revisao.

Critérios de aceite:

- `requires_human_review=true` quando houver conflito regra/modelo, cue ambiguo, escopo cruzando sentenca, ausencia de SNOMED aceitavel ou baixa confianca.
- Export FHIR automatico e bloqueado para entidades criticas com baixa confianca.
- O estado final registra motivo da revisao.
- A taxa de revisao e mensuravel por execucao.

### P2 - Suite de regressao clinica

Criar testes automatizados cobrindo fenomenos clinicos, nao apenas o exemplo feliz.

Casos obrigatorios:

- `Nega vomitos.`
- `Nega febre, vomitos e diarreia.`
- `Nega vomitos. Refere nauseas desde ontem.`
- `Refere dor abdominal. Nega febre.`
- `Possivel foco urinario.`
- `Nao descarta pneumonia.`
- `Mae com diabetes mellitus.`
- `Teve febre semana passada, atualmente afebril.`
- `Sem melhora da dor.`
- `Dor nao relacionada a alimentacao.`
- `Se apresentar febre, retornar ao PS.`

Critérios de aceite:

- Todos os casos obrigatorios validam span, assertion, evidencia e ausencia de entidade alucinada.
- Ha teste de regressao especifico para o exemplo `NEGA VOMITOS...DOR ABDOMINAL...ESTUFAMENTO`.
- Falhas distinguem erro de entidade, erro de assertion, erro de escopo e erro de SNOMED.

## Metricas de confiabilidade

Critérios globais de pronto:

- `hallucination_rate = 0` na suite obrigatoria.
- `critical_absent_to_present = 0` na suite obrigatoria.
- `critical_present_to_absent = 0` na suite obrigatoria.
- Toda entidade exportada tem `evidence_sentence` e offsets validos.
- SNOMED e FHIR so consomem `clinical_entities`, nao uma lista plana sem contexto.
- Os debug states permitem auditar: texto original, span, cue, escopo, assertion, SNOMED e FHIR.

## Definicao de concluido

A resolucao sera considerada confiavel quando o pipeline deixar de tratar conceito como verdade clinica isolada. A unidade minima de processamento passa a ser entidade clinica contextualizada: `span + conceito + assertion + contexto + evidencia`. Com isso, `Vomiting` em `NEGA VOMITOS` permanece codificavel como conceito base, mas nunca como achado presente do paciente.
