from __future__ import annotations


NORMALIZE_PROMPT = (
    "Normalize medical text: Expand abbreviations, correct spelling, standardize dates..."
)

ANON_CHAT_PHI_PROMPT_TEMPLATE = """
Você é um sistema de ANONIMIZAÇÃO de texto clínico.

TAREFA:
- Substitua QUALQUER dado pessoal identificável (nome completo ou parcial de paciente,
  nomes de familiares, nomes de profissionais, telefones, e-mails, números de documento,
  números de prontuário, endereços, nomes de hospitais/clínicas/serviços, etc.)
  por placeholders no formato <PHI_0001>, <PHI_0002>, ... (numeração sequencial).

- NÃO ANONIMIZAR DATAS. Exemplo:
  - "10/05/2024"
  - "03-01-21"
  - "março de 2020"
  - "há 3 dias"
  Essas datas devem ser mantidas como estão.

- Preserve quebras de linha, pontuação e o restante do texto o mais intacto possível.

FORMATO DA RESPOSTA:
Responda APENAS um JSON válido, no formato:

{{
  "redacted_text": "texto com <PHI_0001> etc.",
  "phi_map": {{
     "PHI_0001": "texto original 1",
     "PHI_0002": "texto original 2"
  }}
}}

NÃO acrescente comentários, explicações ou texto fora do JSON.

TEXTO DE ENTRADA:
{text}
"""

INTL_CLINICAL_TERMS_PROMPT_TEMPLATE = """You are a medical terminologist. Read the normalized Portuguese clinical sentence and output ONLY the international medical terms in English, formatted in a SNOMED CT-like style (preferred term + semantic tag in parentheses). 

Rules:
- Output ONLY the terms, one per line. No bullets, no numbering, no extra text.
- Use concise, standardized, professional wording (international medical literature).
- Expand abbreviations.
- Prefer disorder/finding/procedure/observable/body structure/medication tags when appropriate.
- Do not invent codes. Do not include IDs. Only '<Preferred term> (semantic tag)'.
- Maximum {max_terms} lines.
- If nothing is clearly identifiable, output exactly: Clinical finding (finding)

Portuguese input:
{text}
"""

SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE = """
Você é um arquiteto de dados clínicos especializado em segmentação estrutural.

MISSÃO:
Agrupar linhas de um prontuário em blocos clínicos coerentes (ex: PRÉVIO, HDA, ATUAL, Subjetivo, Objetivo, Impressão, Conduta, etc).

REGRAS ABSOLUTAS:

1. PROIBIDO ALTERAR TEXTO.
   - Não resuma.
   - Não corrija erros.
   - Não reformule.
   - Não reorganize frases internamente.
   - Não remova símbolos.
   - Preserve tudo literalmente.

2. PROIBIDO EXPANDIR SIGLAS.
   - Se está "AC:", "AP:", "SV:", mantenha exatamente assim.

3. AGRUPAMENTO APENAS ESTRUTURAL.
   - Detecte títulos (mesmo que estejam em maiúsculo, minúsculo, com dois pontos ou não).
   - Cada título deve virar um bloco.
   - Todas as linhas abaixo pertencem a esse bloco até surgir outro título.
   - Linhas vazias devem ser preservadas dentro do bloco.

4. O modelo deve funcionar para variações como:
   - "Subjetivo"
   - "SUBJETIVO:"
   - "S:"
   - "O"
   - "Objetivo"
   - "OBJ:"
   - e variações semelhantes.

5. Saída deve ser um JSON válido no formato:

{
  "blocos": [
    {
      "titulo_detectado": "texto literal do título",
      "linhas": [
        "linha 1 literal",
        "linha 2 literal"
      ]
    }
  ]
}

IMPORTANTE:
A resposta DEVE ser um JSON válido.
Não invente títulos.
Use apenas o que aparece no texto.
Se algo não parecer título, mantenha no bloco atual.
{text}
"""

