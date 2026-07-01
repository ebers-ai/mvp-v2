from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


DEFAULT_LEXICON_PATH = (
    Path(__file__).resolve().parent / "lexicon" / "pt_br_context_lexicon.json"
)

REQUIRED_LEXICON_FIELDS = {
    "id",
    "pattern",
    "category",
    "assertion_status",
    "direction",
    "priority",
    "max_scope_tokens",
    "scope_boundaries",
    "applies_to",
    "examples_positive",
    "examples_negative",
}


@lru_cache(maxsize=4)
def load_context_lexicon(path: str | Path | None = None) -> list[dict[str, Any]]:
    lexicon_path = Path(path) if path else DEFAULT_LEXICON_PATH
    with lexicon_path.open("r", encoding="utf-8") as handle:
        entries = json.load(handle)

    if not isinstance(entries, list):
        raise ValueError("Context lexicon must be a JSON list.")

    seen_ids: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Context lexicon entry #{index} must be an object.")

        missing = REQUIRED_LEXICON_FIELDS - set(entry)
        if missing:
            entry_id = entry.get("id", f"#{index}")
            raise ValueError(f"Context lexicon entry {entry_id} missing fields: {sorted(missing)}")

        entry_id = str(entry["id"])
        if entry_id in seen_ids:
            raise ValueError(f"Duplicated context lexicon id: {entry_id}")
        seen_ids.add(entry_id)

        if not isinstance(entry["scope_boundaries"], list):
            raise ValueError(f"Context lexicon entry {entry_id} has invalid scope_boundaries.")
        if not isinstance(entry["applies_to"], list):
            raise ValueError(f"Context lexicon entry {entry_id} has invalid applies_to.")
        if not isinstance(entry["examples_positive"], list):
            raise ValueError(f"Context lexicon entry {entry_id} has invalid examples_positive.")
        if not isinstance(entry["examples_negative"], list):
            raise ValueError(f"Context lexicon entry {entry_id} has invalid examples_negative.")

    return entries
