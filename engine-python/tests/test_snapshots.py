from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from apitomy_flow.snapshots import OwnedList, OwnedMap, freeze, merge, thaw


def test_freeze_copies_and_is_read_only() -> None:
    source: dict[str, Any] = {"a": [1, {"b": None}], "c": "x"}
    frozen = freeze(source)
    assert isinstance(frozen, OwnedMap)
    source["a"][1]["b"] = 5
    source["c"] = "y"
    assert thaw(frozen) == {"a": [1, {"b": None}], "c": "x"}
    with pytest.raises(TypeError):
        frozen["c"] = "z"  # type: ignore[index]
    inner = frozen["a"]
    assert isinstance(inner, OwnedList)
    assert isinstance(inner, Sequence)
    with pytest.raises(AttributeError):
        inner.append(1)  # type: ignore[attr-defined]


def test_freeze_preserves_order_nulls_and_scalar_types() -> None:
    frozen = freeze({"z": 1, "a": 1.0, "m": True, "n": None, "l": [None, False, 0]})
    assert isinstance(frozen, Mapping)
    assert list(frozen) == ["z", "a", "m", "n", "l"]
    thawed = thaw(frozen)
    assert isinstance(thawed, dict)
    assert type(thawed["z"]) is int
    assert type(thawed["a"]) is float
    assert thawed["m"] is True
    assert "n" in thawed and thawed["n"] is None
    assert thawed["l"] == [None, False, 0]


def test_owned_subtrees_are_shared_not_copied() -> None:
    first = freeze({"rows": [1, 2]})
    assert isinstance(first, OwnedMap)
    assert freeze(first) is first
    second = freeze({"wrap": first})
    assert isinstance(second, OwnedMap)
    assert second["wrap"] is first


def test_thaw_is_detached() -> None:
    frozen = freeze({"items": [{"value": 1}]})
    exported: Any = thaw(frozen)
    assert isinstance(exported, dict)
    exported["items"][0]["value"] = 9
    assert thaw(frozen) == {"items": [{"value": 1}]}


def test_merge_shares_existing_values_and_snapshots_additions() -> None:
    base = freeze({"keep": {"x": 1}, "replace": 1})
    assert isinstance(base, OwnedMap)
    additions: dict[str, Any] = {"replace": [2], "new": {"y": 3}}
    merged = merge(base, additions)
    additions["new"]["y"] = 99
    assert merged["keep"] is base["keep"]
    assert thaw(merged) == {"keep": {"x": 1}, "replace": [2], "new": {"y": 3}}
    assert thaw(base) == {"keep": {"x": 1}, "replace": 1}


def test_cycles_are_rejected() -> None:
    cyclic: dict[str, Any] = {}
    cyclic["self"] = cyclic
    with pytest.raises(ValueError, match="cycl"):
        freeze(cyclic)
    loop: list[Any] = []
    loop.append(loop)
    with pytest.raises(ValueError, match="cycl"):
        freeze(loop)


def test_repeated_acyclic_references_are_allowed() -> None:
    shared = {"v": 1}
    assert thaw(freeze({"a": shared, "b": shared})) == {"a": {"v": 1}, "b": {"v": 1}}


def test_opaque_objects_are_retained_but_not_serializable() -> None:
    class Host:
        pass

    host = Host()
    frozen = freeze({"host": host})
    assert isinstance(frozen, OwnedMap)
    assert frozen["host"] is host
    with pytest.raises(TypeError, match="JSON"):
        thaw(frozen)


def test_non_string_keys_are_not_json() -> None:
    frozen = freeze({1: "x"})
    with pytest.raises(TypeError, match="key"):
        thaw(frozen)


def test_owned_containers_compare_by_value() -> None:
    assert freeze({"a": [1]}) == freeze({"a": [1]})
    assert freeze({"a": [1]}) == {"a": [1]}
    assert freeze([1, 2]) == [1, 2]
