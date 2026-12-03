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
        stop_reason: str = "end_turn",
        blocks: list[dict[str, Any]] | None = None,
    ) -> None:
        self.guardrail_action = guardrail_action
        self.guardrail_error = guardrail_error
        self.converse_error = converse_error
        self.text = text
        self.stop_reason = stop_reason
        self.blocks = blocks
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
        content = self.blocks if self.blocks is not None else [{"text": self.text}]
        return {
            "output": {"message": {"role": "assistant", "content": content}},
            "stopReason": self.stop_reason,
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
    temperature, topP or topK. Determinism is the prompt plus the validators. The cap
    is 1024 (live fix 3 Dec 2026): at 160 the model spent its budget on the reasoning
    block and emitted no text; the output length is enforced by the validator."""
    client = Scripted()
    bedrock.converse(client, "eu.x", "system", "user")
    assert len(client.converse_calls) == 1
    config = client.converse_calls[0]["inferenceConfig"]
    assert config == {"maxTokens": 1024}
    assert bedrock.MAX_TOKENS == 1024
    for forbidden in bedrock.FORBIDDEN_SAMPLING_KEYS:
        assert forbidden not in config


def test_converse_collects_text_from_every_text_block_ignoring_reasoning() -> None:
    """The live responses interleave reasoningContent blocks with text blocks, and the
    text is not always at content[0] (3 Dec 2026): every text block joins the answer,
    the reasoning blocks are skipped and only their key names are logged."""
    client = Scripted(
        blocks=[
            {"reasoningContent": {"text": "thinking..."}},
            {"text": "left-pad has earned its rest."},
            {"reasoningContent": {"text": "more thinking"}},
            {"text": " Its last release was 8 years before this scan."},
        ]
    )
    result = bedrock.converse(client, "eu.x", "system", "user")
    assert result.reason is None
    assert result.text == (
        "left-pad has earned its rest. Its last release was 8 years before this scan."
    )


def test_converse_reasoning_only_response_is_truncated_not_invalid() -> None:
    """stopReason max_tokens with no text block at all is the cap cutting the answer:
    its own closed reason, distinguishable from a ValidationException (which stays
    ``invalid``) and from an empty reply on a finished turn."""
    client = Scripted(
        stop_reason="max_tokens",
        blocks=[{"reasoningContent": {"text": "thinking..."}}],
    )
    result = bedrock.converse(client, "eu.x", "system", "user")
    assert result.text == ""
    assert result.reason == "truncated"
    assert result.reason in bedrock.REASONS


def test_converse_max_tokens_with_text_returns_the_text() -> None:
    """A turn that hit the cap after emitting text is a usable answer: the validator,
    not the token cap, is the length gate."""
    client = Scripted(text="left-pad has earned its rest.", stop_reason="max_tokens")
    result = bedrock.converse(client, "eu.x", "system", "user")
    assert result.text == "left-pad has earned its rest."
    assert result.reason is None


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
    assert set(bedrock.REASONS) == {
        "throttled",
        "timeout",
        "access",
        "invalid",
        "truncated",
        "error",
    }
    assert bedrock.GUARDRAIL_BLOCKED not in bedrock.REASONS
