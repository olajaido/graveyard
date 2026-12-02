"""The static guard (design 3.7, WP1-NAR-2): no streaming call, no tool configuration,
anywhere under ``backend/narrate`` (and the handler that calls it)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = [ROOT / "narrate", ROOT / "workflow" / "narrate.py"]
FORBIDDEN = (
    "converse_stream",
    "ConverseStream",
    "converseStream",
    "invoke_model_with_response_stream",
    "InvokeModelWithResponseStream",
    "toolConfig",
    "tool_config",
)


def _sources() -> dict[str, str]:
    texts: dict[str, str] = {}
    for directory in SCANNED:
        for path in sorted(directory.rglob("*.py")):
            texts[str(path)] = path.read_text()
    return texts


def test_no_streaming_or_tools_under_narrate() -> None:
    for path, text in _sources().items():
        if path.endswith("test_static.py"):
            continue
        for forbidden in FORBIDDEN:
            assert forbidden not in text, f"{path} mentions {forbidden}"


def test_no_sampling_parameter_reaches_any_converse_call_site() -> None:
    """A repo-wide sweep: no Bedrock call site builds an inferenceConfig (or any request
    dict) with a sampling key. The live haiku 5.5 profile rejects a set temperature."""
    import re

    pattern = re.compile(r'"(?:temperature|topP|topK)"\s*:')
    for path in sorted((ROOT / "narrate").rglob("*.py")) + [
        ROOT / "workflow" / "narrate.py",
        ROOT / "workflow" / "runtime.py",
    ]:
        text = path.read_text()
        assert not pattern.search(text), f"{path} sends a sampling parameter to Bedrock"


def test_the_guardrail_is_applied_before_the_model_call() -> None:
    run = (ROOT / "narrate" / "run.py").read_text()
    guardrail_at = run.index("apply_guardrail")
    converse_at = run.index("bedrock.converse")
    assert guardrail_at < converse_at, "the guardrail runs before the model call (D-P1-2)"


def test_both_guardrail_sides_run_and_the_output_one_precedes_validate_and_store() -> None:
    run = (ROOT / "narrate" / "run.py").read_text()
    first = run.index("apply_guardrail")
    second = run.index("apply_guardrail", first + 1)
    converse_at = run.index("bedrock.converse")
    validate_at = run.index("validate.reason")
    store_at = run.index("_write(deps, scan_id, node, result.text")
    # Input guardrail, model, output guardrail, validate, store (the T4.3 fix order).
    assert first < converse_at < second, (
        "the input side runs before the model, the output side after it"
    )
    assert second < validate_at < store_at, (
        "the output side runs before the validators and before anything is stored"
    )
    assert '"INPUT"' in run and '"OUTPUT"' in run, "the two calls name their source"


def test_the_caps_are_enforced_before_the_call() -> None:
    run = (ROOT / "narrate" / "run.py").read_text()
    caps_at = run.index("try_spend_tokens")
    converse_at = run.index("bedrock.converse")
    assert caps_at < converse_at, "the daily cap is enforced before the call (WP1-NAR-7)"
