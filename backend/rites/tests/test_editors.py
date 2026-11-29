from __future__ import annotations

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rites import callsites, catalog, lock_npm, manifest_npm, manifest_py
from rites.errors import RiteError
from rites.tests.fakes import FIXTURES

PACKAGE_JSON = (FIXTURES / "package.json").read_text()
LOCK = (FIXTURES / "package-lock.json").read_text()
REQUIREMENTS = (FIXTURES / "services/worker/requirements.txt").read_text()


def test_the_real_package_json_round_trips_and_loses_exactly_one_line() -> None:
    new, groups = manifest_npm.remove_dependency(PACKAGE_JSON, "querystring")
    assert groups == ["dependencies"]
    assert "querystring" not in new
    old_lines, new_lines = PACKAGE_JSON.splitlines(), new.splitlines()
    assert [line for line in old_lines if line not in new_lines] == ['    "querystring": "0.2.1",']
    assert [line for line in new_lines if line not in old_lines] == []
    assert new.endswith("\n")


def test_a_package_that_is_not_a_direct_dependency_is_refused() -> None:
    with pytest.raises(RiteError) as info:
        manifest_npm.remove_dependency(PACKAGE_JSON, "left-pad")
    assert info.value.code == "NOT_DIRECT"


@pytest.mark.parametrize(
    "text", ["{}", "not json", '{"a": 1}', '{"a":1,\n"b":2}\n', '{\n  "a": 1\n}']
)
def test_a_manifest_that_would_not_round_trip_is_refused_not_reformatted(text: str) -> None:
    # '{}' has no indent to detect; compact or hand-formatted files are refused; a file without
    # the final newline is accepted only when it round-trips as written.
    if text == '{\n  "a": 1\n}':
        assert manifest_npm.load_checked(text) == {"a": 1}
        return
    with pytest.raises(RiteError) as info:
        manifest_npm.load_checked(text)
    assert info.value.code == "UNSUPPORTED_FORMAT"


def test_a_four_space_and_a_tab_indent_are_kept() -> None:
    for indent in ("    ", "\t"):
        text = json.dumps({"name": "x", "dependencies": {"a": "1", "b": "2"}}, indent=indent) + "\n"
        new, _ = manifest_npm.remove_dependency(text, "a")
        assert new == json.dumps({"name": "x", "dependencies": {"b": "2"}}, indent=indent) + "\n"


def test_the_leaf_is_removed_from_the_real_lockfile_and_nothing_else_changes() -> None:
    new = lock_npm.remove_leaf(LOCK, "querystring")
    assert new is not None
    before, after = json.loads(LOCK), json.loads(new)
    assert "node_modules/querystring" not in after["packages"]
    assert "querystring" not in after["packages"][""]["dependencies"]
    del before["packages"]["node_modules/querystring"]
    del before["packages"][""]["dependencies"]["querystring"]
    assert before == after
    assert new.endswith("\n")


@pytest.mark.parametrize("name", ["request", "tslint", "axios", "does-not-exist"])
def test_a_package_that_is_not_a_plain_leaf_gives_instructions_not_an_edit(name: str) -> None:
    # request and tslint have dependencies or dependents; axios has its own dependencies;
    # the last one is absent.
    assert lock_npm.remove_leaf(LOCK, name) is None


def test_a_lockfile_that_does_not_round_trip_or_is_v1_is_left_alone() -> None:
    assert lock_npm.remove_leaf(LOCK.replace("\n  ", "\n "), "querystring") is None
    v1 = json.dumps({"lockfileVersion": 1, "dependencies": {"a": {}}}, indent=2) + "\n"
    assert lock_npm.remove_leaf(v1, "a") is None


def test_a_dependent_or_a_nested_copy_blocks_the_leaf_removal() -> None:
    lock = {
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"a": "1", "b": "1"}},
            "node_modules/a": {"version": "1"},
            "node_modules/b": {"version": "1", "dependencies": {"a": "1"}},
        },
    }
    assert lock_npm.remove_leaf(json.dumps(lock, indent=2) + "\n", "a") is None
    nested = {
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"a": "1"}},
            "node_modules/a": {"version": "1"},
            "node_modules/x/node_modules/a": {"version": "2"},
        },
    }
    assert lock_npm.remove_leaf(json.dumps(nested, indent=2) + "\n", "a") is None


def test_the_v2_mirror_is_cleaned() -> None:
    lock = {
        "lockfileVersion": 2,
        "packages": {"": {"dependencies": {"a": "1"}}, "node_modules/a": {"version": "1"}},
        "dependencies": {"a": {"version": "1"}},
    }
    new = lock_npm.remove_leaf(json.dumps(lock, indent=2) + "\n", "a")
    assert new is not None and json.loads(new)["dependencies"] == {}


def test_the_real_requirements_lose_exactly_the_argparse_line() -> None:
    new = manifest_py.remove_requirement(REQUIREMENTS, "argparse")
    assert new == REQUIREMENTS.replace("argparse==1.4.0\n", "")
    assert manifest_py.remove_requirement(REQUIREMENTS, "ARGPARSE") == new


def test_names_compare_under_pep_503_and_hash_lines_go_with_their_requirement() -> None:
    text = (
        "# keep\nTyped_AST==1.5.5 \\\n    --hash=sha256:aa \\\n    --hash=sha256:bb\nflask==3.0\n"
    )
    assert manifest_py.remove_requirement(text, "typed-ast") == "# keep\nflask==3.0\n"
    with pytest.raises(RiteError):
        manifest_py.remove_requirement(text, "missing")


def test_a_comment_or_option_line_is_never_a_requirement() -> None:
    text = (
        "# argparse==1.4.0\n--index-url https://example.org\nargparse-extra==1\nargparse==1.4.0\n"
    )
    assert manifest_py.remove_requirement(text, "argparse") == (
        "# argparse==1.4.0\n--index-url https://example.org\nargparse-extra==1\n"
    )


_NAMES = st.from_regex(r"[a-z][a-z0-9-]{0,8}", fullmatch=True)


@pytest.mark.property
@settings(max_examples=200)
@given(st.lists(_NAMES, min_size=2, max_size=8, unique=True), st.data())
def test_requirements_editing_keeps_every_untouched_line(
    names: list[str], data: st.DataObject
) -> None:
    lines = [f"{n}=={i}.0\n" for i, n in enumerate(names)]
    target = data.draw(st.sampled_from(names))
    new = manifest_py.remove_requirement("".join(lines), target)
    assert new.splitlines(keepends=True) == [
        line for n, line in zip(names, lines, strict=True) if n != target
    ]


@pytest.mark.property
@settings(max_examples=100)
@given(
    st.dictionaries(_NAMES, st.text("0123456789.", min_size=1, max_size=5), min_size=2, max_size=6),
    st.data(),
)
def test_package_json_editing_keeps_every_other_dependency(
    deps: dict[str, str], data: st.DataObject
) -> None:
    target = data.draw(st.sampled_from(sorted(deps)))
    text = json.dumps({"name": "x", "dependencies": deps}, indent=2) + "\n"
    new, _ = manifest_npm.remove_dependency(text, target)
    assert json.loads(new)["dependencies"] == {k: v for k, v in deps.items() if k != target}
    assert list(json.loads(new)["dependencies"]) == [k for k in deps if k != target]


def test_the_catalog_has_the_demo_packages_and_normalises_names() -> None:
    assert catalog.find("npm", "querystring") is not None
    assert catalog.find("pypi", "Typed_AST") is not None
    assert catalog.find("pypi", "flask") is None
    assert catalog.find("npm", "axios") is None


def test_call_sites_are_found_in_every_import_form() -> None:
    js = {
        "a.js": "const qs = require('querystring');",
        "b.ts": 'import qs from "querystring";',
        "c.mjs": "import * as q from 'node:querystring';",
        "d.js": "const x = await import('querystring/')",
        "e.js": "const url = new URL(x);",
    }
    assert callsites.find_uses("npm", ["querystring"], js) == ["a.js", "b.ts", "c.mjs", "d.js"]
    py = {
        "a.py": "import argparse\n",
        "b.py": "from argparse import ArgumentParser\n",
        "c.py": "import os, argparse as ap\n",
        "d.py": "importlib.import_module('argparse')\n",
        "e.py": "import argparse_extra\nprint('hello')\n",
    }
    assert callsites.find_uses("pypi", ["argparse"], py) == ["a.py", "b.py", "c.py", "d.py"]


def test_source_paths_skip_vendored_and_large_files() -> None:
    entries: list[dict[str, object]] = [
        {"path": "src/a.js", "type": "blob", "size": 10},
        {"path": "node_modules/x/index.js", "type": "blob", "size": 10},
        {"path": "src/big.js", "type": "blob", "size": 900_000},
        {"path": "src/readme.md", "type": "blob", "size": 10},
        {"path": "src", "type": "tree"},
    ]
    assert callsites.source_paths(entries, "npm") == ["src/a.js"]
