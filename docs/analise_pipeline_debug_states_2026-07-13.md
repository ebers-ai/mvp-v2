# Análise nó a nó — `debug_states/` (caso TVP/TEP bilateral)

**Escopo:** os 9 arquivos de estado salvos em `debug_states/` (`preprocess → anonymize → segment → categorize → normalize → concepts → assertion_detection → snomed → fhir`), para o caso clínico do paciente com TVP de MIE + TEP bilateral + trombose ilíaco-femoral.

**Método:** comparação campo a campo entre estágios consecutivos (o que cada nó recebeu vs. o que produziu), cruzando com o código-fonte em `pipe/agent/workflow.py` e `pipe/agent/prompts.py` para achar a causa-raiz dos problemas, não só o sintoma.

## Resumo executivo

| Nó | Veredito | Achado principal |
|---|---|---|
| `preprocess` | 🟢 Positivo | Segmentação em blocos por título fiel ao texto original |
| `anonymize` | 🔴 **Negativo (crítico)** | Colisão de IDs de PHI: 7 spans distintos comprimidos em 3 placeholders; `phi_map` final perde 4 dos 7 mapeamentos |
| `segment` | 🟢 Positivo | Chunking semântico manteve rastreabilidade (`raw` preservado) |
| `categorize` | 🟢 Positivo | Categorias (`Clinical`/`Diagnostics`/`Workflow`/`Non-Clinical`) condizem com o conteúdo |
| `normalize` | 🟡 **Misto** | Maioria das siglas expandida corretamente, mas há 2 alucinações graves de expansão |
| `concepts` | 🟡 Misto | Boa extração no geral, mas herda erros a montante e zera conceitos em texto de conduta |
| `assertion_detection` | 🟡 **Misto (1 erro crítico)** | Acerta a maioria das negações, mas há 1 erro de escopo que nega a queixa principal do paciente |
| `snomed` | 🟡 Misto | Códigos atribuídos a 100% das entidades, inclusive às erradas — auditoria não rejeita nada |
| `fhir` | 🔴 **Negativo** | Estágio não gera nenhum recurso FHIR real; é um passthrough do `snomed` |

---

## 1. `preprocess.json` — Segmentação em blocos

**Veredito: positivo.**

O texto bruto foi corretamente dividido em blocos por título (`INICIO`, `PRÉVIO`, `ATUAL`, `Subjetivo`, `Objetivo`, `Impressão`, `Conduta`), preservando 100% do conteúdo original nas `linhas`. Não há perda ou distorção de texto nesta etapa.

## 2. `anonymize.json` — Anonimização de PHI 🔴 CRÍTICO

**Veredito: negativo, bug crítico com causa-raiz identificada.**

### O que devia acontecer
Cada span de PHI (nome, número de prontuário, nome de instituição) deveria receber um placeholder único e reversível (`<PHI_0001>`, `<PHI_0002>`, ...) mapeado 1:1 no `phi_map`.

### O que de fato aconteceu
O placeholder `PHI_0001` foi reutilizado **4 vezes** para 4 valores originais completamente diferentes, e `PHI_0002` foi reutilizado **2 vezes**:

| Placeholder no texto | Valor original real (na ordem em que aparece) |
|---|---|
| `<PHI_0001>` (bloco INICIO) | `EDERSON PEREIRA SENNA` (nome do paciente) |
| `<PHI_0002>` (bloco INICIO) | `HNSC` (sigla de instituição) |
| `<PHI_0003>` (bloco INICIO) | `26018527` (nº de registro) |
| `<PHI_0001>` (bloco PRÉVIO) | `nesta instituição` |
| `<PHI_0001>` (bloco ATUAL) | `01/11` (data do exame) |
| `<PHI_0001>` (bloco Conduta) | `Ag consultoria de cx vascular` |
| `<PHI_0002>` (bloco Conduta) | `Bipar plantão MEI` |

O `phi_map` final salvo no estado guarda **apenas o último valor escrito por chave**:
```json
"phi_map": {
  "PHI_0001": "Ag consultoria de cx vascular",
  "PHI_0002": "Bipar plantão MEI",
  "PHI_0003": "26018527"
}
```
Ou seja, o nome do paciente, a referência à instituição e a data do exame **desaparecem irreversivelmente** do mapa — o `<PHI_0001>` que aparece no cabeçalho do documento não pode mais ser distinguido do `<PHI_0001>` que aparece na conduta.

### Causa-raiz (código)
Em `pipe/agent/workflow.py:208-247`, a anonimização roda **um bloco por vez**, cada um com uma chamada de LLM independente (`anon_chat_phi.invoke`, prompt em `prompts.py:8-33`) que instrui: *"substitua por placeholders no formato `<PHI_0001>`, `<PHI_0002>`, ... (numeração sequencial)"*. Como a numeração é sequencial **por chamada** e reinicia em cada bloco, blocos diferentes geram os mesmos IDs baixos (`PHI_0001`, `PHI_0002`...) para PHIs diferentes. O merge é feito assim:
```python
global_phi_map = {}
for bloco in blocos:
    ...
    phi_map = result.get("phi_map", {})
    global_phi_map.update(phi_map)   # <-- linha 234: sobrescreve silenciosamente
```
`dict.update()` sobrescreve qualquer chave repetida sem aviso. **Qualquer documento com mais de um bloco contendo PHI vai colidir.**

### Efeito colateral: falso-positivo de anonimização
`Ag consultoria de cx vascular` e `Bipar plantão MEI` **não são PHI** — são instruções clínicas da conduta ("solicitar consultoria de cirurgia vascular", "acionar plantão MEI em caso de instabilidade"). O modelo de anonimização as tratou como identificadores e as redigiu, apagando parte do plano terapêutico do texto que segue para as etapas seguintes (e essa seção, como veremos no nó `concepts`, já não gera nenhum conceito clínico — dupla perda de informação).

### Observação secundária (não bloqueante)
Datas de encontro/exame (`29/10`, `31/10`) permanecem em texto claro — o que pode ser aceitável a depender da política de anonimização adotada, mas é inconsistente com o fato de `01/11` ter sido tratada como PHI em outro bloco.

## 3. `segment.json` — Chunking semântico

**Veredito: positivo.**

Os blocos anonimizados foram divididos em 11 chunks menores (ids 0–10), mantendo em `raw` o texto original de cada bloco-fonte para rastreabilidade. Nenhuma perda de conteúdo detectada nesta etapa.

## 4. `categorize.json` — Categorização clínica

**Veredito: positivo.**

| Chunk | Conteúdo | Categoria atribuída | Avaliação |
|---|---|---|---|
| 0 | Cabeçalho (nome/datas/registro) | `Non-Clinical` | ✅ correto |
| 1, 2 | Histórico/HDA | `Clinical` | ✅ correto |
| 3, 4 | Exames de imagem (Doppler, AngioTC) | `Diagnostics` | ✅ correto |
| 5, 6 | Relato subjetivo do paciente | `Clinical` | ✅ correto |
| 7 | Exame físico objetivo | `Clinical` | ✅ correto |
| 8, 9 | Impressão diagnóstica | `Clinical` | ✅ correto |
| 10 | Conduta/plano terapêutico | `Workflow` | ✅ correto (mas ver nó `concepts`) |

Nenhum erro de categorização identificado.

## 5. `normalize.json` — Expansão de siglas 🟡

**Veredito: misto — a maior parte é boa, mas há alucinações clinicamente relevantes.**

### Acertos
`HDA`→"História da Doença Atual", `MIE`→"Membro Inferior Esquerdo", `TVP`→"Trombose Venosa Profunda", `TEP`→"Tromboembolismo Pulmonar", `BEG`→"Bom Estado Geral", `AP`→"Aparelho Pulmonar", `AC`→"Aparelho Cardiovascular", `RR 2T BNF`→"Ritmo Regular em 2 Tempos, Bulhas Normofonéticas", `RHA+`→"Ruídos Hidroaéreos presentes" — todas corretas e clinicamente coerentes.

### Erros (alucinação de expansão)

1. **`a/e` → "acima e abaixo do cotovelo"** (chunk 3). Frase original: *"Tromboses pós viagem aérea- a/e"*. O caso é de **trombose de membro inferior** (MIE) — não há nenhuma menção a cotovelo em nenhum outro ponto do prontuário. O modelo inventou uma localização anatômica (cotovelo/membro superior) sem base no texto. **Este erro se propaga** para `concepts.json` (conceito "Elbow (body structure)"), `assertion_detection.json` (entidade `chunk_3_ent_3`, status "present") e `snomed.json` (código `362739002` aceito), chegando codificado no resultado final — ver nó 8.

2. **`MEI` → "Melhora Evidente"** (chunk 0, cabeçalho). Frase original: *"E-HNSC 29/10 | MEI 31/10"* — um cabeçalho administrativo de datas/instituição, não uma frase de avaliação clínica. Expandir uma sigla de cabeçalho para "melhora evidente" não faz sentido sintático nem clínico no contexto.

3. **`MVUD` → "Murmúrio Vesicular Universalmente Diminuído"** (chunk 7). Na semiologia respiratória brasileira, `MVUD` é convencionalmente **"Murmúrio Vesicular Universalmente Audível e Distribuído"** (achado **normal**), não "diminuído" (achado **anormal**). A expansão escolhida **inverte a polaridade clínica do achado**: transforma um exame pulmonar normal em um exame com hipoventilação/diminuição do murmúrio vesicular. Isso é inconsistente com o resto do exame (`eupneico`, `afebril`, sat. O2 93–97% em ar ambiente, sem queixas respiratórias) e é o tipo de erro que mais preocupa em uso clínico real, pois pode sugerir um achado pulmonar que não existe.

### Causa provável
`normalize` usa expansão livre por LLM (`NORMALIZE_PROMPT` em `prompts.py:4-5`: *"Expand abbreviations, correct spelling, standardize dates..."*), sem um dicionário controlado de siglas médicas brasileiras. Para siglas ambíguas ou de baixa frequência (`a/e`, `MEI`) ou com significado convencional específico (`MVUD`), o modelo "preenche a lacuna" com uma expansão plausível-porém-errada em vez de manter a sigla original ou sinalizar incerteza.

## 6. `concepts.json` — Extração de conceitos

**Veredito: misto.**

**Pontos positivos:** a extração de conceitos é boa para o texto correto — TVP, TEP, trombose de veia cava/ilíaca/femoral, edema, lesões eritematosas, sinais vitais etc. foram todos capturados com conceitos SNOMED-like plausíveis e `source_span` corretamente ancorado no texto.

**Pontos negativos:**
- **Herda o erro do `normalize`**: o conceito `Elbow (body structure)` é extraído a partir do texto alucinado, sem nenhum filtro de plausibilidade clínica (ex.: checar consistência com os outros body sites do mesmo chunk, todos referentes a membro inferior).
- **Cobertura zero na Conduta**: o chunk 10 (`Workflow`/Conduta) não gera **nenhum** conceito (`concepts_text: ""`, `concepts_anchored: []`), mesmo contendo informação clinicamente relevante para um plano terapêutico (ajuste de dose de anticoagulação por peso, elevação de membro, solicitação de labs). Isso parece ser uma exclusão por categoria (`Workflow` não passa pela extração), o que é uma lacuna de cobertura a avaliar — hoje esse conteúdo nunca chega a `snomed`/`fhir`.

## 7. `assertion_detection.json` — Negação/asserção 🟡 (1 erro crítico)

**Veredito: misto, com um erro grave.**

### Acertos
A maioria das negações do texto foi corretamente identificada como `assertion_status: "absent"`: "Nega dispneia", "Nega dor torácica", "Nega prurido", "Nega traumas". Destaque positivo para a regra de negação lexicalizada `lex_neg_afebril`, que mapeia "afebril" para o conceito canônico **"Fever"** com status **"absent"** — uma modelagem correta e elegante (evita o erro de dupla-negação que seria fácil de cometer aqui).

### Erro crítico: negação vazando de seção anterior
A entidade **`dor intensa`** (chunk 1, `chunk_1_ent_3`) — a **queixa principal que motivou a internação** ("paciente procura atendimento por **dor intensa** associada a edema em MIE...") — foi marcada como:
```json
"assertion_status": "absent",
"cue_id": "neg_direct_nega",
"cue_text": "Nega",
"scope_start": 76, "scope_end": 154,
"assertion_scope": { "text": "alergias História da Doença Atual 29/10: paciente procura atendimento por dor" }
```
O gatilho de negação usado foi o **"Nega" de "# Nega alergias"** (uma linha do histórico prévio, seção anterior), cujo escopo vazou para frente, atravessando a fronteira de seção/frase, até atingir "dor" na frase seguinte (a HDA). Resultado: o sistema registra que o paciente **nega** ter a dor que é literalmente o motivo da consulta. Isso é confirmado pelas próprias métricas do run: `scope_crossed_section_boundary_count: 1` e `critical_context_errors: 1` em `processing_metadata` — ou seja, o próprio pipeline **detectou que algo estava errado**, mas não impediu que o status incorreto seguisse adiante como resultado final (`requires_human_review: false`).

Esse é, na minha avaliação, **o erro mais grave de todo o pipeline**: inverte a polaridade de um achado clínico central, e não fica visível a um revisor humano porque a flag de revisão não foi acionada.

### Observação menor
A entidade `viagem aérea` (chunk 3) aparece com `normalized_text: "age"` e `semantic_type: "demographic"` (`blocking_reason: "demographic_not_clinical_entity"`) — "viagem aérea" (viagem de avião) sendo tratada como um atributo demográfico "idade" é uma classificação estranha, provavelmente inofensiva no resultado final (o SNOMED usado depois é o correto, `Air travel (procedure)`), mas indica ruído na camada de correção semântica.

### FHIR desabilitado nesta camada
Todas as 61 entidades do documento têm `fhir_mapping.disabled: true` com o motivo *"FHIR mapping temporarily disabled at assertion_detection layer"* — confirmado em `fhir_disabled_count: 61` nas métricas agregadas. Ou seja, o mapeamento para FHIR está desligado propositalmente nesta versão, o que antecipa o problema do nó 9.

## 8. `snomed.json` — Codificação SNOMED CT 🟡

**Veredito: misto.**

Todas as 61 entidades do documento receberam um código SNOMED em `snomed_audit`/`primary_snomed`, incluindo o conceito indevido **"Elbow (body structure)" → código `362739002`**, que chega **codificado e aceito** no resultado final por herdar o erro do `normalize` sem qualquer barreira de qualidade nesta etapa.

**Achado estrutural:** dos 61 registros em `snomed_audit`, **100% têm `accepted: true`** e **nenhum tem `reason` preenchido** — a auditoria nunca rejeitou nada neste run. Isso sugere que o mecanismo de auditoria/aceite, embora exista no schema (`accepted`, `reason`), atualmente funciona como um "carimbo automático" e não filtra entidades implausíveis (como o "Elbow" fora de contexto) antes de virarem código.

**Nota sobre verificação de código:** o código `1354474009` (que estava selecionado no seu editor), atribuído a `Bilateral (qualifier value)`, tem um formato de identificador bem mais longo/recente do que o esperado para um conceito tão básico e antigo do SNOMED CT (qualificadores fundamentais como "bilateral" tendem a ter IDs de poucos dígitos, herdados desde as primeiras versões da terminologia). Não tenho acesso a um terminology server para confirmar se esse código realmente existe e corresponde a esse *display* — dado que a auditoria interna aceita 100% sem checagem cruzada, recomendo validar manualmente esse e outros códigos contra uma base SNOMED CT oficial antes de usá-los em produção.

## 9. `fhir.json` — Estruturação FHIR final 🔴

**Veredito: negativo — o estágio não produz FHIR de verdade.**

Comparando o campo `status` de cada chunk entre `snomed.json` e `fhir.json`, eles são **idênticos** (`"snomed_coded"`) — não existe um status como `"fhir_structured"`, e o campo `fhir_structured` de cada chunk contém apenas `clinical_entities` e `context_metrics`, ou seja, **os mesmos dados do estágio anterior**, sem nenhuma transformação. Em nenhum lugar do arquivo há um `Bundle`, `Condition`, `Observation`, `Patient` ou qualquer outro recurso FHIR de fato — nem em `processing_metadata`.

Isso é consistente com o que já aparece no `assertion_detection`: todo mapeamento FHIR está marcado como `disabled: true` com o motivo explícito *"FHIR mapping temporarily disabled at assertion_detection layer"*. Ou seja, apesar do nome do arquivo/nó, esta versão do pipeline **ainda não gera FHIR real** — é um passthrough do estágio SNOMED.

---

## Recomendações priorizadas

1. **(P0) Corrigir colisão de IDs de PHI** — `pipe/agent/workflow.py:215-234`. Cada bloco reinicia a numeração `PHI_0001...`; usar um contador global compartilhado entre chamadas (ou prefixar por bloco, ex. `PHI_b2_0001`) antes de fazer `global_phi_map.update(...)`. Sem isso, qualquer documento com PHI em mais de um bloco perde mapeamentos silenciosamente.
2. **(P0) Investigar o motor de negação/escopo** no `assertion_detection` — o escopo de "Nega alergias" não deveria atravessar a fronteira para a frase seguinte da HDA. O pipeline já contabiliza isso (`scope_crossed_section_boundary_count`, `critical_context_errors`), mas essa contagem não está bloqueando nem sinalizando o resultado (`requires_human_review` continua `false`). No mínimo, qualquer entidade dentro de um `critical_context_errors` deveria forçar revisão humana.
3. **(P1) Rever o `normalize`** — hoje é geração livre por LLM sem dicionário controlado de siglas médicas PT-BR. Considerar uma whitelist/dicionário de siglas conhecidas com fallback "não expandir" quando a confiança for baixa, especialmente para siglas com significado convencional fixo como `MVUD`.
4. **(P1) Reativar/implementar de fato o estágio FHIR** — hoje `fhir.json` é idêntico a `snomed.json`; não há geração de `Bundle`/`Condition`/`Observation`.
5. **(P2) Tornar a auditoria SNOMED funcional** — hoje aceita 100% dos candidatos sem nenhuma rejeição registrada. Adicionar checagem cruzada contra a base SNOMED CT carregada (existência do código, coerência do *display*) antes de aceitar, e usar consistência de *body site* dentro do mesmo chunk como sinal de plausibilidade (ex.: "Elbow" isolado entre vários achados de membro inferior deveria disparar revisão).
6. **(P2) Cobrir a seção "Conduta"/Workflow na extração de conceitos** — hoje 0% do plano terapêutico (ajuste de anticoagulação, elevação de membro, consultoria vascular) vira conceito/código, e essa mesma seção foi a mais afetada pela falsa anonimização (item 2). Dupla perda de informação estruturada do plano de tratamento.
7. **(P3) Definir política explícita para datas como PHI** — hoje uma data (`01/11`) foi tratada como PHI e outras (`29/10`, `31/10`) não, e padronizar a tradução de siglas repetidas (`AngioTC` aparece expandido de duas formas diferentes entre os chunks 3 e 4).
