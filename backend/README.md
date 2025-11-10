# EBERS
# Pipeline Geral

**Ingest → Segment → Normalizar**
---
![alt text](image-5.png)
# Pipeline de Processamento Clínico - Exemplo SNOMED

## 1. Input Node

**Função:** `input_node`  
**Objetivo:** apenas validar se o arquivo existe e carregar o caminho.

**Input:**
```json
{
  "file_path": "data/test/input/R104 - ( Dor abdominal e pelvica ).txt"
}
```

**Output:**
```json
{
  "file_path": "data/test/input/A419 - ( Outras septicemias ) Septi.txt"
}
```
## 2. Ingest & Segment Node

**Função:** `ingest_and_segment`  
**Objetivo:** limpar o texto e dividir em chunks semânticos (~uma frase clínica cada).

**Observação:** antes de dividir em chunks, o texto é **pré-processado**: removidas quebras de linha desnecessárias, espaços extras, padronizadas algumas abreviações e caracteres estranhos. Esse texto limpo é salvo em `clean_text_path`.

| Texto Pré-processado (antes de chunk)                                                                                                                                                                                                                               | Chunk Gerado                                                                                                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| "Paciente com adenocarcinoma de próstata com progressão óssea e linfonodal, com várias internações recentes por infecção de trato urinário. Apresenta rebaixamento do nível de consciência, cefaleia a esclarecer e sinais de má perfusão periférica na chegada." | "Paciente com adenocarcinoma de próstata com progressão óssea e linfonodal, com várias internações recentes por infecção de trato urinário."                                               |
| ""                                                                                                                                                                                                                                                                  | "Apresenta rebaixamento do nível de consciência, cefaleia a esclarecer e sinais de má perfusão periférica na chegada."                                                                     |
| "Em um primeiro momento aventada hipótese de metástase cerebral, iniciado corticoterapia, porém TC crânio c/c demonstra hipodensidade sugestiva de AVCi recente em múltiplos territórios. TOAST em investigação (embólico?)."                                     | "Em um primeiro momento aventada hipótese de metástase cerebral, iniciado corticoterapia, porém TC crânio c/c demonstra hipodensidade sugestiva de AVCi recente em múltiplos territórios." |
| ""                                                                                                                                                                                                                                                                  | "TOAST em investigação (embólico?)."                                                                                                                                                       |
| "Evolui com LRA provavelmente pós-renal após tracionar nefrostomia esquerda, repassada dia 29/08 pela equipe da urologia."                                                                                                                                          | "Evolui com LRA provavelmente pós-renal após tracionar nefrostomia esquerda, repassada dia 29/08 pela equipe da urologia."                                                                 |
| "Em tratamento para ITU presumida visto histórico recente, UCA com Proteus sem antibiograma por ora."                                                                                                                                                               | "Em tratamento para ITU presumida visto histórico recente, UCA com Proteus sem antibiograma por ora."                                                                                      |

**Nodo:**

```python
def ingest_and_segment(state: dict):
    clean_path = clean_text(state["file_path"])
    chunks = extract_and_split_file(clean_path, snomed_terms=[])
    return {"clean_text_path": clean_path, "chunks": chunks}
```
**Ferramentas:**
```python
def extract_and_split_file(file_path: str, snomed_terms: list, breakpoint_type="percentile", breakpoint_amount=60.0) -> list:
    ext = os.path.splitext(file_path)[1].lower()
    print("DEBUG - lendo arquivo:", file_path)
    text = ""

    if ext == ".pdf":
        with pdfplumber.open(file_path) as pdf:
            text = " ".join(page.extract_text() or "" for page in pdf.pages)
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
    else:
        raise ValueError(f"Formato de arquivo não suportado: {ext}")

    text = clean_text(text)

    embeddings = OpenAIEmbeddings()
    text_splitter = SemanticChunker(
        embeddings,
        breakpoint_threshold_type=breakpoint_type,
        breakpoint_threshold_amount=breakpoint_amount
    )

    docs = text_splitter.create_documents([text])
    chunks = [doc.page_content for doc in docs]

    # Força divisão por frases curtas (~1 sentença)
    refined_chunks = []
    for c in chunks:
        sentences = re.split(r'(?<=[.!?])\s+', c)
        refined_chunks.extend([s for s in sentences if len(s.split()) > 3])  # ignora fragmentos muito curtos

    return refined_chunks
```

```python
@tool
def clean_text(text: str) -> str:
    """Remove espaços extras e normaliza o texto."""
    return re.sub(r"\s+", " ", text).strip()
```
**Input:** estado anterior com `file_path`

**Output exemplo:**
```json
{
  "clean_text_path": "data/test/clean/paciente_adenocarcinoma.txt",
  "chunks": [
    "Paciente com adenocarcinoma de próstata com progressão óssea e linfonodal, com várias internações recentes por infecção de trato urinário.",
    "Apresenta rebaixamento do nível de consciência, cefaleia a esclarecer e sinais de má perfusão periférica na chegada.",
    "Em um primeiro momento aventada hipótese de metástase cerebral, iniciado corticoterapia, porém TC crânio c/c demonstra hipodensidade sugestiva de AVCi recente em múltiplos territórios.",
    "TOAST em investigação (embólico?).",
    "Evolui com LRA provavelmente pós-renal após tracionar nefrostomia esquerda, repassada dia 29/08 pela equipe da urologia.",
    "Em tratamento para ITU presumida visto histórico recente, UCA com Proteus sem antibiograma por ora.",
    "Hemodinamicamente estável, confuso, agitado porém em melhora após início de Diazepam visto abstinência de tabaco, eupneico em ar ambiente.",
    "CONDUTA: Aguarda holter, ecografia de vasos cervicais, novos culturais, laboratoriais de controle, solução bicarbonato conforme último CO2, TC abd aguardando.",
    "SUBJETIVO: Encontro paciente em leito de enfermaria, desacompanhado, sonolento porém desperta ao chamado, orientado em pessoa e tempo, porém desorientado em espaço, algo confuso, nega queixas, diurese por nefrostomias, evacuações presentes."
  ]
}

```

## 3. Annotate & Normalize Node

**Função:** `annotate_and_normalize`  
**Objetivo:**  
- `detect_abbreviations` → identifica doenças, procedimentos, medicamentos, sinais e sintomas. 

| Chunk Exemplo                                  | Entidades Reconhecidas                                              |
| ---------------------------------------------- | ------------------------------------------------------------------- |
| Paciente com dor torácica e febre              | dor torácica (sintoma), febre (sintoma)                             |
| Prescrição de Diazepam para agitação           | Diazepam (medicamento), agitação (sintoma)                          |
| Adenocarcinoma de próstata com metástase óssea | adenocarcinoma de próstata (doença), metástase óssea (manifestação) |

- `normalize_text` → padroniza para linguagem clínica estruturada.

| Termo Original | Expansão / Reconhecimento                      |
| -------------- | ---------------------------------------------- |
| Hb             | Hemoglobina *(abreviação)*                     |
| FA             | Fibrilação atrial *(sigla)*                    |
| ITU            | Infecção do trato urinário *(sigla)*           |
| LRA            | Lesão renal aguda *(abreviação)*               |
| AVCi           | Acidente vascular cerebral isquêmico *(sigla)* |

- A partir disso treinamos o modelo para normalização de cada frase com base nas categorias abaixo:
| Tipo                    | Exemplos                                        |
| ----------------------- | ----------------------------------------------- |
| `CODIGO_CID`            | A419, R060, R104                                |
| `SIGLA_MEDICA`          | FA, HAS, IC, LRA, ITU, AVCi, HDA, TOAST         |
| `MEDICAMENTO`           | PPTZ, Meropenem, MTX, Polimixina B, Vancomicina |
| `EXAME_LAB`             | Hb, SpO2, PAS, FC, Tmáx, EQU                    |
| `EXAME_IMAGEM`          | TC, USG, RNM, AngioTC                           |
| `CONDUTA`               | HD, QT, SVD                                     |
| `ESCALA_CLINICA`        | TOAST                                           |
| `SETOR_HOSP`            | UTI, MEI, EMER, HNSC                            |
| `PROCEDIMENTO`          | PAAF                                            |
| `FREQUENCIA`            | BID                                             |
| `HOSPITAL`              | HNSC                                            |
| `RESIDENCIA_MEDICA`     | R1, R2                                          |
| `CONSELHO_MEDICO`       | CFM                                             |
| `GENE_RESISTENCIA`      | NDM, ESBL                                       |
| `CONDUTA_TRANSFUSIONAL` | CHAD                                            |

**Nodo:** 
```python
def annotate_and_normalize(state: dict):
    annotated = detect_abbreviations(state["chunks"])
    normalized = normalize_text(annotated)
    return {"annotated_chunks": annotated, "normalized_chunks": normalized}
```
**Ferramentas:** 
```python
def detect_abbreviations(chunks: list[str]) -> list[dict]:
    """
    Função dummy para detectar entidades médicas.
    No futuro, pode usar LLM ou spaCy.
    """
    results = []
    for chunk in chunks:
        # Aqui você poderia chamar LLM ou modelo spaCy
        results.append({"chunk": chunk, "entities": []})
    return results

```
```python
def normalize_text(chunks: list[dict]) -> list[str]:
    """
    Expande siglas, corrige erros e mantém detalhes clínicos.
    Aqui você pode usar regex, dicionários de siglas ou LLM.
    """
    normalized = []
    for chunk in chunks:
        text = chunk.get("chunk", "") if isinstance(chunk, dict) else str(chunk)
        # Exemplo simples de normalização
        text = text.replace("Hb", "Hemoglobina")
        text = text.replace("FA", "Fibrilação atrial")
        normalized.append(text)
    return normalized

```

**Input:** `chunks` do node anterior

**Output exemplo:**
```json
{
  "annotated_chunks": [
    {
      "chunk": "Paciente com adenocarcinoma de próstata com progressão óssea e linfonodal...",
      "entities": ["adenocarcinoma de próstata", "progressão óssea", "linfonodal", "infecção de trato urinário"]
    },
    {
      "chunk": "Apresenta rebaixamento do nível de consciência, cefaleia a esclarecer...",
      "entities": ["rebaixamento do nível de consciência", "cefaleia", "má perfusão periférica"]
    }
  ],
  "normalized_chunks": [
    "Paciente apresenta adenocarcinoma de próstata com metástases ósseas e linfonodais, histórico de infecções urinárias recentes.",
    "Paciente apresenta alteração do nível de consciência, cefaleia, sinais de má perfusão periférica."
  ]
}
```


## 4. SNOMED Processing

**Função:** `snomed_processing`  
**Objetivo:** gerar representação SNOMED CT pós-coordenada:  
- `precoord_sn` → conceitos pré-coordenados  
- `postcoord_sn` → forma pós-coordenada  
- `validate_sn` → valida existência dos conceitos

**Nodo:**
```python
def snomed_processing(state: dict):
    precoord = precoord_sn(state["normalized_chunks"])
    postcoord = postcoord_sn(precoord)
    validated = validate_sn(postcoord)
    return {
        "precoord_chunks": precoord,
        "postcoord_chunks": postcoord,
        "validated_chunks": validated
    }

```
**Ferramentas:**
```python
def precoord_sn(chunks: list[str]) -> list[str]:
    """Transforma frases normalizadas em pré-coordenação SNOMED (sem códigos)."""
    return [f"|Chest pain (finding)| : {c}" for c in chunks]


def postcoord_sn(precoord_chunks: list[str]) -> list[str]:
    """Substitui conceitos por códigos SNOMED fictícios ou reais."""
    return [c.replace("Chest pain (finding)", "22253000 |Chest pain (finding)|") for c in precoord_chunks]


def validate_sn(postcoord_chunks: list[str]) -> list[str]:
    """Valida se conceitos e códigos SNOMED existem."""
    return postcoord_chunks  # dummy, depois pode adicionar lógica real

```
**Input:** `normalized_chunks`

**Output exemplo:**
```json
{
  "precoord_chunks": [
    "Adenocarcinoma de próstata (finding) com metástase óssea (finding), metástase linfonodal (finding)",
    "Rebaixamento do nível de consciência (finding), cefaleia (finding), má perfusão periférica (finding)"
  ],
  "postcoord_chunks": [
    "|Adenocarcinoma de próstata (finding)| : |Localização| = |Próstata|, |Disseminação| = |Óssea, Linfonodal|",
    "|Alteração do nível de consciência (finding)| : |Causa| = |Complicação de infecção urinária|, |Sinal| = |Cefaleia|, |Sinal| = |Má perfusão periférica|"
  ],
  "validated_chunks": [
    "|22253000 |Adenocarcinoma de próstata (finding)| :  |Localização| = |Próstata|, |Disseminação| = |Óssea, Linfonodal|",
    "|408729009 |Alteração do nível de consciência (finding)| : |Causa| = |Infecção do trato urinário|, |Sinal| = |Cefaleia|, |Sinal| = |Má perfusão periférica|"
  ]
}

```

## 5. Embeddings Node

**Função:** `embeddings_node`  
**Objetivo:** gerar vetores numéricos (embeddings) para cada chunk validado, para uso em busca semântica ou análise posterior.

**Node:** 

```python
def embeddings_node(state: dict):
    vectors = create_embeddings(state["validated_chunks"])
    return {"embeddings": vectors}

```
**Ferramentas:** 
```python
def create_embeddings(chunks: list[str]) -> list[list[float]]:
    """Cria embeddings vetoriais para busca semântica."""
    from langchain_openai.embeddings import OpenAIEmbeddings
    embeddings_model = OpenAIEmbeddings()
    return [embeddings_model.embed_query(chunk) for chunk in chunks]

```
**Input:** `validated_chunks` do node anterior

**Output exemplo:**
```json
{
  "embeddings": [
    [0.001, -0.123, ..., 0.567],
    [0.234, -0.111, ..., 0.432],
    [0.045, 0.078, ..., -0.321]
  ]
}
```

## 6. Concept Clinical Node

**Função:** `concept_clinical_node`  
**Objetivo:** criar uma interpretação conceitual clínica usando LLM (Large Language Model) a partir dos chunks validados, fornecendo insights sobre doenças, sinais, sintomas e tratamentos.

**Node:** 

```python
@traceable(name="ConceptClinical Node")
def concept_clinical_node(state: dict):
    analyzed = []
    for chunk in state.get("validated_chunks", []):
        prompt = prepare_prompt([], chunk, qa=False)
        result = llm.invoke(prompt).content
        analyzed.append({"chunk": chunk, "concepts": result})
    return {"clinical_results": analyzed}
```
**Ferramentas:** 
```python
def prepare_prompt(concepts: list, chunk: str, qa: bool = False) -> str:
    """
    Prepara o prompt para o LLM.

    - Para qa=False (extração de conceitos): usa SYSTEM_PROMPT com input_chunk.
    - Para qa=True (Q&A): usa SYSTEM_PROMPT_QA com input_corpus e questions_list.
    """
    if qa:
        # SYSTEM_PROMPT_QA espera 'input_corpus' e 'questions_list'
        return SYSTEM_PROMPT_QA.format(input_corpus=chunk, questions_list=concepts)
    else:
        # SYSTEM_PROMPT espera 'input_chunk'
        return SYSTEM_PROMPT.format(input_chunk=chunk)
```
```python
#agent/embeddings.py
import numpy as np
import pandas as pd
import faiss
from sentence_transformers import SentenceTransformer

embedding_model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

index = faiss.read_index("data/vector/snomed_ivf.index", faiss.IO_FLAG_MMAP)
index.nprobe = 16
concept_groups = pd.read_csv("data/vector/snomed_concepts.csv")
snomed_terms = concept_groups["term"].dropna().tolist()

def search_snomed(query: str, k: int = 5, distance_threshold: float = 0.6) -> list:
    emb = np.array(embedding_model.encode([query])).astype("float32")
    D, I = index.search(emb, k)
    results = []

    for idx, dist in zip(I[0], D[0]):
        if dist <= distance_threshold:
            results.append(concept_groups.iloc[idx].to_dict())

    if not results and len(I[0]) > 0:
        results.append(concept_groups.iloc[I[0][0]].to_dict())
    return results
```
**Input:** `validated_chunks` ou `embeddings` do node anterior

**Output exemplo:**
```json
{
  "clinical_results": [
    {
      "chunk": "|22253000 |Adenocarcinoma de próstata (finding)| :  |Localização| = |Próstata|, |Disseminação| = |Óssea, Linfonodal|",
      "concepts": "Doença maligna, progressão óssea e linfonodal, histórico de infecção urinária"
    },
    {
      "chunk": "|408729009 |Alteração do nível de consciência (finding)| : |Causa| = |Infecção do trato urinário|, |Sinal| = |Cefaleia|, |Sinal| = |Má perfusão periférica|",
      "concepts": "Alteração neurológica, cefaleia, má perfusão periférica"
    }
  ]
}

```

## 7. Evaluation Node

**Função:** `evaluation_node`  
**Objetivo:** avaliar resultados de Q&A ou métricas de qualidade.

**Node:** 

```python
@traceable(name="Evaluation Node")
def evaluation_node(state: dict):
    qna_results = state.get("qna_results", [])
    metrics = evaluate_results(qna_results)
    return {"metrics": metrics}

```
**Ferramentas:** 
```python
def evaluate_results(results: list) -> dict:
    """Avalia resultados de Q&A, calculando total, nulos e tempo de execução."""
    import time
    start = time.time()
    total = sum(len(r.get("qna", [])) for r in results)
    null_count = sum(1 for r in results for q in r.get("qna", []) if "Não mencionado" in q["resposta"])
    return {
        "total": total,
        "nulos": null_count,
        "ratio_nulos": null_count / total if total > 0 else 0,
        "tempo_execucao": time.time() - start
    }
```
**Output exemplo:**
```json
{
  "metrics": {
    "total": 12,
    "nulos": 0,
    "ratio_nulos": 0.0,
    "tempo_execucao": 2.35
  }
}

```

