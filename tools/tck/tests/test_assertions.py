"""Tests for the central type-aware JSON comparator and RFC 6901 pointer resolution."""

import json
from pathlib import Path
from typing import Any

import pytest

from flow_tck.assertions import MISSING, OPERATORS, Assertion, AssertionMismatch, assert_observation, resolve_pointer

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
HARNESS_CASES: Path = REPO_ROOT / "conformance" / "tck" / "v1" / "harness-cases" / "assertions.json"


def test_boolean_is_not_a_number() -> None:
    with pytest.raises(AssertionMismatch):
        assert_observation(True, Assertion(path="", op="equals", value=1))


def test_null_is_not_absent() -> None:
    with pytest.raises(AssertionMismatch):
        assert_observation({"x": None}, Assertion(path="/x", op="absent"))


def test_numeric_wire_representation_is_not_semantic() -> None:
    assert_observation({"x": 1.0}, Assertion(path="/x", op="equals", value=1))


def test_pointer_escapes_and_arrays() -> None:
    document = {"a/b": {"m~n": [10, {"k": "v"}]}}
    assert resolve_pointer(document, "/a~1b/m~0n/1/k") == "v"
    assert resolve_pointer(document, "") is document
    assert resolve_pointer(document, "/a~1b/m~0n/2") is MISSING
    assert resolve_pointer(document, "/a~1b/m~0n/01") is MISSING
    assert resolve_pointer(document, "/a~1b/m~0n/-") is MISSING
    assert resolve_pointer([1], "/0/x") is MISSING


def test_mismatch_carries_pointer_and_typed_values() -> None:
    with pytest.raises(AssertionMismatch) as info:
        assert_observation({"x": [1, "2"]}, Assertion(path="/x", op="equals", value=[1, 2]))
    assert info.value.pointer == "/x"
    assert info.value.expected == [1, 2]
    assert info.value.actual == [1, "2"]
    assert isinstance(info.value, AssertionError)


def test_missing_actual_is_reported_as_missing() -> None:
    with pytest.raises(AssertionMismatch) as info:
        assert_observation({}, Assertion(path="/x", op="equals", value=None))
    assert info.value.actual is MISSING


def test_unknown_operator_is_rejected() -> None:
    with pytest.raises(ValueError):
        assert_observation({}, Assertion(path="", op="roughly", value=1))


def _vectors() -> list[dict[str, Any]]:
    return list(json.loads(HARNESS_CASES.read_text(encoding="utf-8"))["vectors"])


def test_harness_vectors_cover_every_operator() -> None:
    operators = {vector["assertion"]["op"] for vector in _vectors()}
    assert operators == OPERATORS
    assert any(vector["matches"] for vector in _vectors())
    assert any(not vector["matches"] for vector in _vectors())


@pytest.mark.parametrize("vector", _vectors(), ids=lambda vector: vector["id"])
def test_harness_vector(vector: dict[str, Any]) -> None:
    assertion = Assertion(**vector["assertion"])
    if vector["matches"]:
        assert_observation(vector["actual"], assertion)
    else:
        with pytest.raises(AssertionMismatch):
            assert_observation(vector["actual"], assertion)


def test_large_integers_compare_exactly_with_floats() -> None:
    with pytest.raises(AssertionMismatch):
        assert_observation(9007199254740993, Assertion(path="", op="equals", value=9007199254740992.0))
    with pytest.raises(AssertionMismatch):
        assert_observation(9007199254740992.0, Assertion(path="", op="equals", value=9007199254740993))
    assert_observation(9007199254740992.0, Assertion(path="", op="equals", value=9007199254740992))
    assert_observation(0.1, Assertion(path="", op="equals", value=0.1))


def test_no_element_matching_needs_object_operand() -> None:
    with pytest.raises(ValueError):
        assert_observation([], Assertion(path="", op="noElementMatching", value="error"))
