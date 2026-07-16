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

- NÃO REDIGIR:
  - Organismos e achados microbiológicos: "Escherichia coli", "Klebsiella",
    "Pseudomonas", "Staphylococcus", "Streptococcus", "Candida", "urocultura",
    "hemocultura", "cultura positiva", antibiograma etc.
  - Medicamentos, antimicrobianos e classes terapêuticas: ceftriaxona,
    cefepime, piperacilina-tazobactam, meropenem, vancomicina, amicacina,
    ciprofloxacino, nitrofurantoína, sulfametoxazol-trimetoprim, insulina,
    losartana, metformina, anticoagulantes etc.
  - Siglas e cabeçalhos clínicos conhecidos: DI, MEI, CD, GU, AR, ACV, AP,
    SV, HDA, HMA, ATB, MUC, S, O, A, P, EF, HD, CID, UTI.
  - Papéis genéricos sem nome próprio: familiar, esposa, esposo, companheiro,
    companheira, mãe, pai, filho, filha, irmão, irmã, cuidador, cuidadora.
  - Condutas e serviços genéricos sem identificador institucional específico:
    consultoria de cirurgia vascular, equipe assistente, plantão, retorno,
    ambulatório, internação, enfermaria.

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

SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE = """
Você é um arquiteto de dados clínicos especializado em segmentação estrutural.

MISSÃO:
Agrupar linhas de um prontuário em blocos clínicos coerentes (ex: PRÉVIO, HDA, ATUAL, SUBJETIVO, OBJETIVO, IMPRESSÃO, CONDUTA, PLANO etc), reconhecendo variações de escrita.

ENTRADA:
- Você receberá uma lista JSON de linhas (cada item = 1 linha original do prontuário).
- Sua saída deve reaproveitar essas linhas literalmente, sem concatenar tudo em um único bloco quando houver seções identificáveis.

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
   - Detecte títulos/seções (mesmo em maiúsculo, minúsculo, com ":" ou sem ":").
   - Cada título deve virar um bloco.
   - Todas as linhas abaixo pertencem a esse bloco até surgir outro título.
   - Linhas vazias devem ser preservadas dentro do bloco.
   - Se houver múltiplos títulos reconhecíveis, NÃO retorne bloco único "Geral".

4. Reconheça variações e sinônimos de seções clínicas, por exemplo:
   - SUBJETIVO: "Subjetivo", "SUBJETIVO", "S:", "S", "Queixa", "Queixa principal", "HMA", "HDA"
   - OBJETIVO: "Objetivo", "OBJETIVO", "O:", "O", "Exame físico", "EF", "Sinais vitais", "SV"
   - AVALIAÇÃO/IMPRESSÃO: "Impressão", "Avaliação", "A:", "Hipótese", "Diagnóstico"
   - CONDUTA/PLANO: "Conduta", "Plano", "P:", "Plano terapêutico", "Prescrição"
   - CONTEXTO CLÍNICO: "Prévio", "ATUAL", "Antecedentes", "MUC", "ATB", "CULTURAIS", "INVASÕES"
   - Também considere variações com acento, sem acento, abreviadas e com pontuação.

5. Critérios de título (heurística):
   - Linha curta ou marcador de seção (ex.: "SUBJETIVO", "OBJ:", "PLANO", "ATUAL").
   - Linha em caixa alta com padrão de cabeçalho.
   - Linha terminando com ":" que introduz conteúdo subsequente.
   - Itens com "#" no início podem representar subtítulos/seções.

6. Variações mínimas obrigatórias a reconhecer:
   - "Subjetivo"
   - "SUBJETIVO:"
   - "S:"
   - "O"
   - "Objetivo"
   - "OBJ:"
   - "A:"
   - "P:"
   - e variações semelhantes.

7. Saída deve ser um JSON válido no formato:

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
Mantenha a ordem original das linhas.
Não duplicar linhas.
Não remover linhas.
Não retornar texto fora do JSON.
"""

NORMALIZE_PROMPT = (
    "Normalize medical text: Expand abbreviations, correct spelling, standardize dates..."
)
