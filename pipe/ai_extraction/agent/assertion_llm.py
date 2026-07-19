from __future__ import annotations

import json
import re
from typing import Any

from langchain.tools import tool
from langchain_core.messages import HumanMessage

from .assertion_contracts import validate_llm_result
from .prompts import ASSERTION_PERIPHERY_LLM_PROMPT_TEMPLATE
from .tools import _llm

"""Chamada de LLM independente pra periferia clínica (assertion/certainty/
temporality/experiencer/conditionality), em paralelo ao motor determinístico
de context_lexicon.py - nunca como fallback dele (a LLM roda mesmo quando o
léxico já respondeu). Uma chamada por chunk, não por conceito, pra preservar
coordenação entre conceitos da mesma sentença - ver
docs/arquitetura_hibrida_deteccao_periferias.md, seções 6-10.
"""


def _extract_json_object(raw: str) -> str:
    """Cópia local e pequena do helper equivalente em
    pipe/document_preparation/agent/tools.py:_extract_json_object - não é
    importada de lá porque cada microsserviço é implantado
    independentemente (mesmo motivo por trás de context_lexicon.py não
    importar pipe.agent)."""
    cleaned = raw.strip()
    if "```" in cleaned:
        cleaned = re.sub(r"```(?:json)?|```", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start == -1 or end <= start:
        return cleaned
    return cleaned[start:end]


def _format_concepts_block(concepts: list[dict[str, Any]]) -> str:
    lines = []
    for item in concepts:
        lines.append(
            "- concept_id: {concept_id}\n"
            "  source_text: {source_text}\n"
            "  source_start: {source_start}\n"
            "  source_end: {source_end}\n"
            "  normalized_term: {normalized_term}\n"
            "  semantic_type: {semantic_type}".format(
                concept_id=item.get("concept_id"),
                source_text=item.get("source_text"),
                source_start=item.get("source_start"),
                source_end=item.get("source_end"),
                normalized_term=item.get("normalized_term"),
                semantic_type=item.get("semantic_type"),
            )
        )
    return "\n".join(lines)


@tool("assertion_periphery_llm")
def assertion_periphery_llm(
    chunk_text: str, concepts: list[dict[str, Any]], prompt_override: str | None = None
) -> list[dict[str, Any]]:
    """
    Analisa periferia (assertion/certainty/temporality/experiencer/conditionality)
    de todos os conceitos de um chunk numa única chamada de LLM, independente
    do resultado do motor determinístico. Devolve uma lista de itens por
    concept_id: resultado validado, ou {"concept_id", "method": "llm",
    "error": "schema_invalid"|"invalid_evidence"} se a resposta da LLM pra
    aquele conceito não bateu com o contrato. concept_id que a LLM não
    respondeu simplesmente não aparece na lista - o chamador trata a
    ausência como "sem resultado de LLM pra esse conceito", nunca levanta
    exceção.
    """
    if not concepts:
        return []

    llm = _llm()
    if llm is None:
        return []

    expected_ids = {str(item.get("concept_id")) for item in concepts}
    template = prompt_override or ASSERTION_PERIPHERY_LLM_PROMPT_TEMPLATE
    concepts_block = _format_concepts_block(concepts)

    try:
        prompt = template.format(chunk_text=chunk_text, concepts_block=concepts_block)
    except (KeyError, IndexError):
        return []

    try:
        response = llm.invoke([HumanMessage(content=prompt)])
        content = response.content or ""
        if isinstance(content, list):
            content = "".join(str(item) for item in content)
        parsed = json.loads(_extract_json_object(str(content)))
    except Exception:
        return []

    raw_results = parsed.get("results") if isinstance(parsed, dict) else None
    if not isinstance(raw_results, list):
        return []

    results: list[dict[str, Any]] = []
    for raw_item in raw_results:
        concept_id = raw_item.get("concept_id") if isinstance(raw_item, dict) else None
        normalized, error = validate_llm_result(raw_item, expected_ids, chunk_text)
        if normalized is not None:
            results.append(normalized)
        elif concept_id in expected_ids:
            results.append({"concept_id": concept_id, "method": "llm", "error": error})

    return results
