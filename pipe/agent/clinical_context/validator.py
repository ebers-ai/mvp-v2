from __future__ import annotations

import os
from typing import Any


class AssertionLLMValidator:
    """
    Optional interface for LLM validation of ambiguous assertion decisions.
    The deterministic ConText-like rules remain the primary source of truth.
    """

    def __init__(self, enabled: bool | None = None) -> None:
        self.enabled = bool(enabled) if enabled is not None else (
            os.getenv("ASSERTION_LLM_VALIDATOR_ENABLED", "").strip().lower() in {"1", "true", "yes"}
        )

    def should_validate(self, decision: dict[str, Any]) -> bool:
        if not self.enabled:
            return False
        reasons = str(decision.get("review_reason") or "")
        return bool(
            decision.get("requires_human_review")
            or "pseudo_cue" in reasons
            or "low_context_confidence" in reasons
            or "assertion_conflict" in reasons
        )

    def validate_assertion_with_llm(self, payload: dict[str, Any]) -> dict[str, Any]:
        # Stub/no-op by design. A future implementation may call the project LLM
        # only when explicitly enabled and only as a validator for ambiguous cases.
        return {
            "validated_assertion_status": payload.get("candidate_assertion_status"),
            "confidence": payload.get("context_confidence", 0.0),
            "requires_human_review": bool(payload.get("requires_human_review", True)),
            "reason": "llm_validator_disabled_or_not_implemented",
        }


def validate_assertion_with_llm(payload: dict[str, Any], *, enabled: bool | None = None) -> dict[str, Any]:
    return AssertionLLMValidator(enabled=enabled).validate_assertion_with_llm(payload)
