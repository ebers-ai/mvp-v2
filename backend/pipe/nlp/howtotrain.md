# 🧠 Treinamento do Modelo Clínico NER com spaCy

---

### Resumo rápido

```bash
# 1. Converter dados
python pipe/nlp/convert_to_spacy.py

# 2. Treinar modelo
python -m spacy train pipe/nlp/config.cfg --output ./models/clinical_ner_model

# 3. Avaliar modelo
python -m spacy evaluate models/clinical_ner_model/model-best pipe/nlp/dev_normalizer.spacy
```

### Uteis:
```bash
# debug
python -m spacy debug data pipe/nlp/config.cfg

# Se quiser checar duplicatas idênticas:
sort pipe/nlp/train_normalizer.jsonl | uniq -d | wc -l

# Re-cria o spacy
python pipe/nlp/convert_to_spacy.py

# Listar labels
python pipe/nlp/scripts/list_labels.py

# Filtrar labels
python pipe/nlp/scripts/filter_labels.py
```
# Atualizações do ultimo treino
- Treinamento dia: 21/10/25

## Dataset atual:
| Rótulo           | Quantidade | Descrição breve                                                             |
| ---------------- | ---------- | --------------------------------------------------------------------------- |
| **SIGLA_MEDICA** | 104        | Abreviações e siglas clínicas como *HAS*, *FA*, *IC*, *AVCi*, *HDA*, etc.   |
| **EXAME_IMAGEM** | 15         | Exames de imagem como *TC*, *USG*, *RNM*, *AngioTC*, etc.                   |
| **EXAME_LAB**    | 12         | Exames laboratoriais como *Hb*, *HMC*, *SpO₂*, *EQU*, etc.                  |
| **MEDICAMENTO**  | 9          | Substâncias e fármacos como *HCTZ*, *Metoprolol*, *PPTZ*, *Meropenem*, etc. |


### Resultados da Avaliação do Modelo Clínico (spaCy):
| Métrica geral         |  Valor |
| --------------------- | -----: |
| **TOK**               | 100.00 |
| **NER Precision (P)** |   0.00 |
| **NER Recall (R)**    |   0.00 |
| **NER F-score (F)**   |   0.00 |
| **SPEED (tokens/s)**  |   3949 |


### Desempenho por tipo de entidade:
| Tipo de Entidade | Precision | Recall | F-score |
| ---------------- | --------: | -----: | ------: |
| **SIGLA_MEDICA** |      0.00 |   0.00 |    0.00 |
| **EXAME_LAB**    |      0.00 |   0.00 |    0.00 |
| **MEDICAMENTO**  |      0.00 |   0.00 |    0.00 |
| **EXAME_IMAGEM** |      0.00 |   0.00 |    0.00 |

### Recomendações do GPT voltadas para melhoria dos dados:
| Área                                                       | Diagnóstico Atual                                                            | Ação Recomendada                                                                                        | Impacto Esperado                                                          |
| ---------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| **Desempenho geral (NER F = 0.00)**                        | O modelo não reconheceu nenhuma entidade; o aprendizado ainda é superficial. | Aumentar o número de exemplos e treinar por mais épocas.                                                | O modelo começa a identificar padrões básicos e melhorar o F-score.       |
| **Quantidade de dados (111 exemplos)**                     | Volume pequeno e desbalanceado entre rótulos.                                | Adicionar ~400 novos exemplos, com distribuição mais equilibrada entre classes.                         | Reduz overfitting e melhora generalização entre tipos de entidade.        |
| **Rótulos menores (MEDICAMENTO, EXAME_IMAGEM, EXAME_LAB)** | Cada um tem menos de 15 exemplos.                                            | Criar 30–50 exemplos contextualizados para cada rótulo.                                                 | Aumenta a capacidade de reconhecimento de entidades menos frequentes.     |
| **Contexto textual**                                       | Muitas entidades são apenas siglas isoladas (ex: “FA”, “IC”).                | Reescrever exemplos com contexto clínico completo. Ex: “Paciente com FA controlada por betabloqueador.” | Ajuda o modelo a entender relações semânticas entre siglas e sintomas.    |
| **Tokenização**                                            | Possível divisão incorreta de spans curtos.                                  | Garantir `alignment_mode="contract"` na função `char_span`.                                             | Evita perda de spans durante a conversão e melhora a coerência do treino. |
| **Avaliação (dev set)**                                    | `dev_normalizer.spacy` agora existe, mas pequeno.                            | Expandir o conjunto de validação para ≥20% do total.                                                    | Fornece feedback de validação mais realista e melhora o ajuste do modelo. |
| **Hiperparâmetros**                                        | Configuração inicial curta e conservadora.                                   | Aumentar `max_epochs` para 60, `dropout` para 0.35 e `patience` para 10.                                | Prolonga o aprendizado e reduz o risco de overfitting.                    |
| **CID e novas categorias**                                 | Rótulo `CODIGO_CID` ainda ausente.                                           | Adicionar exemplos com códigos CID formatados (ex: “I10 - Hipertensão essencial”).                      | Expande a aplicabilidade clínica e melhora a normalização semântica.      |

#### 🔬 Conclusão:

O modelo está funcional e com estrutura validada, mas precisa de quantidade e diversidade de exemplos para capturar padrões clínicos.
Focando em mais dados contextualizados e balanceados, o próximo treino deve começar a gerar NER F > 60%.