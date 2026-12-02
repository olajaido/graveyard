"""The adapter (T3.3): the guardrail tri-state, the Converse call and the closed
error-reason set, against fake clients that raise each botocore error shape."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError

from narrate import bedrock


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "Converse")


class Scripted:
    """A BedrockClient: the guardrail answers (per side) and the converse outcome."""

    def __init__(
        self,
        guardrail_action: str = "NONE",
        guardrail_error: Exception | None = None,
        converse_error: Exception | None = None,
        text: str = "fine.",
        output_action: str | None = None,
        output_error: Exception | None = None,
    ) -> None:
        self.guardrail_action = guardrail_action
        self.guardrail_error = guardrail_error
        self.converse_error = converse_error
        self.text = text
        # None means: same as the input side.
        self.output_action = guardrail_action if output_action is None else output_action
        self.output_error = guardrail_error if output_error is None else output_error
        self.converse_calls: list[dict[str, Any]] = []

    def apply_guardrail(self, **kwargs: object) -> dict[str, Any]:
        source = str(kwargs.get("source", "INPUT"))
        if source == "OUTPUT":
            if self.output_error is not None:
                raise self.output_error
            return {"action": self.output_action}
        if self.guardrail_error is not None:
            raise self.guardrail_error
        return {"action": self.guardrail_action}

    def converse(self, **kwargs: object) -> dict[str, Any]:
        self.converse_calls.append(kwargs)
        if self.converse_error is not None:
            raise self.converse_error
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "usage": {"totalTokens": 90},
        }


def test_guardrail_passes() -> None:
    assert bedrock.apply_guardrail(Scripted(), "gr", "1", "text", "INPUT") == ""
    assert bedrock.apply_guardrail(Scripted(), "gr", "1", "text", "OUTPUT") == ""


def test_guardrail_intervention_is_blocked_on_either_side() -> None:
    client = Scripted(guardrail_action="GUARDRAIL_INTERVENED")
    assert bedrock.apply_guardrail(client, "gr", "1", "text", "INPUT") == (
        bedrock.GUARDRAIL_BLOCKED
    )
    assert bedrock.apply_guardrail(client, "gr", "1", "text", "OUTPUT") == (
        bedrock.GUARDRAIL_BLOCKED
    )


def test_guardrail_failure_is_an_error_not_a_pass() -> None:
    client = Scripted(guardrail_error=_client_error("AccessDeniedException"))
    assert bedrock.apply_guardrail(client, "gr", "1", "text", "INPUT") == "error"
    assert bedrock.apply_guardrail(client, "gr", "1", "text", "OUTPUT") == "error"


def test_the_source_must_be_input_or_output() -> None:
    import pytest

    with pytest.raises(ValueError):
        bedrock.apply_guardrail(Scripted(), "gr", "1", "text", "PROMPT")


def test_converse_returns_text_and_tokens() -> None:
    result = bedrock.converse(Scripted(text="fine."), "eu.x", "system", "user")
    assert result.text == "fine."
    assert result.tokens == 90
    assert result.reason is None


def test_converse_sends_max_tokens_and_no_sampling_parameter() -> None:
    """The live eu.anthropic.claude-haiku-5-5 call failed on a set temperature
    (ValidationException, T4.3 live check): the request carries maxTokens only, never
    temperature, topP or topK. Determinism is the prompt plus the validators."""
    client = Scripted()
    bedrock.converse(client, "eu.x", "system", "user")
    assert len(client.converse_calls) == 1
    config = client.converse_calls[0]["inferenceConfig"]
    assert config == {"maxTokens": bedrock.MAX_TOKENS}
    for forbidden in bedrock.FORBIDDEN_SAMPLING_KEYS:
        assert forbidden not in config


def test_converse_empty_output_is_invalid() -> None:
    result = bedrock.converse(Scripted(text="  "), "eu.x", "system", "user")
    assert result.text == "" and result.reason == "invalid"


@pytest.mark.parametrize(
    ("exc", "reason"),
    [
        (_client_error("ThrottlingException"), "throttled"),
        (_client_error("AccessDeniedException"), "access"),
        (_client_error("ValidationException"), "invalid"),
        (TimeoutError("the call timed out"), "timeout"),
        (RuntimeError("boom"), "error"),
    ],
)
def test_converse_maps_every_error_shape_to_the_closed_set(exc: Exception, reason: str) -> None:
    result = bedrock.converse(Scripted(converse_error=exc), "eu.x", "system", "user")
    assert result.reason == reason
    assert result.text == ""
    assert result.reason in bedrock.REASONS


def test_the_reason_set_is_closed() -> None:
    assert set(bedrock.REASONS) == {"throttled", "timeout", "access", "invalid", "error"}
    assert bedrock.GUARDRAIL_BLOCKED not in bedrock.REASONS
