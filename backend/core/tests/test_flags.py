from __future__ import annotations

import pytest

from core.flags import FLAGS, parse_flag
from scan.config import flag_on


def test_the_flag_names_are_the_nine_of_the_weekend_specs() -> None:
    assert FLAGS == (
        "rites",
        "seal",
        "narrate",
        "report",
        "upload",
        "vigil",
        "seance",
        "necromancy",
        "vigil-schedule",
    )


@pytest.mark.parametrize("value", ["on", " on ", "on\n"])
def test_only_the_exact_text_on_is_on(value: str) -> None:
    assert parse_flag(value) is True


@pytest.mark.parametrize("value", ["ON", "On", "true", "1", "yes", "off", "", "onn", None, 1, True])
def test_everything_else_is_off(value: object) -> None:
    assert parse_flag(value) is False


def test_a_flag_read_goes_through_the_flags_prefix_and_fails_closed() -> None:
    seen: list[str] = []

    def get(name: str) -> str:
        seen.append(name)
        return "on"

    assert flag_on(get, "rites") is True and seen == ["flags/rites"]
    assert flag_on(get, "unknown") is False and seen == [
        "flags/rites"
    ]  # an unknown name is never read

    def broken(name: str) -> str:
        raise RuntimeError("ssm down")

    assert flag_on(broken, "rites") is False
