# HITL + BRATECA phase 1 validation

Date: 2026-07-16

## Scope

Validation for the first HITL + BRATECA phase after the five implementation commits:

- debug state files are no longer tracked as source artifacts.
- document preparation preserves source text before anonymization.
- review decisions are structural and do not use numeric confidence thresholds.
- the review queue is exposed through `GET /workflow/runs/?status=review_required`.
- human corrections can be exported as JSONL gold-set diffs.

## BRATECA run

Dataset:

`data/brateca-brazilian-tertiary-care-dataset-a-clinical-information-dataset-for-the-portuguese-language-1.0/B1_ClinicalNote_demo.csv`

Runtime settings used for the local validation:

- `PIPE_ARTIFACT_ROOT=/private/tmp/ebers-brateca-artifacts`
- `PIPE_DEBUG_ROOT=/private/tmp/ebers-brateca-debug`
- `SNOMED_VECTOR_DB=false`
- `FHIR_STORE_URL=`
- `USE_SEMANTIC_CHUNKER=false`

Result:

- 9 rows were submitted through `POST /workflow/runs/`.
- All 9 submissions returned HTTP 202.
- 9 document-preparation result files were produced.
- 17 final chunks were produced.
- `phi_hits` across all final chunks: 0.

## Review queue

`GET /workflow/runs/?status=review_required` returned HTTP 200 with 1 queued run:

- run: `12751c23-421f-5971-9832-b2c0fe2b32f8`
- document: `578e3213-2766-5c12-a7d2-9304068f27c0`
- review reasons:
  - `terminology_mapper_snomed`: `missing_snomed_candidate`
  - `fhir_transaction_factory`: `Revisao humana requerida em fhir_transaction_factory`
  - `entity_reconciliation`: `Revisao humana requerida em entity_reconciliation`

The queued item is a real structural review case: terminology mapping did not find a SNOMED candidate, and downstream stages propagated review-required state. It was not caused by residual anonymization noise.

## Microbiology preservation check

The requested demo clinical-note CSV does not contain `urocultura`, `Escherichia`, `ceftriaxona`, `ciprofloxacino`, or `antibiograma`.

The wider BRATECA B1 package does contain related microbiology and antimicrobial evidence:

- `B1_Exam.csv` has `Urocultura (germe1)` rows.
- `B1_PrescriptionItem.csv` has antimicrobial prescriptions and notes such as `INFECÇÃO DE FO - ESCHERICHIA MULTIRESISTENTE`.

Because the exact microbiology phrase is absent from `B1_ClinicalNote_demo.csv`, document preparation was also checked with a focused clinical text:

`Urocultura: Escherichia coli sensível a ceftriaxona e ciprofloxacino. Paciente mantida em observação.`

The final chunk preserved the microbiology and antibiotic terms in all relevant fields:

- `raw`: `Urocultura: Escherichia coli sensível a ceftriaxona e ciprofloxacino. Paciente mantida em observação.`
- `anon`: `Urocultura: Escherichia coli sensível a ceftriaxona e ciprofloxacino. Paciente mantida em observação.`
- `source_text`: `Urocultura: Escherichia coli sensível a ceftriaxona e ciprofloxacino. Paciente mantida em observação.`

## Guard checks

- `git ls-files '*debug_states/*.json'` returned no tracked debug-state JSON files.
- `rg -n "confidence\s*<.*review|review_required.*confidence|confidence\s*<" pipe/ai_extraction pipe/terminology_mapper pipe/grounding_validator backend/workflow` returned no matches.
- Workflow tests passed: `python backend/manage.py test workflow`.
- Frontend review queue build checks passed during implementation: ESLint on touched files and `npm run build`.
