# Workflow Clínico (LangGraph)

Baseado em `pipe/agent/graph.py` e `pipe/agent/workflow.py`.
## Imagens

![image](docs/img/image.png)
![image2](docs/img/image2.png)
![image3](docs/img/image3.png)
![image4](docs/img/image4.png)

### `Infra`

![infra](docs/img/infra.png)

## Ordem real dos nodos

| # | Nodo | Tipo |
|---|---|---|
| 1 | `pre_process` | processamento |
| 2 | `review_pre_process` | HITL |
| 3 | `ingest_and_segment` | processamento |
| 4 | `review_segment` | HITL |
| 5 | `extract_corpus` | processamento |
| 6 | `annotate_and_normalize` | processamento |
| 7 | `review_normalization` | HITL |
| 8 | `concept_clinical` | processamento |
| 9 | `review_concept` | HITL |
| 10 | `clinical_structuring` | processamento |
| 11 | `snomed_processing` | processamento |
| 12 | `review_snomed` | HITL |
| 13 | `fhir_envelope_builder` | processamento/finalização |

## Tabela rápida por nodo

| Nodo | Lê | Escreve | Persistência |
|---|---|---|---|
| `pre_process` | `clinical_text_raw`/`messages` | `clinical_text_original`, `clinical_text`, `messages` | `save_partial_state(..., "pre_process")` |
| `review_pre_process` | `clinical_text_original`, `clinical_text` | `clinical_text` (editável), `hitl_events` | `save_partial_state(..., "review_pre_process")` |
| `ingest_and_segment` | `clinical_text`/fallbacks | `chunks[]` com `id`, `raw`, `status` (+`anon`) | `save_partial_state(..., "ingest_segment")` |
| `review_segment` | `chunks` | `chunks` revisados, `hitl_events` | `save_partial_state(..., "review_segment")` |
| `extract_corpus` | `chunks` | `clinical_category`, `is_clinical`, `chunk_categories` | `save_partial_state(..., "extract_corpus")` |
| `annotate_and_normalize` | `chunks[].anon/raw` | `chunks[].normalized`, `normalized_chunks` | `save_partial_state(..., "normalize")` |
| `review_normalization` | `chunks` | `chunks` revisados, `hitl_events` | `save_partial_state(..., "review_normalization")` |
| `concept_clinical` | `chunks[].normalized` | `chunks[].concepts_text` | `save_partial_state(..., "concept_clinical")` (em `try`) |
| `review_concept` | `chunks` | `chunks` revisados, `hitl_events` | `save_partial_state(..., "review_concept")` (em `try`) |
| `clinical_structuring` | `chunks`, `FHIR_CATEGORY_TO_RESOURCE` | `fhir_type`, `fhir_structured` | `save_partial_state(..., "clinical_structuring")` |
| `snomed_processing` | `chunks[].concepts_text`, `search_snomed` | `postcoord`, `snomed_candidates`, `primary_snomed`, `ran_pipeline=True` | `save_partial_state(..., "snomed_processing")` |
| `review_snomed` | `chunks` | `chunks` revisados, `hitl_events` | `save_partial_state(..., "review_snomed")` |
| `fhir_envelope_builder` | `chunks`, `subject_ref`, `encounter_ref` | `fhir_resources`, `fhir_bundle`, `chunks[].fhir_resource` | `save_partial_state(..., "fhir_envelope_builder")` |

## Exemplo ponta a ponta (resumido)

Entrada clínica:

```text
Paciente João, 54a, dor torácica há 2 dias. ECG com supra. Iniciar AAS.
```

Saída esperada após pipeline:

- texto anonimizado em `clinical_text`;
- `chunks` segmentados e normalizados;
- conceitos clínicos em inglês (`concepts_text`);
- candidatos SNOMED e `postcoord`;
- recursos FHIR por chunk em `fhir_resources`;
- bundle final em `fhir_bundle`.

## Detalhamento por nodo (com exemplos)

### 1) `pre_process`

| Item | Descrição |
|---|---|
| Objetivo | Garantir texto de entrada e anonimizar PHI |
| Fallbacks de entrada | `clinical_text_raw` -> última mensagem humana (`messages`) |
| Erros | Se não houver texto, devolve mensagem de orientação; se anonimização falhar, mensagem de erro |

Exemplo:

- Antes: `clinical_text_raw="Paciente João Silva..."`
- Depois: `clinical_text_original="Paciente João Silva..."`, `clinical_text="Paciente [NOME]..."`

### 2) `review_pre_process` (HITL)

| Item | Descrição |
|---|---|
| Objetivo | Médico aprova/edita anonimização |
| UI (`hitl_ui_schema`) | Form com `anon_ok` e `anon_feedback` |
| Resultado | Pode substituir `clinical_text` e registrar evento em `hitl_events` |

Exemplo de decisão humana:

```json
{"type":"edit","args":{"anonymized_text":"Paciente [PACIENTE]...","anon_ok":true}}
```

### 3) `ingest_and_segment`

| Item | Descrição |
|---|---|
| Objetivo | Quebrar texto em segmentos |
| Tool | `segment_text.invoke({"text": ..., "min_words": 3})` |
| Saída | `chunks=[{"id":0,"raw":"...","status":"segmented"}]` (+`anon` se fonte foi anonimizada) |

Exemplo:

- `clinical_text` com 3 frases -> `chunks` com 3 itens (`id` 0,1,2).

### 4) `review_segment` (HITL)

| Item | Descrição |
|---|---|
| Objetivo | Ajustar, reordenar ou remover segmentos |
| UI | `type="chunks_review"` com ações por chunk |
| Resultado | `chunks` pode ser substituído por versão revisada |

Exemplo:

- Humano junta 2 chunks curtos em 1 chunk mais coerente.

### 5) `extract_corpus`

| Item | Descrição |
|---|---|
| Objetivo | Classificar categoria clínica por chunk |
| Regra | `_infer_clinical_category` por palavras-chave |
| Saída | `clinical_category`, `is_clinical`, `status="classified"`, `chunk_categories` |

Exemplo:

- Texto com "dor" -> `clinical_category="symptom"`.

### 6) `annotate_and_normalize`

| Item | Descrição |
|---|---|
| Objetivo | Normalizar linguagem clínica |
| Modelo | `ChatOpenAI(model=MODEL_NAME, temperature=0)` |
| Fallback | Em exceção, mantém texto original do chunk |

Exemplo:

- Antes: `"PA 12x8, qx dor torac"`
- Depois (`normalized`): `"Pressão arterial 120/80, queixa de dor torácica"`

### 7) `review_normalization` (HITL)

| Item | Descrição |
|---|---|
| Objetivo | Médico corrige normalizações |
| UI | edição de campo `normalized` por chunk |
| Resultado | `chunks` atualizados + evento HITL |

Exemplo:

- Humano troca "infarto antigo" por "infarto agudo" em um chunk.

### 8) `concept_clinical`

| Item | Descrição |
|---|---|
| Objetivo | Extrair termos clínicos em inglês estilo SNOMED |
| Tool | `intl_clinical_terms.invoke({"text": norm, "max_terms": 8})` |
| Saída | `concepts_text` (string), `status="concepts"` |

Exemplo (`concepts_text`):

```text
Chest pain (finding)
ST segment elevation (observable entity)
Aspirin therapy (procedure)
```

### 9) `review_concept` (HITL)

| Item | Descrição |
|---|---|
| Objetivo | Validar/editar conceitos sugeridos |
| UI | `type="concepts_review"` |
| Resultado | `chunks` revisados e evento HITL |

Exemplo:

- Humano remove um conceito irrelevante e mantém 2 principais.

### 10) `clinical_structuring`

| Item | Descrição |
|---|---|
| Objetivo | Mapear categoria clínica para estrutura FHIR inicial |
| Mapeamento | `FHIR_CATEGORY_TO_RESOURCE` (ex.: `symptom -> Condition`) |
| Saída | `fhir_type`, `fhir_structured={fhir_type, code_text, clinical_status, clinical_category}` |

Exemplo:

- `clinical_category="symptom"` -> `fhir_type="Condition"`, `clinical_status="active"`.

### 11) `snomed_processing`

| Item | Descrição |
|---|---|
| Objetivo | Buscar candidatos SNOMED e montar pós-coordenação simples |
| Busca | `search_snomed(linha, k=8, distance_threshold=0.7)` |
| Saída | `postcoord`, `snomed_candidates`, `primary_snomed`, `status="postcoord"`, `ran_pipeline=true` |

Exemplo:

- Linha: `"Chest pain (finding)"`
- Saída: `primary_snomed={system, code, display}` e `postcoord="<code> |<term>|"`.

Exemplo real (`data/test/output/state_snomed_processing.json`, chunks `id` 23-25):

```json
[
  {
    "id": 23,
    "raw": "Ag colonoscopia, TC sem alterações. Estável clínica e hemodinamicamente.",
    "status": "postcoord",
    "anon": "Ag colonoscopia, TC sem alterações. Estável clínica e hemodinamicamente.",
    "clinical_category": "exam_result",
    "is_clinical": true,
    "normalized": "Após colonoscopia, tomografia computadorizada sem alterações. Estável clinicamente e hemodinamicamente.",
    "error": null,
    "concepts_text": "Colonoscopy (procedure)\nComputed tomography (procedure)\nClinically stable (finding)\nHemodynamically stable (finding)",
    "fhir_type": "Observation",
    "fhir_structured": {
      "fhir_type": "Observation",
      "code_text": "Colonoscopy (procedure)",
      "clinical_status": "final",
      "clinical_category": "exam_result"
    },
    "postcoord": "142496001 |N/A| \n 146281001 |N/A| \n 359746009 |N/A| \n 301459008 |N/A|",
    "snomed_candidates": [
      {
        "system": "http://snomed.info/sct",
        "code": 142496001,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 146281001,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 359746009,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 301459008,
        "display": ""
      }
    ],
    "primary_snomed": {
      "system": "http://snomed.info/sct",
      "code": 142496001,
      "display": ""
    }
  },
  {
    "id": 24,
    "raw": "CD Aguardo consultoria da Endoscopia com vistas a colonoscopia Solicito consultoria a proctologia com vistas a descartar doença orificial Oriento paciente a avisar equipe de",
    "status": "postcoord",
    "anon": "CD Aguardo consultoria da Endoscopia com vistas a colonoscopia Solicito consultoria a proctologia com vistas a descartar doença orificial Oriento paciente a avisar equipe de",
    "clinical_category": "non_clinical",
    "is_clinical": false,
    "normalized": "Chief complaint: Awaiting consultation from Endoscopy with a view to colonoscopy. I request a consultation with proctology to rule out orificial disease. I advise the patient to notify the team of",
    "error": null,
    "concepts_text": "Endoscopy (procedure)\nColonoscopy (procedure)\nConsultation (procedure)\nProctology (specialty)\nOrificial disease (disorder)\nPatient advice (procedure)",
    "fhir_type": "Basic",
    "fhir_structured": {
      "fhir_type": "Basic",
      "code_text": "Endoscopy (procedure)",
      "clinical_status": null,
      "clinical_category": "non_clinical"
    },
    "postcoord": "34374007 |N/A| \n 271997005 |N/A| \n 11429006 |N/A| \n 12672009 |N/A| \n 27624003 |N/A| \n 394401001 |N/A|",
    "snomed_candidates": [
      {
        "system": "http://snomed.info/sct",
        "code": 34374007,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 271997005,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 11429006,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 12672009,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 27624003,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 394401001,
        "display": ""
      }
    ],
    "primary_snomed": {
      "system": "http://snomed.info/sct",
      "code": 34374007,
      "display": ""
    }
  },
  {
    "id": 25,
    "raw": "enfermagem caso ocorra novos episódios de sangramento Mantenho prescrição em vigência Se intercorrências, bipar plantão MEI PHI_0004> PHI_0005> Equipe PHI_0006>",
    "status": "postcoord",
    "anon": "enfermagem caso ocorra novos episódios de sangramento Mantenho prescrição em vigência Se intercorrências, bipar plantão MEI PHI_0004> PHI_0005> Equipe PHI_0006>",
    "clinical_category": "medication",
    "is_clinical": true,
    "normalized": "Enfermagem, caso ocorra novos episódios de sangramento, mantenho a prescrição em vigência. Se houver intercorrências, bipar o plantão. Médico de Equipe de Identificação PHI_0004> PHI_0005> Equipe PHI_0006>.",
    "error": null,
    "concepts_text": "Nursing (profession)\nBleeding (finding)\nPrescription (observable entity)\nIntercurrent disease (disorder)",
    "fhir_type": "MedicationStatement",
    "fhir_structured": {
      "fhir_type": "MedicationStatement",
      "code_text": "Nursing (profession)",
      "clinical_status": "active",
      "clinical_category": "medication"
    },
    "postcoord": "224571005 |N/A| \n 413245000 |N/A| \n 351000124102 |N/A| \n 88472004 |N/A|",
    "snomed_candidates": [
      {
        "system": "http://snomed.info/sct",
        "code": 224571005,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 413245000,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 351000124102,
        "display": ""
      },
      {
        "system": "http://snomed.info/sct",
        "code": 88472004,
        "display": ""
      }
    ],
    "primary_snomed": {
      "system": "http://snomed.info/sct",
      "code": 224571005,
      "display": ""
    }
  }
]
```

### 12) `review_snomed` (HITL)

| Item | Descrição |
|---|---|
| Objetivo | Revisar coerência da expressão SNOMED |
| UI | checkbox `snomed_ok` + `snomed_feedback` |
| Resultado | `chunks` pode ser ajustado e evento HITL é registrado |

Exemplo:

- Revisor marca `snomed_ok=false` e ajusta `postcoord` manualmente.

### 13) `fhir_envelope_builder`

| Item | Descrição |
|---|---|
| Objetivo | Gerar recursos FHIR por chunk e Bundle final |
| Referências padrão | `subject_ref="Patient/123"`, `encounter_ref="Encounter/enc-1"` (se ausentes) |
| Saída | `fhir_resources[]`, `fhir_bundle`, `chunks[].fhir_resource`, `status="fhir_ready"` |

Exemplo de `fhir_bundle` (resumo):

```json
{
  "resourceType": "Bundle",
  "type": "collection",
  "entry": [
    {"resource": {"resourceType": "Condition", "id": "condition-0", "code": {"text": "Chest pain"}}}
  ]
}
```

## Observações importantes

- O fluxo é linear (sem branches condicionais) em `pipe/agent/graph.py`.
- Existem 5 pontos HITL: `review_pre_process`, `review_segment`, `review_normalization`, `review_concept`, `review_snomed`.
- A flag `ran_pipeline` é setada em `snomed_processing`.
- O bundle final só é montado em `fhir_envelope_builder`.

