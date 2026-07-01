# Pesquisa aprofundada para resolver captura de negação, status e contexto clínico na Ebers

A leitura mais prática do seu problema é esta: a Ebers já extrai **conceitos**, mas ainda não extrai **afirmações sobre esses conceitos**. Em clínica, “vômitos”, “nega vômitos”, “história de vômitos”, “possível vômito”, “mãe com vômitos” e “se vomitar, retornar” não são o mesmo dado. O erro central do pipeline atual é mandar uma lista plana de conceitos para SNOMED/FHIR antes de resolver **assertion/context**. A correção arquitetural mais segura para um MVP em português clínico brasileiro é: **extrair spans ancorados no texto → classificar assertion/status por entidade → só então fazer linking terminológico e mapeamento FHIR**, com regras clínicas em português, revisão humana para baixa confiança e LLM apenas como validador estruturado, não como única fonte. Isso é coerente com a literatura de ConText/assertion detection, com os recursos brasileiros disponíveis e com a própria modelagem oficial de SNOMED CT e FHIR para contexto explícito. citeturn18search1turn18search11turn12view3turn31view0turn11view0turn34view2

## Diagnóstico do problema

O seu exemplo mostra exatamente a falha clássica de pipelines que fazem NER/concept extraction sem assertion detection. O texto normalizado contém um sintoma **negado** (“NEGA VÔMITOS”) e três achados **presentes** (“DOR ABDOMINAL”, “EPIGASTRO”, “ESTUFAMENTO”), mas a saída atual transforma isso em cinco conceitos “positivos”, inclusive um conceito não mencionado explicitamente (“Nausea”). Isso indica, com alta probabilidade, dois problemas separados: **expansão semântica indevida** na etapa de conceitos/linking e **ausência de uma camada explícita de assertion/context** antes do SNOMED final. No padrão SNOMED, um clinical finding sem contexto explícito assume contexto-padrão de **presente, do paciente, atual**; se você codifica cedo demais, o sistema tende a “positivar” tudo por default. citeturn11view3turn11view1turn31view0

Na literatura, esse problema é tratado como **clinical assertion detection**: a tarefa de dizer se a entidade está presente, ausente, possível, hipotética, condicional, histórica ou associada a outra pessoa. O ConText foi justamente proposto para determinar se condições em relatórios clínicos estão negadas, hipotéticas, históricas ou experienciadas por outra pessoa; depois, benchmarks mais recentes de assertion detection formalizaram classes como **present, absent, possible, hypothetical, conditional** e **associated with someone else**. citeturn18search1turn20view0turn20view1turn19view1

Na prática, o que falta na Ebers não é “mais SNOMED” nem “mais FHIR”. Falta uma **unidade intermediária**: a entidade clínica contextualizada. Essa unidade precisa carregar, no mínimo, o span textual, o conceito clínico, o status de assertion, o escopo do gatilho, a temporalidade e o experienciador. Sem isso, o terminological linking fica semanticamente cego, e o FHIR recebe estruturas que parecem corretas sintaticamente, mas estão clinicamente erradas. citeturn31view0turn11view1turn11view0

## Conceitos e mapa de estudos

### O núcleo conceitual que você precisa dominar

**Clinical assertion detection** é a camada que classifica o “status de verdade clínica” de uma entidade textual. No seu caso, ela deve operar sobre spans já extraídos e responder algo como: `vomiting = absent`, `abdominal pain = present`, `epigastric pain = present`, `abdominal distension = present`. Os conjuntos de classes mais úteis para a Ebers são os que aparecem na tradição ConText/i2b2 e em benchmarks mais recentes: **present, absent, possible, hypothetical, conditional** e **associated_with_someone_else**. citeturn18search1turn20view1turn19view1

**Negation detection** é apenas um subconjunto da assertion detection. Ela identifica que há um gatilho de negação, como `nega`, `sem`, `não`, `ausência de`. Em português biomédico/clínico brasileiro, Dalloux e colegas destacam precisamente esses gatilhos como os principais, além de prefixos como `in-`, `im-`, `des-`, `dis-` e `a-`; os exemplos do artigo incluem ainda formas lexicalizadas como **afebril** e testes com resultado **negativo**. O ponto importante é que nem toda negação clínica virá como `não + verbo`. citeturn15view0turn15view2

**Negation scope resolution** é o passo seguinte: descobrir **qual entidade** foi afetada pelo gatilho. Em “NEGA DISPAREUNIA, CORRIMENTO E CÓLICA”, o cue é um só, mas o escopo cobre múltiplas entidades coordenadas. Em “NEGA VÔMITOS. QUEIXA DE DOR…”, o escopo da negação termina no primeiro período; a dor abdominal não pode herdar essa negação. A literatura sobre negação em português biomédico enfatiza justamente que identificar o cue e o seu escopo são tarefas distintas. citeturn12view3turn15view0

**Uncertainty/speculation detection** trata expressões como `sugere`, `compatível com`, `provável`, `possível`, `não descarta`. Em termos de modelagem, isso deve virar `certainty=possible/probable` ou `assertion_status=possible`, e não `present`. O próprio modelo de contexto do SNOMED reconhece explicitamente o caso “uncertain/possible” dentro de Situation with Explicit Context. citeturn11view2turn19view1

**Temporality detection** separa achado atual de achado passado, resolvido, histórico ou planejado. O ConText já incorporava temporalidade; a documentação do SNOMED também trata **current**, **past** e **future/planned** como parte do contexto explícito. Para português clínico brasileiro, há trabalho específico sobre *temporal tagging* em textos clínicos ruidosos, defendendo justamente abordagens baseadas em regras por causa do estilo ruidoso e abreviado dessas notas. citeturn18search1turn11view2turn35search7

**Experiencer detection** responde “de quem é esse achado?”. O ConText já incluía essa propriedade; o SNOMED a formaliza como **Subject relationship context**; e o FHIR a desdobra entre `Condition`, `FamilyMemberHistory` e, em certos usos de `Observation`, `focus`. Isso é crucial para diferenciar “paciente com diabetes”, “história familiar de diabetes” e “mãe tabagista”. citeturn18search1turn11view2turn11view0turn7view3turn32view0

### O conjunto de rótulos que faz sentido para a Ebers

Para a Ebers, eu recomendo um vocabulário operacional de assertion/status com os seguintes valores principais:

- `present`
- `absent`
- `possible`
- `planned`
- `conditional`
- `historical`
- `resolved`
- `family_history`
- `associated_with_someone_else`
- `refuted`
- `unknown`

Esse conjunto é uma síntese prática de ConText, i2b2/assertion detection, SNOMED context e FHIR verification/clinical status. Ele é maior que “negação”, mas continua pequeno o bastante para um MVP seguro. citeturn18search1turn20view1turn31view0turn9view2turn9view3

### Sequência de estudo que vale o seu tempo

Se eu priorizasse seu estudo, faria nesta ordem. Primeiro, **NegEx → ConText → medSpaCy ConText**, para internalizar o modelo mental de gatilho, pseudo-gatilho, terminador e escopo. Segundo, o artigo de **Dalloux et al.** sobre negação e escopo em francês e português brasileiro, porque ele é diretamente útil para o seu idioma. Terceiro, **SemClinBr**, porque ele traz o recurso concreto mais importante para pt-BR e já inclui anotações de negação e dicionários de abreviação. Quarto, a documentação oficial de **SNOMED CT context representation** e de **FHIR Condition/Observation/FamilyMemberHistory**, porque é aí que você evita erros de interoperabilidade. Quinto, modelos de assertion detection por transformers/LLMs, mas só depois de você ter uma base rule-based estável para benchmark e fallback. citeturn17search5turn18search1turn12view3turn12view4turn13view2turn31view0turn34view2turn11view0turn20view1turn19view1

## Abordagens técnicas comparadas

### O que cada abordagem resolve bem e onde ela quebra

**NegEx** continua útil porque é simples, interpretável e barato. Ele é um algoritmo de regex/trigger terms para identificar achados negados, filtrando pseudo-negações e limitando o escopo por heurísticas simples. Para um MVP, isso é uma vantagem enorme: você consegue começar com regras auditáveis e rapidamente enxergar falsos positivos e falsos negativos. A limitação é conhecida: ele é estreito demais para experienciador, temporalidade, hipótese, condições coordenadas e construções sintáticas mais livres. citeturn0search4

**ConText** é o salto conceitual natural depois do NegEx. Ele estende a ideia de gatilhos para inferir se uma condição está negada, hipotética, histórica ou experienciada por alguém que não é o paciente. Isto é muito mais próximo do que a Ebers precisa, porque o seu problema não é apenas “negação”, mas “periferias semânticas” em geral. citeturn18search1turn18search11

**pyConTextNLP** é basicamente a via mais direta para experimentar esse paradigma em Python. A própria documentação o descreve como implementação/extensão do ConText, com tutorials e estrutura voltada a termos-alvo e modificadores contextuais. Para um protótipo técnico, ele é útil como referência de design, mesmo que você não o adote como runtime final. citeturn17search0turn17search1turn17search5

**medSpaCy ConText** é, hoje, a opção prática mais atraente se você quiser montar um pipeline audível em spaCy, com contexto, regras, segmentação e pós-processamento no mesmo ecossistema. O problema para o seu caso é importante: a própria documentação informa que, embora o medSpaCy tenha sido reestruturado para permitir línguas além do inglês, **português aparece sem regras ConText nativas**. Ou seja: o framework é bom, mas você terá de construir os recursos linguísticos em pt-BR. Isso, para mim, não é impedimento; é apenas um alerta de que o “músculo semântico” terá de ser seu. citeturn16view2turn16view3

**NegBio** é muito interessante quando há sintaxe razoavelmente confiável. Ele usa padrões sobre **universal dependencies** para encontrar o escopo de negação e incerteza, em vez de janelas fixas de palavras; em seus experimentos, melhorou substancialmente a precisão/F1 sobre métodos anteriores em radiologia. A desvantagem prática, para o seu cenário, é dupla: ele nasceu em radiologia e depende da qualidade do parser de dependências. Em português clínico brasileiro ruidoso, abreviado e telegráfico, isso fica mais frágil. citeturn18search2turn18search12turn35search0turn35search7

**Classificadores supervisionados** continuam relevantes, especialmente para `assertion_status` por entidade. O trabalho de Dalloux em português brasileiro mostrou resultados robustos para detecção de cue e escopo com abordagem supervisionada, e o SemClinBr relata F1 de **92,63** para detecção de cue e **84,78** para escopo parcial / **83,25** para escopo exato em um cenário pt-BR clínico. A mensagem prática é: se você conseguir montar uma base anotada pequena, mas boa, há ganho real além das regras puras. citeturn12view3turn13view2

**Transformers clínicos** são fortes quando você já tem spans ancorados e quer classificar assertion em cima deles. Em benchmarks clássicos em inglês, modelos médicos do tipo BERT superaram SVM/BiLSTM, sobretudo na classe minoritária `possible`; e, no contexto português, modelos como **BioBERTpt** mostraram que pré-treinamento clínico/biomédico melhora tarefas downstream em pt-BR. O cuidado aqui é não pular direto para transformer sem ter benchmark, guideline e dados. Sem isso, você só troca erro explícito por erro opaco. citeturn20view1turn20view3turn22view0

**LLMs com extração estruturada** são tentadores, mas não são o melhor ponto de partida para o seu caso. Em benchmark recente de assertion detection, LLM fine-tunado teve ótima acurácia, mas o mesmo estudo mostra custo computacional alto e pior relação custo/latência que modelos menores; além disso, GPT-4o e APIs comerciais ficaram abaixo dos modelos clínicos adaptados ao domínio. Em benchmark recente de NER clínico em português, arquiteturas encoder-only fortes superaram LLMs, com execução local e melhor controle. Para Ebers, isso aponta para um papel muito específico do LLM: **verificador estruturado de casos ambíguos**, não extrator primário. citeturn19view1turn29view0

### O que eu recomendo para português clínico brasileiro e para um MVP seguro

Minha recomendação objetiva para o seu contexto é esta:

**Melhor caminho para o MVP:**  
**regras ConText-like em português + escopo por sentença/janela + alguns padrões sintáticos locais + revisão humana**, com a possibilidade de acoplar depois um classificador supervisionado por entidade. citeturn18search1turn12view3turn16view2turn13view2

**Por quê?**  
Porque é o melhor equilíbrio entre segurança clínica, auditabilidade, custo e disponibilidade de recursos para pt-BR. Você tem recurso anotado relevante em português brasileiro, mas ainda não tem um ecossistema tão maduro quanto o inglês para assertion pronta para produção. Uma base rule-based forte também vira “professor” do seu dataset anotado e baseline de comparação quando você introduzir modelo. citeturn12view4turn13view2turn23view0turn28view0

**O que eu evitaria no MVP:**  
usar LLM como única fonte de entidades e assertion; usar SNOMED-linking antes de resolver contexto; usar parser de dependências como primeira linha de defesa; e aceitar expansão ontológica que gere conceitos não ancorados no texto, como o seu caso de `Nausea`. Isso não quer dizer “nunca usar” essas peças — quer dizer “não usá-las como fundação”. A fundação precisa ser span ancorado + assertion explícita. citeturn11view3turn31view0turn19view1turn29view0

## Português clínico brasileiro

### O que existe hoje de útil para pt-BR

O recurso mais importante hoje é o **SemClinBr**, um corpus semântico multi-institucional e multi-especialidade com **1.000 notas clínicas**, mais de **65 mil entidades** e mais de **11 mil relações**, descrito pelos autores como o primeiro corpus clínico disponível para pt-BR. O trabalho também informa que foram gerados, a partir das anotações, **dicionários de abreviações médicas e de cues de negação**. Para a Ebers, isso é extremamente valioso porque reduz o custo de começar do zero. citeturn12view4turn13view0turn13view1

Além disso, o artigo do **Dalloux et al.** é provavelmente a melhor referência específica para **negação e escopo em português brasileiro biomédico/clínico**. Ele afirma explicitamente que foram desenvolvidos corpora em francês e pt-BR anotados manualmente com **cues de negação e escopo**, incluindo narrativas clínicas brasileiras de diferentes especialidades e documentos como alta, evolução e enfermagem. citeturn12view3turn14view0

Mais recentemente, apareceu também um corpus específico de **presença/ausência de anafilaxia** em notas clínicas brasileiras, com **969 narrativas**, rotuladas por especialistas e com foco explícito em presença ou ausência. Esse corpus é específico demais para resolver seu problema sozinho, mas é muito útil como exemplo de como formular tarefas pt-BR de *assertion/presence-absence* com critério clínico real. citeturn23view0

### Gatilhos e padrões que você deve estudar e catalogar

Os gatilhos centrais que você deve começar anotando e testando em pt-BR são os que já aparecem na literatura: `não`, `nega`, `sem`, `ausência de`, além de prefixos (`in-`, `im-`, `des-`, `dis-`, `a-`) e formas lexicalizadas como `afebril`, bem como resultados `negativo/negativa`. O estudo de Dalloux mostra exemplos em que um único cue cobre múltiplas entidades coordenadas, e mostra também o contraste entre narrativas clínicas e protocolos, que têm estilo mais telegráfico e usam sentenças negativas não verbais com maior frequência. citeturn15view0turn15view2

Do ponto de vista linguístico mais geral, o português brasileiro admite **negação pré-verbal, dupla e pós-verbal**. Em prontuário, a forma dominante tende a ser a pré-verbal e as formas telegráficas (`sem dor`, `afebril`, `nega vômitos`), mas esse pano de fundo linguístico é útil para você não construir um detector que só reconheça `não + verbo`. citeturn1search15turn1search2

Na sua lista de gatilhos iniciais, eu incluiria ao menos estes grupos:

**negação direta**: `nega`, `não`, `sem`, `ausência de`, `sem sinais de`, `sem evidência de`, `não apresenta`, `não refere`, `descarta`  
**negação lexicalizada**: `afebril`, `assintomático`, `indolor`, `anictérico`, `acianótico`  
**resultado negativo**: `teste negativo`, `sem alterações`, `sem achados`  
**incerteza**: `possível`, `provável`, `sugestivo de`, `compatível com`, `não descarta`, `a esclarecer`  
**hipótese/condição**: `se`, `caso`, `na hipótese de`, `suspeita de`, `investigar`  
**temporalidade**: `história de`, `prévio`, `pregresso`, `em`, `desde`, `há`, `resolvido`, `melhorado`, `sem queixas há`  
**experienciador/família**: `mãe com`, `pai com`, `irmã com`, `história familiar de`, `familiar relata`.  

Parte dessa lista vem diretamente da literatura pt-BR; parte é recomendação de engenharia baseada na mesma estrutura de fenômenos. Você deve tratar essa lista como um **léxico vivo**, versionado e guiado pelos seus erros reais de produção. citeturn15view0turn13view3turn35search7

### Por que pt-BR clínico é especialmente traiçoeiro

Os estudos brasileiros convergem em um ponto: o texto clínico real é **ruidoso, abreviado, pouco canônico e muitas vezes telegráfico**. A dissertação sobre temporal tagging em pt-BR clínico descreve explicitamente que esses textos muitas vezes não seguem bem regras sintáticas/semânticas, podem ser pouco estruturados e dependem fortemente de abreviações; o estudo recente sobre ruído em anamneses brasileiras também reporta alta incidência de ruído textual e forte presença de abreviações. Isso importa diretamente para assertion detection: um parser sintático perfeito em texto jornalístico não é automaticamente confiável em evolução médica. citeturn35search7turn25search2turn25search1

Por isso, para a Ebers, a prioridade não deveria ser “achar o melhor parser do mundo”, mas sim fazer bem quatro coisas específicas para pt-BR clínico: **segmentação robusta de sentença**, **expansão controlada de abreviações**, **léxico de cues clínicos locais** e **regras fortes para coordenação e terminação de escopo**. Só depois disso vale subir a complexidade sintática. citeturn16view3turn13view3turn35search7

## Schema e arquitetura recomendados

### O schema que faz falta hoje

O problema mais importante de modelagem na Ebers é que o “chunk clínico” ainda carrega um conjunto de campos de alto nível, mas não parece carregar uma camada explícita de **entidades clínicas contextualizadas**. A recomendação é que cada chunk passe a conter uma lista de `clinical_entities`, e que **cada entidade** tenha um bloco de assertion/context antes de qualquer decisão final de SNOMED ou FHIR. Essa separação está alinhada ao princípio de que o significado clínico final emerge da combinação entre **entidade + contexto + modelo de informação**, e não apenas do rótulo terminológico. citeturn31view0turn11view3

Um schema mínimo e útil seria este:

```json
{
  "chunk_id": "string",
  "raw": "string",
  "anon": "string",
  "normalized": "string",
  "clinical_category": "string",
  "clinical_entities": [
    {
      "entity_id": "string",
      "original_text": "string",
      "normalized_text": "string",
      "semantic_type": "finding|symptom|disorder|procedure|medication|lab|body_site|other",
      "assertion_status": "present|absent|possible|conditional|planned|historical|resolved|family_history|associated_with_someone_else|refuted|unknown",
      "assertion_scope": {
        "text": "string",
        "start": 0,
        "end": 0
      },
      "negation_cue": {
        "text": "string|null",
        "start": 0,
        "end": 0
      },
      "temporality": "current|past|future|historical|resolved|unknown",
      "experiencer": "patient|family_member|caregiver|other|unknown",
      "certainty": "certain|probable|possible|hypothetical|unknown",
      "onset_date": "YYYY-MM-DD|null",
      "evidence_sentence": "string",
      "character_offsets": {
        "start": 0,
        "end": 0
      },
      "snomed_candidates": [
        {
          "code": "string",
          "display": "string",
          "match_type": "exact|normalized|approximate",
          "score": 0.0
        }
      ],
      "selected_snomed": {
        "code": "string|null",
        "display": "string|null"
      },
      "fhir_mapping": {
        "resource_type": "Observation|Condition|FamilyMemberHistory|null",
        "status_hint": "string|null",
        "verification_hint": "string|null"
      },
      "confidence": 0.0,
      "requires_human_review": false
    }
  ],
  "status": "ok|warning|error",
  "error": null
}
```

Esse schema é uma síntese de boas práticas de assertion detection, do modelo contextual do SNOMED e das distinções operacionais do FHIR entre `Observation`, `Condition` e `FamilyMemberHistory`. citeturn18search1turn31view0turn11view0turn34view2turn7view0

### Como o seu exemplo deveria sair

No seu caso, a interpretação recomendada é: `Vomiting = absent`, `Abdominal pain = present`, `Epigastric pain = present`, `Abdominal distension = present`, e `Nausea = não extrair` porque não está ancorada no texto. O exemplo abaixo usa `Observation` como mapeamento FHIR padrão para sintomas pontuais de HDA; se, no seu caso de uso, dor abdominal virar item de problema/condição ativa, ela pode ser promovida depois para `Condition`. Essa promoção deve acontecer **depois**, não antes. citeturn33view1turn33view3turn11view0

```json
{
  "chunk_id": "hda_001",
  "raw": "HDA: <PHI_0001> QUEIXA DE DIARRÉIA DE INÍCIO 15/02, EVOLUINDO HOJE COM SANGRAMENTO VIVO COM ALGUNS COÁGULOS. NEGA FEBRE NO PERÍODO. NEGA VÔMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
  "anon": "NEGA VÔMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
  "normalized": "NEGA VÔMITOS. QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
  "clinical_category": "Clinical",
  "clinical_entities": [
    {
      "entity_id": "ent_001",
      "original_text": "VÔMITOS",
      "normalized_text": "VÔMITOS",
      "semantic_type": "symptom",
      "assertion_status": "absent",
      "assertion_scope": { "text": "VÔMITOS", "start": 5, "end": 12 },
      "negation_cue": { "text": "NEGA", "start": 0, "end": 4 },
      "temporality": "current",
      "experiencer": "patient",
      "certainty": "certain",
      "onset_date": null,
      "evidence_sentence": "NEGA VÔMITOS.",
      "character_offsets": { "start": 5, "end": 12 },
      "snomed_candidates": [
        { "code": "139337005", "display": "Vomiting (finding)", "match_type": "exact", "score": 0.99 }
      ],
      "selected_snomed": { "code": "139337005", "display": "Vomiting (finding)" },
      "fhir_mapping": {
        "resource_type": "Observation",
        "status_hint": "final",
        "verification_hint": null
      },
      "confidence": 0.98,
      "requires_human_review": false
    },
    {
      "entity_id": "ent_002",
      "original_text": "DOR ABDOMINAL",
      "normalized_text": "DOR ABDOMINAL",
      "semantic_type": "symptom",
      "assertion_status": "present",
      "assertion_scope": { "text": "DOR ABDOMINAL", "start": 24, "end": 37 },
      "negation_cue": { "text": null, "start": -1, "end": -1 },
      "temporality": "current",
      "experiencer": "patient",
      "certainty": "certain",
      "onset_date": null,
      "evidence_sentence": "QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
      "character_offsets": { "start": 24, "end": 37 },
      "snomed_candidates": [
        { "code": "139313005", "display": "Abdominal pain (finding)", "match_type": "exact", "score": 0.98 }
      ],
      "selected_snomed": { "code": "139313005", "display": "Abdominal pain (finding)" },
      "fhir_mapping": {
        "resource_type": "Observation",
        "status_hint": "final",
        "verification_hint": null
      },
      "confidence": 0.96,
      "requires_human_review": false
    },
    {
      "entity_id": "ent_003",
      "original_text": "EPIGASTRO",
      "normalized_text": "EPIGASTRO",
      "semantic_type": "body_site",
      "assertion_status": "present",
      "assertion_scope": { "text": "EM EPIGASTRO", "start": 38, "end": 50 },
      "negation_cue": { "text": null, "start": -1, "end": -1 },
      "temporality": "current",
      "experiencer": "patient",
      "certainty": "certain",
      "onset_date": null,
      "evidence_sentence": "QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
      "character_offsets": { "start": 41, "end": 50 },
      "snomed_candidates": [
        { "code": "79922009", "display": "Epigastric pain (finding)", "match_type": "contextual", "score": 0.91 }
      ],
      "selected_snomed": { "code": "79922009", "display": "Epigastric pain (finding)" },
      "fhir_mapping": {
        "resource_type": "Observation",
        "status_hint": "final",
        "verification_hint": null
      },
      "confidence": 0.87,
      "requires_human_review": false
    },
    {
      "entity_id": "ent_004",
      "original_text": "ESTUFAMENTO",
      "normalized_text": "ESTUFAMENTO",
      "semantic_type": "symptom",
      "assertion_status": "present",
      "assertion_scope": { "text": "SENSAÇÃO DE ESTUFAMENTO", "start": 55, "end": 78 },
      "negation_cue": { "text": null, "start": -1, "end": -1 },
      "temporality": "current",
      "experiencer": "patient",
      "certainty": "certain",
      "onset_date": null,
      "evidence_sentence": "QUEIXA DE DOR ABDOMINAL EM EPIGASTRO COM SENSAÇÃO DE ESTUFAMENTO.",
      "character_offsets": { "start": 67, "end": 78 },
      "snomed_candidates": [
        { "code": "41931001", "display": "Abdominal distension (finding)", "match_type": "normalized", "score": 0.93 }
      ],
      "selected_snomed": { "code": "41931001", "display": "Abdominal distension (finding)" },
      "fhir_mapping": {
        "resource_type": "Observation",
        "status_hint": "final",
        "verification_hint": null
      },
      "confidence": 0.91,
      "requires_human_review": false
    }
  ],
  "status": "ok",
  "error": null
}
```

A decisão mais importante aí não é o formato JSON em si; é a regra semântica: **`selected_snomed` aponta para o conceito-base**, enquanto o status contextual fica em campos próprios, preservando a verdade clínica do texto. Isso evita “poluir” a ontologia com uso prematuro de conceitos pré-coordenados de ausência em todo caso simples. citeturn31view0turn11view3

### Onde isso entra no pipeline

Eu recomendo fortemente reestruturar o pipeline assim:

```text
preprocess
→ anonymize
→ segment
→ categorize
→ normalize
→ entity_extraction
→ assertion_detection
→ entity_linking_snomed
→ clinical_structure
→ fhir
```

Essa mudança é importante porque o próprio SNOMED assume contexto-padrão de presença/atual/paciente quando você usa apenas o conceito clínico sem contexto explícito. Em outras palavras: se você codifica antes de resolver assertion, você cristaliza erro clínico na camada terminológica. citeturn11view3turn31view0

## SNOMED CT e FHIR

### SNOMED CT sem distorcer o significado

A documentação oficial do SNOMED é muito clara: clinical findings com contexto explícito são usados quando você precisa representar **presença, ausência, incerteza, tempo ou relação com o sujeito** como parte do significado. Ela também destaca que o princípio central é garantir que o conceito SNOMED escolhido **mais** o modelo de informação representem a semântica pretendida de forma inequívoca. citeturn11view1turn31view0

Isso leva a uma recomendação prática forte para a Ebers:

**Para armazenamento interno e para a maior parte do pipeline, prefira**  
`conceito clínico base + assertion/context separado`  
em vez de sair procurando sempre um conceito SNOMED pré-coordenado como “No vomiting”. citeturn31view0turn11view2

O próprio guia de context representation do SNOMED descreve duas abordagens:  
- **Direct Finding**, para verificação simples no contexto clínico atual;  
- **Contextual Finding**, quando há contexto temporal, familiar ou situacional adicional. citeturn31view0

Em casos simples como “vômitos ausentes agora”, você pode manter internamente:

```text
base_concept = Vomiting (finding)
assertion_status = absent
temporality = current
experiencer = patient
```

E, se um downstream exigir expressão SNOMED explícita, derivar algo como:

```text
Vomiting (finding) : Finding context = Known absent
```

O guia mostra exatamente esse padrão de decomposição para ausência com `Finding context = Known absent`. citeturn31view0

Quando eu **usaria um conceito/contexto explícito de SNOMED**? Quando o contexto faz parte do dado clínico que você precisa interoperar de forma computável, como **história familiar**, **histórico passado**, **achado possível** ou **situação planejada**. Nesses casos, “guardar só o conceito base” perde parte do significado. citeturn11view1turn11view2turn11view3

O risco que você quer evitar é exatamente o que o guia do SNOMED alerta por implicação: se você guarda achado negado como se fosse finding simples, o default semântico vira “presente, paciente, atual”. Isso quebra busca clínica, cohort building, decisão clínica e qualquer downstream estatístico. citeturn11view3

### FHIR na prática: quando usar Condition, Observation e FamilyMemberHistory

A documentação do FHIR ajuda bastante aqui. `Observation` é o recurso central para **name/value assertions** e avaliações pontuais, inclusive clinical findings; `Condition` é para condição, problema, diagnóstico ou preocupação clínica que “subiu de nível” e requer manejo, rastreio ou status clínico; `FamilyMemberHistory` é o recurso próprio para condições importantes em familiares. citeturn32view1turn33view1turn6search4

Para a Ebers, eu recomendo esta política:

**achados presentes em HDA / sintomas pontuais**  
Use `Observation` por padrão. O FHIR diz explicitamente que sinais e sintomas são tipicamente capturados como `Observation`, e que `Condition` deve ficar para sintomas que exigem acompanhamento prolongado, manejo ou funcionam como proxy de diagnóstico/problema. citeturn33view1turn33view3

**sintomas negados em checklist ou narrativa pontual**  
Use `Observation` ou `QuestionnaireResponse`, não `Condition`. O FHIR afirma explicitamente que, em perguntas do tipo checklist (“você está grávida?”, “tem história de hipertensão?”), uma condição ausente **não deve** ser capturada como `Condition`, e sim em `QuestionnaireResponse` ou `Observation`. citeturn34view2

**hipótese diagnóstica**  
Use `Condition` com `verificationStatus=provisional` ou `differential`, conforme o caso. O code system oficial inclui ambos. citeturn9view2

**diagnóstico confirmado**  
Use `Condition` com `verificationStatus=confirmed` e `clinicalStatus` apropriado (`active`, `inactive`, `resolved`, `remission`). citeturn9view0turn9view2turn9view3

**diagnóstico refutado**  
Use `Condition` com `verificationStatus=refuted`; o FHIR também prevê `Condition.evidence` para a evidência da refutação. citeturn34view2turn10view0

**histórico familiar**  
Use `FamilyMemberHistory`, que registra relação (`relationship`) e as condições do parente em `FamilyMemberHistory.condition.code`, com campos de início (`condition.onset[x]`) e notas quando necessário. O mapeamento oficial SNOMED↔FHIR também liga “Family history of clinical finding” a `FamilyMemberHistory`. citeturn7view3turn7view0turn7view2turn11view0

**condição passada ou resolvida**  
Use `Condition.clinicalStatus = inactive|resolved|remission` e `abatement[x]` quando a resolução/remissão puder ser datada ou descrita. citeturn9view3turn10view3

**sintoma relatado por outra pessoa**  
Se for familiar, `FamilyMemberHistory` geralmente é melhor. Se for uma observação sobre outra pessoa relevante ao contexto do paciente, `Observation.focus` pode representar que o achado é “sobre” alguém que não é o sujeito do prontuário. citeturn32view0turn6search4

### Quando não criar recurso FHIR para uma negação simples

Aqui a recomendação mais importante é pratica e conservadora: **não crie `Condition` para cada negação simples de sintoma em narrativa**, como “nega vômitos”, a menos que aquilo seja parte de um instrumento estruturado, de um checklist, de um problema previamente suspeitado/refutado ou de uma política clínica local de rastreabilidade. O próprio FHIR diz que, em geral, prontuários eletrônicos não costumam conter assertivas estruturadas de tudo o que o paciente **não** tem; e, para checklists, manda preferir `Observation`/`QuestionnaireResponse`. citeturn34view1turn34view2

Em outras palavras:

- **“NEGA VÔMITOS” em HDA narrativa**: geralmente `Observation` ausente, ou até só dado interno estruturado sem export FHIR se seu caso de uso não precisar persistir ausências pontuais.  
- **“Suspeita de TEP, depois descartado”**: `Condition` com `verificationStatus=refuted`.  
- **“Sem problemas conhecidos”**: `Condition` coded statement ou `List.emptyReason`, dependendo sua política/profile. citeturn33view0turn34view2

Também vale uma observação importante: `Observation.interpretation` **não** é a melhor forma de representar “ausente/presente” de sintoma; o elemento é descrito para avaliações categóricas como “alto/baixo/normal”. Para presença/ausência, é mais consistente usar `Observation.value[x]` em padrão booleano ou um codeable value acordado pelo profile. citeturn8view1turn8view3turn32view0

## Plano MVP e avaliação

### Arquitetura de implementação em etapas

A melhor estratégia para a Ebers é incremental.

**Etapa inicial: regras e léxico em português clínico.**  
Monte um inventário versionado de cues, pseudo-cues e terminadores. Comece com `nega`, `não`, `sem`, `ausência de`, `não apresenta`, `não refere`, `descarta`, `afebril`, `assintomático`, `indolor`, `negativo`, `sem evidência de`, `sem sinais de`. A cada falso positivo/falso negativo em produção, você atualiza essa base. Use a literatura pt-BR como semente e o seu próprio corpus como verdade operacional. citeturn15view0turn13view0turn13view3

**Etapa seguinte: escopo por sentença e janelas.**  
Antes de qualquer parser sofisticado, resolva bem os casos de sentença simples e coordenação curta. Regras do tipo “cue à esquerda nega até terminador/ponto”, “cue nega múltiplos itens coordenados por vírgula e ‘e’”, “novo verbo/discurso clínico reinicia contexto” já capturam grande parte dos casos em HDA e evolução. Isso está muito alinhado ao espírito NegEx/ConText e funciona melhor em texto clínico ruidoso do que começar pela dependência sintática. citeturn0search4turn18search11turn35search7

**Etapa seguinte: regras sintáticas locais e parsing seletivo.**  
Só depois de ter baseline forte, adicione parsing de dependências para os casos em que janelas falham: coordenação longa, elipse, “não descarta”, “sem melhora”, aposto, foco deslocado. Como há escassez de recursos de parsing clínico em pt-BR, meu conselho é usar parser apenas nos casos ambíguos, e não como motor geral. citeturn18search2turn35search0turn35search7

**Etapa seguinte: modelo supervisionado por entidade.**  
Quando você já tiver regras e um conjunto anotado interno, treine um classificador de assertion por entidade. O input deve ser algo como: sentença + entidade marcada + seção + talvez janela de contexto. Esse modelo classifica `present/absent/possible/...`. Regra serve como baseline e também como feature/teacher. No universo inglês, transformers clínicos melhoram precisamente essa camada; em pt-BR, modelos de domínio como BioBERTpt são bons candidatos de backbone. citeturn20view1turn22view0

**Etapa seguinte: LLM como validador estruturado.**  
Use LLM apenas em casos de baixa confiança, conflito entre regras e modelo, ou necessidade de justificar JSON final com spans e evidência. O prompt deve exigir: entidade, evidência literal, offsets e status fechado em enum. Se o LLM sugerir conceito sem span ancorado, descarte. Benchmarks recentes sugerem que LLMs finos podem ser fortes, mas o custo, a latência e a inferioridade de modelos gerais frente a modelos clínicos menores fazem deles uma camada de exceção, não de base. citeturn19view1turn29view0

Uma pseudoestrutura de serviço ficaria assim:

```text
for sentence in chunk.sentences:
    spans = entity_extractor(sentence)              # só spans ancorados
    context_hits = cue_matcher(sentence)            # negação, hipótese, histórico, família...
    entities = apply_scope_rules(spans, context_hits)
    entities = apply_local_syntactic_rules(entities, sentence)
    entities = assertion_classifier(entities, sentence, section)
    entities = confidence_calibration(entities)

all_entities = merge_entities_across_sentences(entities)
all_entities = snomed_candidate_generation(all_entities)
all_entities = snomed_selection(all_entities)       # sem alterar assertion
all_entities = fhir_mapper(all_entities)            # usa assertion para escolher recurso/campos
all_entities = human_review_gate(all_entities)
```

Essa decomposição separa as três coisas que hoje estão excessivamente misturadas no seu pipeline: **extração de entidade**, **classificação de status** e **codificação terminológica**. É exatamente essa separação que reduz hallucination terminológica como `Nausea` quando o texto só traz `VÔMITOS`. citeturn11view3turn31view0turn29view0

### Métricas que realmente importam

Você não deve medir só “acertou o conceito”. Precisa medir conceito **e** status.

Eu usaria este painel:

- **entity precision / recall / F1**: span correto e tipo semântico aceitável.
- **assertion accuracy**: rótulo correto de `present/absent/possible/...` por entidade já detectada.
- **negated F1**: F1 específico para entidades com `assertion_status=absent`.
- **critical false positive**: conceito negado salvo como presente.
- **critical false negative**: conceito presente salvo como negado.
- **hallucination rate**: proporção de conceitos retornados sem span textual ancorado.
- **scope error rate**: cue correto, mas entidade escopada errada.
- **review rate**: percentual encaminhado para revisão humana.
- **post-review yield**: quantos itens de baixa confiança de fato eram erro material.

Essas métricas refletem melhor o risco clínico real do que uma F1 global do pipeline. A literatura recente de assertion detection também reforça que classes minoritárias como `possible`, `hypothetical` e `conditional` são justamente onde muitos sistemas pioram; então vale medir essas classes separadamente, e não escondê-las em média geral. citeturn20view1turn19view1

### Bateria de testes em português clínico brasileiro

Para a Ebers, eu criaria uma suíte mínima assim.

```text
negação simples
- "Nega vômitos."

negação com múltiplos sintomas
- "Nega febre, vômitos e diarreia."

negação seguida de afirmação
- "Nega vômitos. Refere náuseas desde ontem."

afirmação seguida de negação
- "Refere dor abdominal. Nega febre."

incerteza
- "Quadro sugestivo de apendicite."
- "Possível foco urinário."
- "Não descarta pneumonia."

hipótese diagnóstica
- "Hipótese de colecistite aguda."
- "Em investigação para TEP."

histórico familiar
- "Mãe com diabetes mellitus."
- "História familiar de câncer de mama."

achado passado/resolvido
- "Teve febre na semana passada, atualmente afebril."
- "Dor torácica já resolvida."

paciente nega, mas familiar relata
- "Paciente nega etilismo, porém esposa refere uso diário."

abreviações médicas
- "Nega dispn., febre e VM."
- "Afebril, anictérico, acianótico."

falsos amigos semânticos
- "Sem melhora da dor"            # não é ausência de dor
- "Não descarta meningite"        # não é negação de meningite
- "Sem lesão, exceto escoriação"  # terminador/exceção
- "Dor não relacionada à alimentação"  # nega relação causal, não dor
- "Teste para influenza negativo" # ausência de doença? ou apenas teste negativo? depende do contexto

experienciador não paciente
- "Pai tabagista."
- "Cuidadora com lombalgia, sem conseguir auxiliar ADLs."

planejamento/condição
- "Se apresentar febre, retornar ao PS."
- "Endoscopia programada."
```

O valor dessa suíte é duplo: ela vira benchmark de regressão do pipeline e guia de refinamento do léxico/pseudo-cues/terminadores. Vários desses fenômenos já aparecem como problemas canônicos na literatura de negação/escopo e de contexto explícito. citeturn15view0turn18search11turn11view2

### Riscos clínicos e mitigação

O risco mais perigoso é **achado negado salvo como presente**. Isso pode inflar fenotipagem, triagem, telas de resumo clínico, cohort selection e eventualmente decisão clínica assistida. O segundo risco forte é o inverso: **achado presente salvo como negado**, o que pode mascarar sintoma relevante. O terceiro risco é **hallucination ontológica** — conceito não mencionado entrar porque o linking “expandiu demais”. citeturn11view3turn31view0

As mitigações mais objetivas são:

- só permitir SNOMED final para spans ancorados no texto;
- exigir `evidence_sentence` e offsets em toda entidade;
- bloquear export FHIR automático quando `assertion_status` for incerto/ambíguo;
- enviar para revisão humana casos com conflito entre regra e classificador;
- versionar léxico e regras;
- manter suíte de regressão clínica por fenômeno, não só por documento;
- medir separadamente os erros críticos de `absent→present` e `present→absent`. citeturn19view1turn29view0turn31view0

## Referências prioritárias e perguntas em aberto

### Referências principais para pesquisar primeiro

Se eu tivesse de selecionar um conjunto mínimo e realmente útil para orientar implementação, seria este:

- **Chapman et al., NegEx** — a base do raciocínio por gatilho e pseudo-gatilho. citeturn0search4
- **Harkema et al., ConText** — o salto de negação para assertion/context completo. citeturn18search1turn18search11
- **pyConTextNLP** — referência prática de implementação do modelo ConText em Python. citeturn17search0turn17search5
- **medSpaCy** — ecossistema aplicável a pipeline clínico, com alerta de que português não vem pronto. citeturn16view2turn16view3
- **Dalloux et al. 2021** — trabalho-chave para negação e escopo em português brasileiro biomédico/clínico. citeturn12view3turn15view0
- **SemClinBr** — principal recurso pt-BR disponível, com anotações, dicionários de negação e abreviações. citeturn12view4turn13view0turn13view3
- **SNOMED CT Context Representation Guide** — para modelar ausência, história, família e contexto semântico corretamente. citeturn11view1turn31view0turn11view0
- **FHIR Condition / Observation / FamilyMemberHistory** — para decidir quando exportar como Observation, Condition ou FamilyMemberHistory, e quando não exportar. citeturn33view1turn34view2turn7view0turn32view1

### Perguntas técnicas que você ainda precisa responder antes de implementar

Há algumas decisões de produto/engenharia que você ainda precisa fechar, porque mudam bastante a solução.

A primeira é: **qual é a unidade operacional da Ebers para export FHIR?** Se o foco é HDA e sintomas pontuais, `Observation` como padrão faz sentido. Se o foco é problema clínico longitudinal, você vai promover mais itens para `Condition`. O FHIR permite ambos, mas a política precisa ser explícita. citeturn33view1turn33view3

A segunda é: **você quer capturar apenas current patient findings no MVP, ou já quer histórico, família e hipótese completos?** Se quiser tudo de saída, o escopo cresce muito. Eu faria por ondas: `present/absent/current/patient` primeiro; depois `possible/hypothetical`; depois `historical/family/other experiencer`. Isso segue a curva de complexidade real do problema. citeturn18search1turn19view1

A terceira é: **vocês têm acesso recorrente a um corpus interno para anotação humana?** Se sim, vale desde já construir um conjunto ouro pequeno, mas rigoroso, em cima dos fenômenos críticos da sua operação. Se não, o MVP deve ficar ainda mais rule-based no começo, aproveitando SemClinBr e o corpus de anafilaxia como referência metodológica. citeturn12view4turn23view0

A quarta é: **qual o nível de permissividade para ontological expansion?** Minha recomendação é quase zero no começo: nenhum conceito entra se não tiver span ancorado. Relações semânticas e candidatos SNOMED podem expandir, mas a saída principal não. Isso é a forma mais simples de matar o seu caso de `Nausea` não mencionado. Essa é uma recomendação de engenharia derivada do comportamento default de SNOMED/FHIR e da necessidade de assertion por entidade. citeturn11view3turn31view0

A quinta é: **como vocês vão calibrar confiança?** Você precisa de política clara para marcar `requires_human_review = true`, por exemplo quando houver: cue conflitante, escopo cruzando sentença, entidade descontínua, linguagem extremamente abreviada, divergência regra × classificador, ou ausência de candidato SNOMED aceitável. Sem esse gate, o sistema tende a parecer “mais automático” do que clinicamente é seguro. citeturn19view1turn35search7

A recomendação final, portanto, é simples e forte: **trate assertion/context como uma etapa clínica de primeira classe, e não como “metadado opcional” do conceito**. Na Ebers, a entidade correta não é “Vomiting”; é “Vomiting + absent + current + patient + explicit evidence”. Quando você modela assim, SNOMED e FHIR deixam de ser fonte de erro e passam a ser camada de interoperabilidade. citeturn31view0turn11view0turn34view2