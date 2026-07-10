# Assertion Detection na Ebers

## O que o sistema faz hoje

A camada `assertion_detection` aplica contexto clinico sobre entidades ancoradas antes de SNOMED/FHIR.

Fluxo conceitual:

```text
concepts -> assertion_detection -> snomed -> fhir
```

A implementacao atual:

- usa entidades com `source_span` ou derivacao lexicalizada rastreavel;
- aplica um lexico ConText-like em portugues clinico brasileiro;
- resolve escopo por sentenca, janela curta, coordenacao, terminadores, excecoes e pseudo-cues;
- mantem `conceito base + assertion/context`;
- nao permite que SNOMED altere `assertion_status`;
- mantem `fhir_mapping` temporariamente desabilitado nesta camada, sem gerar `Observation`, `Condition`, `Procedure`, `MedicationStatement` ou `FamilyMemberHistory`;
- registra `context_debug`, `context_metrics` e `processing_metadata.assertion_detection`.

## Entidades lexicalizadas derivadas

Alguns achados sao expressos por uma palavra contextual, nao pelo nome literal do achado.

Exemplos:

- `afebril` -> entidade normalizada `Fever`, `assertion_status=absent`;
- `acianotico` -> entidade normalizada `cianose`, `assertion_status=absent`;
- `assintomatico` -> entidade generica `sintomas`, `assertion_status=absent`.

Essas entidades recebem:

- `derivation_type`;
- `surface_span`;
- `normalized_entity`;
- `source_span`;
- `source_offsets`;
- `derivation_rule_id`.

`assintomatico` nao deve expandir automaticamente para ausencia de febre, dor, vomitos, diarreia ou outros sintomas especificos.

## Metricas

As metricas sao separadas em duas familias.

Metricas de engenharia:

- `total_entities`;
- `reviewed_entities`;
- `review_rate`;
- `fhir_blocked_count`;
- `missing_snomed_candidate`;
- `assertion_conflicts`;
- `scope_errors`;
- `low_confidence_entities`.
- `fhir_disabled_count`;
- `section_header_count`;
- `qualifier_count`;
- `body_site_isolated_count`;
- `semantic_type_corrected_count`.

Metricas cientificas preparadas para gold set:

- `entity_precision`;
- `entity_recall`;
- `entity_f1`;
- `assertion_accuracy`;
- `assertion_macro_f1`;
- `assertion_f1_by_class`;
- `scope_error_rate_against_gold`;
- `hallucination_rate`;
- `critical_error_rate`;
- `review_rate`.

O gold set inicial fica em `tests/fixtures/gold_assertion_ptbr.jsonl`. O objetivo academico futuro e expandir para 200 a 500 frases clinicas brasileiras anotadas manualmente com spans, `assertion_status`, temporalidade, experienciador e SNOMED esperado quando aplicavel.

## LLM validator

O LLM nao e motor principal de assertion detection. A camada deterministica ConText-like continua sendo a fonte primaria.

Existe apenas uma interface opcional/stub (`AssertionLLMValidator`) para validacao futura em casos ambiguos:

- baixa confianca;
- pseudo-cue;
- frase longa;
- conflito de regras/modelo;
- escopo ambiguo;
- candidatos SNOMED proximos;
- entidade critica com baixa confianca.

Por padrao, o validator fica desabilitado e nao altera o resultado deterministico.

## Limitacoes atuais

1. Testes unitarios nao substituem validacao cientifica.
2. Ainda falta gold set anotado com 200 a 500 frases clinicas brasileiras.
3. A tokenizacao simples pode falhar em casos como:
   - `s/ febre`;
   - `nega febre/vomitos`;
   - `SIC mae: sem febre?`;
   - `dor abd. + nauseas`;
   - `afebril, eupneico, acianotico`;
   - `HDA:`, `CD:`, `HD:`.
4. `afebril -> Fever absent` e defensavel, mas deve permanecer registrado como entidade lexicalizada derivada.
5. `assintomatico` nao pode expandir para ausencias especificas sem politica explicita.
6. Ainda falta baseline comparativo:
   - pipeline antiga;
   - P0 apenas;
   - NegEx-like simples;
   - P1 ConText-like;
   - LLM direto;
   - P1 + LLM validator.
7. Frases multi-label precisam de avaliacao mais robusta, por exemplo:
   - `Nega febre e vomitos, mas refere dor abdominal e possivel diarreia.`
8. Dependency parsing ou analise sintatica fica para P2/P3 em casos como:
   - `Nao houve piora da dor.`
   - `Nao apresentou resposta ao tratamento.`
   - `Sem controle adequado da glicemia.`
   - `Sem sinais indiretos de fratura.`
