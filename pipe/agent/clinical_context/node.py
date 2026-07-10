from __future__ import annotations

from copy import deepcopy
from typing import Any

from .assertion import apply_context_to_chunk
from .metrics import ENGINEERING_METRIC_KEYS, empty_scientific_metrics


def _empty_engineering_metrics() -> dict[str, Any]:
    metrics = {key: 0 for key in ENGINEERING_METRIC_KEYS}
    metrics["review_rate"] = 0.0
    return metrics


def _chunk_id_for(chunk: dict[str, Any], index: int) -> str:
    for key in ("chunk_id", "id"):
        value = chunk.get(key)
        if value is not None and str(value) != "":
            return str(value)
    return f"chunk_{index}"


def _empty_chunk_metrics() -> dict[str, Any]:
    return {
        **_empty_engineering_metrics(),
        "engineering": _empty_engineering_metrics(),
        "scientific": empty_scientific_metrics(),
    }


def assertion_detection_state(state: dict[str, Any]) -> dict[str, Any]:
    updated_state = deepcopy(state)
    chunks = updated_state.get("chunks", [])
    aggregate = _empty_engineering_metrics()

    for index, chunk in enumerate(chunks):
        chunk["chunk_id"] = _chunk_id_for(chunk, index)
        if chunk.get("clinical_category") not in ["Clinical", "Diagnostics"]:
            continue

        if not (chunk.get("normalized") or chunk.get("anon")):
            chunk["clinical_entities"] = []
            chunk["context_debug"] = {"cues": [], "decisions": []}
            chunk["context_metrics"] = _empty_chunk_metrics()
            chunk["assertion_detection"] = {
                "clinical_entities": [],
                "debug": chunk["context_debug"],
                "metrics": chunk["context_metrics"],
            }
            continue

        enriched_chunk = apply_context_to_chunk(chunk)
        enriched_chunk["status"] = "assertion_detected"
        chunks[index] = enriched_chunk

        metrics = enriched_chunk.get("context_metrics") or {}
        engineering = metrics.get("engineering") or metrics
        for key in aggregate:
            if key == "review_rate":
                continue
            aggregate[key] += int(engineering.get(key) or 0)

    if aggregate["total_entities"]:
        aggregate["review_rate"] = aggregate["reviewed_entities"] / aggregate["total_entities"]

    metadata = dict(updated_state.get("processing_metadata") or {})
    metadata["assertion_detection"] = {
        "engineering_metrics": aggregate,
        "scientific_metrics": empty_scientific_metrics(),
    }
    # Backward-compatible aggregate for existing consumers.
    metadata["context_metrics"] = aggregate
    updated_state["processing_metadata"] = metadata
    updated_state["chunks"] = chunks
    return updated_state
