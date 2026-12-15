"""Content revisions and change sets: shared TCK vectors plus native edge cases."""

import copy
from typing import Any

import pytest
from tck_support import applicable_cases, check, pointer, profile_assertions

from apitomy_flow.document_tools import (
    ChangeSetError,
    ChangeSetResult,
    apply_changeset,
    apply_changeset_checked,
    content_revision,
    strip_layout,
)


def _observe(command: dict[str, Any]) -> dict[str, Any]:
    if command["op"] == "revision":
        return {"revision": content_revision(command["document"])}
    changeSet = command["changeSet"]
    apply = apply_changeset_checked if isinstance(changeSet, dict) and "baseRevision" in changeSet else apply_changeset
    result = apply(command["document"], changeSet)
    if result.error is None:
        return {"document": result.document}
    error = {"category": "change-set", "code": result.error.code, "message": result.error.reason}
    if result.error.opIndex is not None:
        error["field"] = f"ops/{result.error.opIndex}"
    return {"document": command["document"], "error": error}


@pytest.mark.parametrize(("case", "commands"), applicable_cases(("revision", "applyChanges")))
def test_tck_case(case: dict[str, Any], commands: dict[str, dict[str, Any]]) -> None:
    observations = {commandId: _observe(command) for commandId, command in commands.items()}
    checked = [a for a in profile_assertions(case) if a["at"] in observations]
    assert checked
    for assertion in checked:
        check(pointer(observations[assertion["at"]], assertion["path"]), assertion)


def _doc() -> dict[str, Any]:
    return {
        "id": "w",
        "name": "W",
        "version": 1,
        "nodes": [
            {"id": "s", "type": "start", "name": "Start", "config": {}, "position": {"x": 1, "y": 2}},
            {"id": "a", "type": "action", "name": "A", "config": {"k": 1, "drop": True}},
            {"id": "e", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [
            {"id": "sa", "source": "s", "target": "a", "priority": 0, "isDefault": False},
            {"id": "ae", "source": "a", "target": "e", "priority": 0, "isDefault": False, "condition": "x"},
        ],
    }


def test_strip_layout_is_a_deep_copy() -> None:
    doc = _doc()
    before = copy.deepcopy(doc)
    stripped: Any = strip_layout(doc)
    assert "position" not in stripped["nodes"][0]
    stripped["nodes"][1]["config"]["k"] = 9
    assert doc == before


def test_negative_zero_and_integral_floats_hash_like_integers() -> None:
    a = _doc()
    b = _doc()
    a["version"] = -0.0
    b["version"] = 0
    assert content_revision(a) == content_revision(b)
    a["version"] = 2.0
    b["version"] = 2
    assert content_revision(a) == content_revision(b)


def test_non_ascii_keys_order_by_utf16_code_units() -> None:
    # U+1F600 (surrogate D83D) sorts before U+FB01 in UTF-16, after it by code point.
    a = _doc()
    a["nodes"][1]["config"] = {"\ufb01": 1, "\U0001f600": 2}
    b = _doc()
    b["nodes"][1]["config"] = {"\U0001f600": 2, "\ufb01": 1}
    assert content_revision(a) == content_revision(b)
    import rfc8785

    canonical = rfc8785.dumps(a["nodes"][1]["config"]).decode()
    assert canonical.index("\U0001f600") < canonical.index("\ufb01")


def test_unsafe_integers_hash_as_ieee_doubles_like_java_and_browser() -> None:
    a = _doc()
    b = _doc()
    a["version"] = 2**64
    b["version"] = float(2**64)
    assert content_revision(a) == content_revision(b)


def test_integers_beyond_double_range_are_rejected() -> None:
    a = _doc()
    a["version"] = 10**400
    with pytest.raises(ValueError):
        content_revision(a)


def test_revision_requires_object() -> None:
    with pytest.raises(TypeError):
        content_revision([])  # type: ignore[arg-type]


def _ops(*ops: Any, base: str | None = None) -> dict[str, Any]:
    changeSet: dict[str, Any] = {"ops": list(ops)}
    if base is not None:
        changeSet["baseRevision"] = base
    return changeSet


def _error(result: ChangeSetResult) -> ChangeSetError:
    assert result.error is not None
    return result.error


def test_success_and_failure_do_not_mutate_inputs() -> None:
    doc = _doc()
    before = copy.deepcopy(doc)
    changeSet = _ops(
        {"op": "updateNode", "id": "a", "patch": {"config": {"k": 2}}, "unset": ["drop"]},
        {"op": "addNode", "node": {"id": "w", "type": "wait", "name": "W", "config": {"d": [1]}}},
    )
    changeBefore = copy.deepcopy(changeSet)
    ok = apply_changeset(doc, changeSet)
    assert ok.error is None
    okDoc: Any = ok.document
    assert okDoc["nodes"][1]["config"] == {"k": 2}
    okDoc["nodes"][3]["config"]["d"].append(2)
    assert changeSet == changeBefore and doc == before
    failed = apply_changeset(doc, _ops({"op": "removeEdge", "id": "ae"}, {"op": "removeNode", "id": "zz"}))
    assert failed.document is None
    assert _error(failed) == ChangeSetError("target-missing", 1, 'Node "zz" does not exist')
    assert doc == before


def test_checked_hashes_the_raw_document() -> None:
    doc = _doc()
    doc["nodes"][1]["config"]["x-extra"] = None
    current = content_revision(doc)
    assert apply_changeset_checked(doc, _ops({"op": "removeEdge", "id": "ae"}, base=current)).error is None
    stale = _error(apply_changeset_checked(doc, _ops(base="sha256:00")))
    assert (stale.code, stale.opIndex) == ("stale", None)
    assert stale.reason == f"Change set is based on sha256:00 but the workflow is at {current}"


@pytest.mark.parametrize(
    ("base", "shown"),
    [(None, ""), (5, "5"), (1.5, "1.5"), (True, "true"), ({}, "null"), ([], "null")],
)
def test_checked_non_string_base_revision_renders_like_java(base: Any, shown: str) -> None:
    current = content_revision(_doc())
    stale = _error(apply_changeset_checked(_doc(), {"baseRevision": base, "ops": []}))
    assert stale == ChangeSetError("stale", None, f"Change set is based on {shown} but the workflow is at {current}")


def test_checked_missing_base_revision_is_stale() -> None:
    current = content_revision(_doc())
    stale = _error(apply_changeset_checked(_doc(), _ops()))
    assert stale == ChangeSetError("stale", None, f"Change set is based on null but the workflow is at {current}")


def test_checked_rejects_non_object_change_set() -> None:
    error = _error(apply_changeset_checked(_doc(), []))  # type: ignore[arg-type]
    assert error == ChangeSetError("malformed", None, "Change set must be a JSON object")


def test_unchecked_ignores_base_revision_and_rejects_non_object() -> None:
    assert apply_changeset(_doc(), _ops({"op": "removeEdge", "id": "ae"}, base="sha256:00")).error is None
    error = _error(apply_changeset(_doc(), []))  # type: ignore[arg-type]
    assert error == ChangeSetError("malformed", None, 'A change set must have an "ops" array')


@pytest.mark.parametrize("nodeType", [{}, [], 3, None])
def test_add_node_with_non_string_type_is_malformed(nodeType: object) -> None:
    node = {"id": "x", "type": nodeType, "name": "X", "config": {}}
    error = _error(apply_changeset(_doc(), _ops({"op": "addNode", "node": node})))
    assert (error.code, error.opIndex) == ("malformed", 0)


@pytest.mark.parametrize(
    ("changeSet", "code", "index"),
    [
        ({}, "malformed", None),
        ({"ops": {}}, "malformed", None),
        (_ops(5), "malformed", 0),
        (_ops({"op": "updateNode", "id": ""}), "malformed", 0),
        (_ops({"op": "updateNode", "id": "a", "patch": {"type": "end"}}), "malformed", 0),
        (_ops({"op": "updateNode", "id": "a", "patch": {"name": ""}}), "malformed", 0),
        (_ops({"op": "updateNode", "id": "a", "unset": "k"}), "malformed", 0),
        (_ops({"op": "updateNode", "id": "a", "unset": [1]}), "malformed", 0),
        (
            _ops(
                {
                    "op": "addEdge",
                    "edge": {"id": "x", "source": "s", "target": "e", "priority": True, "isDefault": False},
                }
            ),
            "malformed",
            0,
        ),
        (
            _ops(
                {"op": "addEdge", "edge": {"id": "sa", "source": "s", "target": "e", "priority": 0, "isDefault": False}}
            ),
            "duplicate-id",
            0,
        ),
        (_ops({"op": "updateEdge", "id": "ae", "unset": ["condition"], "patch": {"condition": "y"}}), "malformed", 0),
        (_ops({"op": "updateEdge", "id": "ae", "patch": {"isDefault": 1}}), "malformed", 0),
        (_ops({"op": "updateEdge", "id": "nope"}), "target-missing", 0),
        (_ops({"op": "renameNode", "id": "nope", "newId": "x"}), "target-missing", 0),
        (_ops({"op": "metadata", "patch": {"version": "2"}}), "malformed", 0),
        (_ops({"op": "metadata"}), "malformed", 0),
    ],
)
def test_rejections(changeSet: dict[str, Any], code: str, index: int | None) -> None:
    error = _error(apply_changeset(_doc(), changeSet))
    assert (error.code, error.opIndex) == (code, index)


def test_rename_cascades_and_ordering() -> None:
    result = apply_changeset(
        _doc(),
        _ops(
            {"op": "renameNode", "id": "a", "newId": "b"},
            {"op": "updateEdge", "id": "ae", "unset": ["condition"], "patch": {"priority": 2}},
            {"op": "metadata", "patch": {"name": "N", "description": "", "version": 2}},
            {"op": "removeNode", "id": "s"},
        ),
    )
    renamed: Any = result.document
    assert renamed["edges"] == [{"id": "ae", "source": "b", "target": "e", "priority": 2, "isDefault": False}]
    assert (renamed["name"], renamed["description"]) == ("N", "")
    assert [node["id"] for node in renamed["nodes"]] == ["b", "e"]
