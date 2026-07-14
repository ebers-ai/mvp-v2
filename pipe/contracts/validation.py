from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


class ContractValidationError(ValueError):
    pass


def contracts_root() -> Path:
    return Path(__file__).resolve().parent


def schema_path(name: str) -> Path:
    relative = name
    if not relative.endswith(".schema.json"):
        relative = f"{relative}.v1.schema.json"
    path = contracts_root() / relative
    if not path.exists():
        path = contracts_root() / f"{name}.schema.json"
    if not path.exists():
        raise ContractValidationError(f"Schema not found: {name}")
    return path


def load_schema(name: str) -> dict[str, Any]:
    return json.loads(schema_path(name).read_text(encoding="utf-8"))


def validate_payload(name: str, payload: dict[str, Any]) -> None:
    schema = load_schema(name)
    errors = sorted(Draft202012Validator(schema).iter_errors(payload), key=lambda err: list(err.path))
    if errors:
        first = errors[0]
        path = ".".join(str(part) for part in first.path) or "<root>"
        raise ContractValidationError(f"{name} validation failed at {path}: {first.message}")

