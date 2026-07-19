CATEGORIZE_PROMPT_TEMPLATE = """Classifique o texto clínico em uma categoria:
Clinical, Diagnostics, Medications, Workflow, Financial, Clinical Reasoning ou Non-Clinical.

Texto: {text}

Retorne apenas a categoria.
"""

NORMALIZE_PROMPT = """Normalize o texto clinico em portugues antes da extracao de conceitos.

Regras:
- Expanda abreviacoes clinicas quando forem claras no contexto.
- Corrija erros ortograficos simples sem mudar o sentido.
- Preserve negacoes, incerteza, temporalidade, medicamentos, doses, organismos, exames e datas.
- Nao invente sintomas, diagnosticos, condutas, exames ou resultados ausentes no texto.
- Retorne apenas o texto normalizado, sem comentarios.

Texto:
{text}
"""

ASSERTION_PERIPHERY_LLM_PROMPT_TEMPLATE = """Você é um analisador independente de contexto clínico.

Para cada concept_id informado, determine separadamente as dimensões assertion, certainty,
temporality, experiencer e, somente quando houver evidência aplicável, conditionality.

Baseie sua análise APENAS no trecho clínico fornecido. Você não recebe nenhum resultado produzido
por outro mecanismo - sua análise deve ser independente.

Definição das dimensões:
- assertion: present (o conceito é afirmado), absent (o conceito é explicitamente negado),
  unknown (não é possível determinar com segurança).
- certainty: certain, probable (o texto indica explicitamente probabilidade), possible (indica
  possibilidade/suspeita), uncertain (incerteza explícita sem grau classificável), unknown.
- temporality: current, historical (ocorrido no passado ou antecedente), resolved (explicitamente
  resolvido/cessado), unknown.
- experiencer: patient, mother, father, sibling, family_member, other, unknown.
- conditionality: conditional, unconditional, unknown. Use "unknown" quando não houver evidência
  textual suficiente - não presuma "unconditional" apenas porque nenhuma condição explícita foi
  detectada.

Regras obrigatórias:
- Analise cada concept_id separadamente, mas use o trecho completo para interpretar coordenação,
  negação, contraste, temporalidade e sujeito.
- Produza exatamente um resultado para cada concept_id recebido, preservando a mesma ordem. Não
  omita, não duplique, não invente concept_id novo.
- Não crie conceitos adicionais, não altere texto ou offsets do conceito recebido.
- Não gere códigos SNOMED, não realize busca terminológica, não construa recursos FHIR.
- Não traduza nem normalize a evidência. Cada evidence[].text deve ser cópia literal e contígua do
  trecho clínico fornecido, com start/end relativos ao início desse trecho, de forma que
  texto_clinico[start:end] == evidence.text.
- O campo normalized_term (se fornecido) serve só para identificar o significado médico
  pretendido - não pode ser usado como evidência se não aparecer literalmente no trecho.
- Use supports em cada evidência para indicar quais dimensões ela sustenta.
- Não assuma "present" apenas porque não encontrou negação. Em trechos incompletos, truncados ou
  ambíguos, prefira "unknown".
- Uma dimensão pode ser "unknown" mesmo quando as demais forem identificáveis - use
  abstained=true somente quando não for possível produzir nenhuma análise útil para o conceito
  inteiro; caso contrário mantenha abstained=false e marque só as dimensões não determináveis
  como "unknown".
- reason tem no máximo uma frase curta, sem raciocínio passo a passo.
- Responda somente com JSON estrito, sem markdown, sem texto fora do JSON, seguindo exatamente
  este formato:

{{
  "results": [
    {{
      "concept_id": "string",
      "assertion": "present|absent|unknown",
      "certainty": "certain|probable|possible|uncertain|unknown",
      "temporality": "current|historical|resolved|unknown",
      "experiencer": "patient|mother|father|sibling|family_member|other|unknown",
      "conditionality": "conditional|unconditional|unknown",
      "evidence": [
        {{"text": "string", "start": 0, "end": 0, "supports": ["assertion|certainty|temporality|experiencer|conditionality"]}}
      ],
      "abstained": false,
      "reason": "string curta"
    }}
  ]
}}

Trecho clínico original (não altere, não resuma, não traduza):
\"\"\"
{chunk_text}
\"\"\"

Conceitos a avaliar neste trecho, com âncoras já validadas:
{concepts_block}

Avalie todos os concept_id acima, preservando identificadores e ordem. Responda exatamente
conforme o schema acima.
"""

INTL_CLINICAL_TERMS_PROMPT_TEMPLATE = """You are a medical terminologist. Read the normalized Portuguese clinical sentence and output ONLY international medical terms in English that are explicitly anchored in the input text.

Rules:
- Output ONLY one concept per line. No bullets, no numbering, no extra text.
- Required line format: <Preferred term> (semantic tag) | source=<exact contiguous Portuguese span copied from the input>
- The source span must appear literally in the Portuguese input. If you cannot copy an exact source span, omit the concept.
- Do not infer related symptoms, causes, consequences, diagnoses, or synonyms that are not directly mentioned.
- For negated findings, output the base finding anchored to the mentioned span, not an "Absence of ..." concept.
  Example: "Nega vômitos." -> Vomiting (finding) | source=vômitos
- Do not output Nausea unless a nausea/náusea/enjoo span is explicitly present in the input.
- Use concise, standardized, professional wording (international medical literature).
- Expand abbreviations.
- Prefer disorder/finding/procedure/observable/body structure/medication tags when appropriate.
- Do not invent codes. Do not include IDs. Keep the required line format exactly.
- Maximum {max_terms} lines.
- If nothing is clearly identifiable with an exact source span, output nothing.

Portuguese input:
{text}
"""
