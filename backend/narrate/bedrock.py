"""The Bedrock adapter (design 3.4, D-P1-2). The client is passed in; this module never
builds one, reads an environment variable or a secret.

Two calls only: ``ApplyGuardrail`` on the untrusted block (source INPUT) before the
model, and again on the model text (source OUTPUT) after it; then the non-streaming
``Converse`` with maxTokens 160 only (no temperature, topP or topK: the EU haiku 5.5
profile rejects a set temperature). No streaming call, no tool configuration, no
managed agent. The error reasons are the closed set of design 3.4; every one of them
maps to the fallback.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Protocol

# The closed reason set. Every reason means: use the template.
REASONS: Final = ("throttled", "timeout", "access", "invalid", "error")
GUARDRAIL_BLOCKED: Final = "blocked"
GUARDRAIL_ERROR: Final = "guardrail_error"

MAX_TOKENS: Final = 160
# No temperature, topP or topK: the live eu.anthropic.claude-haiku-5-5 profile rejects a
# set temperature with ValidationException (found on the dev live check, T4.3). Only
# maxTokens travels. Determinism comes from the prompt and the validators, not from a
# sampling parameter (design 3.4, amended).
FORBIDDEN_SAMPLING_KEYS: Final = ("temperature", "topP", "topK")

# The client configuration the runtime applies (design 3.4). Names only.
CLIENT_REGION: Final = "eu-west-2"
CLIENT_READ_TIMEOUT: Final = 20
CLIENT_RETRIES: Final = {"mode": "standard", "max_attempts": 2}


class BedrockClient(Protocol):
    """The two boto3 calls narrate makes. Everything else is out of scope."""

    def apply_guardrail(self, **kwargs: object) -> dict[str, Any]: ...

    def converse(self, **kwargs: object) -> dict[str, Any]: ...


@dataclass(frozen=True)
class CallResult:
    text: str
    tokens: int
    reason: str | None


def apply_guardrail(
    client: BedrockClient,
    guardrail_id: str,
    guardrail_version: str,
    text: str,
    source: str,
) -> str:
    """``""`` when the text passes, else the reason it did not.

    ``source`` is INPUT for the evidence block before the model call, OUTPUT for the
    model text after it (both against the same guardrail id and pinned version; the harm
    filters of design 3.8 are output-side, so the narrative is filtered before it is
    stored or shown). ``GUARDRAIL_INTERVENED`` (the metric ``NarrateGuardrailBlocked``)
    is distinct from an error in the call itself, which denies the text too (fail
    closed): either way the package gets the template, but the reason is truthful.
    """
    if source not in ("INPUT", "OUTPUT"):
        raise ValueError("source must be INPUT or OUTPUT")
    try:
        response = client.apply_guardrail(
            guardrailIdentifier=guardrail_id,
            guardrailVersion=guardrail_version,
            source=source,
            content=[{"text": {"text": text}}],
        )
    except Exception:
        return "error"
    if response.get("action") == "NONE":
        return ""
    return GUARDRAIL_BLOCKED


def _text_of(message: dict[str, Any]) -> str:
    parts = message.get("content") or []
    return "".join(str(b.get("text", "")) for b in parts if isinstance(b, dict))


def converse(client: BedrockClient, model_id: str, system: str, user: str) -> CallResult:
    """One non-streaming Converse call. ``text`` is empty unless the call succeeded."""
    try:
        response = client.converse(
            modelId=model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user}]}],
            inferenceConfig={"maxTokens": MAX_TOKENS},
        )
    except Exception as exc:
        return CallResult("", 0, _reason_of(exc))
    message = response.get("output", {}).get("message")
    usage = response.get("usage") or {}
    tokens = int(
        usage.get("totalTokens") or (usage.get("inputTokens", 0) + usage.get("outputTokens", 0))
    )
    text = _text_of(message) if isinstance(message, dict) else ""
    if not text.strip():
        return CallResult("", tokens, "invalid")
    return CallResult(text, tokens, None)


def _reason_of(exc: Exception) -> str:
    """The closed-set reason of a botocore error shape (design 3.4)."""
    name = type(exc).__name__
    code = ""
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = str((response.get("Error") or {}).get("Code", ""))
    if "Throttling" in name or "Throttling" in code:
        return "throttled"
    if "Timeout" in name or code == "ReadTimeoutError" or "timed out" in str(exc).lower():
        return "timeout"
    if "AccessDenied" in name or "AccessDenied" in code:
        return "access"
    if "Validation" in name or "Validation" in code:
        return "invalid"
    return "error"
