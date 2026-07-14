CATEGORIZE_PROMPT_TEMPLATE = """Classifique o texto clínico em uma categoria:
Clinical, Diagnostics, Medications, Workflow, Financial, Clinical Reasoning ou Non-Clinical.

Texto: {text}

Retorne apenas a categoria.
"""

NORMALIZE_PROMPT = (
    "Normalize medical text: Expand abbreviations, correct spelling, standardize dates..."
)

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
