from __future__ import annotations

from typing import Any

"""Reconciliação automática entre o resultado determinístico (léxico) e o
resultado independente da LLM pra um mesmo concept_id - função pura, sem I/O,
sem chamada de LLM. Implementa a tabela de decisão de
docs/arquitetura_hibrida_deteccao_periferias.md, seção 11: a pipeline nunca
para por causa de divergência/incerteza - o reconciliador sempre produz um
final_context executável, e só sinaliza requires_clinical_review pra revisão
médica posterior (que é sempre "not_reviewed" na saída da pipeline - nada
aqui pode se auto-declarar clinicamente validado, seção 12 do documento).

conditionality é deliberadamente ignorado na comparação de concordância: o
léxico ainda não tem regra real pra essa dimensão (fica sempre "unknown" do
lado determinístico), então comparar geraria partial_agreement artificial em
quase todo conceito, mascarando divergências reais de assertion/experiencer.
"""

_AGREEMENT_FIELDS = ("certainty", "temporality")


def _finalize(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "assertion": source.get("assertion"),
        "certainty": source.get("certainty"),
        "temporality": source.get("temporality"),
        "experiencer": source.get("experiencer"),
        "conditionality": source.get("conditionality", "unknown"),
    }


def reconcile_assertion(
    concept_id: str,
    deterministic: dict[str, Any],
    llm: dict[str, Any] | None,
) -> dict[str, Any]:
    det_no_rule = deterministic.get("certainty") == "unknown" and deterministic.get("cue_text") is None

    if llm is None:
        classification = "deterministic_only"
        final = _finalize(deterministic)
    elif llm.get("error") == "schema_invalid":
        classification = "schema_invalid"
        final = _finalize(deterministic)
    elif llm.get("error") == "invalid_evidence":
        classification = "invalid_evidence"
        final = _finalize(deterministic)
    elif llm.get("abstained"):
        classification = "llm_abstained"
        final = _finalize(deterministic)
    elif det_no_rule:
        classification = "llm_only"
        final = _finalize(llm)
    else:
        # assertion e experiencer pesam mais que certainty/temporality:
        # divergir neles muda o fato clínico em si (quem tem o quê), não só
        # a confiança sobre o fato (seção 18 do documento).
        critical_conflict = (
            deterministic.get("assertion") != llm.get("assertion")
            or deterministic.get("experiencer") != llm.get("experiencer")
        )
        if critical_conflict:
            classification = "assertion_conflict"
            final = _finalize(deterministic)
        elif all(deterministic.get(field) == llm.get(field) for field in _AGREEMENT_FIELDS):
            classification = "agreement"
            final = _finalize(deterministic)
        else:
            classification = "partial_agreement"
            final = _finalize(deterministic)

    # deterministic_only/llm_abstained/invalid_evidence/schema_invalid/
    # processing_failure recebem o mesmo tratamento de "usa o determinístico,
    # sem exigir revisão além do que os review_flags do próprio léxico já
    # sinalizariam hoje" - só partial_agreement/assertion_conflict/llm_only
    # forçam revisão adicional (seção 11 do documento).
    requires_clinical_review = classification in {"partial_agreement", "assertion_conflict", "llm_only"}

    return {
        "concept_id": concept_id,
        "classification": classification,
        "final_context": final,
        "deterministic_result": deterministic,
        "llm_result": llm,
        "processing_status": "completed",
        "clinical_validation_status": "not_reviewed",
        "requires_clinical_review": requires_clinical_review,
    }
