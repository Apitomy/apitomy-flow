"""Editor change sets applied to raw workflow JSON documents.

Semantics, validation order and error codes mirror Java ``ChangeSets`` and the browser ``applyChangeSet``.
Rejections are values (:class:`ChangeSetResult` with an :class:`ChangeSetError`), never exceptions.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from apitomy_flow.snapshots import JsonValue

from .revision import content_revision

_NODE_TYPES = frozenset({"start", "end", "action", "human-task", "receive-event", "wait"})
_REQUIRED_EDGE_FIELDS = ("id", "source", "target", "priority", "isDefault")
_METADATA_KEYS = frozenset({"name", "description", "version"})


@dataclass(frozen=True)
class ChangeSetError:
    """Why a change set was rejected.

    ``code`` is one of ``target-missing``, ``duplicate-id``, ``edge-endpoint-missing``, ``malformed``,
    ``read-only`` or ``stale``; ``opIndex`` is the failing op index or ``None`` for whole-set failures.
    """

    code: str
    opIndex: int | None
    reason: str


@dataclass(frozen=True)
class ChangeSetResult:
    """Outcome of applying a change set: exactly one of ``document`` (applied) or ``error`` (rejected)."""

    document: dict[str, JsonValue] | None = None
    error: ChangeSetError | None = None


class _OpFailure(Exception):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def apply_changeset(document: Mapping[str, JsonValue], change_set: Mapping[str, JsonValue]) -> ChangeSetResult:
    """Apply every op of ``change_set`` atomically to a deep copy of ``document``, ignoring ``baseRevision``.

    Mirrors Java ``ChangeSets.apply`` and the browser ``applyChangeSet``. Neither input is mutated.
    """
    if not isinstance(document, Mapping):
        raise TypeError("workflow must be a JSON object")
    ops = change_set.get("ops") if isinstance(change_set, Mapping) else None
    if not isinstance(ops, list):
        return _rejected("malformed", None, 'A change set must have an "ops" array')
    draft: dict[str, Any] = copy.deepcopy(dict(document))
    for index, op in enumerate(ops):
        try:
            _apply_op(draft, op)
        except _OpFailure as failure:
            return _rejected(failure.code, index, failure.reason)
    return ChangeSetResult(document=draft)


def apply_changeset_checked(document: Mapping[str, JsonValue], change_set: Mapping[str, JsonValue]) -> ChangeSetResult:
    """Apply ``change_set`` only if its ``baseRevision`` equals :func:`content_revision` of the raw ``document``.

    Mirrors Java ``ChangeSets.applyChecked`` and the browser ``applyChangeSetChecked``: a missing or different
    ``baseRevision`` is rejected as ``stale`` without an op index. Neither input is mutated.
    """
    if not isinstance(change_set, Mapping):
        return _rejected("malformed", None, "Change set must be a JSON object")
    current = content_revision(document)
    base = _java_text(change_set["baseRevision"]) if "baseRevision" in change_set else "null"
    if base != current:
        return _rejected("stale", None, f"Change set is based on {base} but the workflow is at {current}")
    return apply_changeset(document, change_set)


def _java_text(value: object) -> str:
    """Render ``value`` like Jackson's ``JsonNode.asString(null)`` concatenated into a Java string."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, int | float):
        return str(value)
    return "null"


def _rejected(code: str, opIndex: int | None, reason: str) -> ChangeSetResult:
    return ChangeSetResult(error=ChangeSetError(code, opIndex, reason))


def _is_string(value: object) -> bool:
    return isinstance(value, str) and value != ""


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _has_id(value: object, id: str) -> bool:
    return isinstance(value, str) and value == id


def _require_object(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _OpFailure("malformed", f"{label} must be an object")
    return value


def _require_string(op: dict[str, Any], key: str) -> str:
    value = op.get(key)
    if not isinstance(value, str) or value == "":
        raise _OpFailure("malformed", f'"{key}" must be a non-empty string')
    return value


def _optional_patch(op: dict[str, Any]) -> dict[str, Any]:
    return _require_object(op["patch"], '"patch"') if "patch" in op else {}


def _unset_list(op: dict[str, Any]) -> list[str]:
    if "unset" not in op:
        return []
    unset = op["unset"]
    if not isinstance(unset, list) or not all(_is_string(key) for key in unset):
        raise _OpFailure("malformed", '"unset" must be an array of strings')
    return list(unset)


def _find(items: list[Any], id: str) -> dict[str, Any] | None:
    return next((item for item in items if isinstance(item, dict) and _has_id(item.get("id"), id)), None)


def _without(items: list[Any], drop: Any) -> None:
    items[:] = [item for item in items if not (isinstance(item, dict) and drop(item))]


def _require_endpoints(draft: dict[str, Any], source: object, target: object) -> None:
    for id in (source, target):
        if not isinstance(id, str) or _find(draft["nodes"], id) is None:
            raise _OpFailure("edge-endpoint-missing", f'Edge endpoint "{id}" does not exist')


def _apply_op(draft: dict[str, Any], raw: object) -> None:
    op = _require_object(raw, "Each op")
    kind = op.get("op")
    kind = kind if isinstance(kind, str) else ""
    if kind == "addNode":
        _add_node(draft, op)
    elif kind == "updateNode":
        _update_node(draft, op)
    elif kind == "renameNode":
        _rename_node(draft, op)
    elif kind == "removeNode":
        _remove_node(draft, op)
    elif kind == "addEdge":
        _add_edge(draft, op)
    elif kind == "updateEdge":
        _update_edge(draft, op)
    elif kind == "removeEdge":
        id = _require_string(op, "id")
        if _find(draft["edges"], id) is None:
            raise _OpFailure("target-missing", f'Edge "{id}" does not exist')
        _without(draft["edges"], lambda edge: _has_id(edge.get("id"), id))
    elif kind == "metadata":
        _metadata(draft, op)
    else:
        raise _OpFailure("malformed", f'Unknown op "{kind}"')


def _add_node(draft: dict[str, Any], op: dict[str, Any]) -> None:
    node = _require_object(op.get("node"), '"node"')
    if (
        not _is_string(node.get("id"))
        or not isinstance(node.get("type"), str)
        or node["type"] not in _NODE_TYPES
        or not _is_string(node.get("name"))
        or not isinstance(node.get("config"), dict)
    ):
        raise _OpFailure("malformed", "addNode requires a node with id, a known type, name and an object config")
    if _find(draft["nodes"], node["id"]) is not None:
        raise _OpFailure("duplicate-id", f'Node "{node["id"]}" already exists')
    draft["nodes"].append(copy.deepcopy(node))


def _update_node(draft: dict[str, Any], op: dict[str, Any]) -> None:
    id = _require_string(op, "id")
    patch = _optional_patch(op)
    unset = _unset_list(op)
    for key in patch:
        if key not in ("name", "config"):
            raise _OpFailure("malformed", f'updateNode patch may only contain "name" and "config", not "{key}"')
    if "name" in patch and not _is_string(patch["name"]):
        raise _OpFailure("malformed", '"patch.name" must be a non-empty string')
    config = _require_object(patch["config"], '"patch.config"') if "config" in patch else {}
    for key in unset:
        if key in config:
            raise _OpFailure("malformed", f'"{key}" appears in both patch.config and unset')
    node = _find(draft["nodes"], id)
    if node is None:
        raise _OpFailure("target-missing", f'Node "{id}" does not exist')
    if "name" in patch:
        node["name"] = patch["name"]
    existing = node.get("config")
    merged = copy.deepcopy(existing) if isinstance(existing, dict) else {}
    merged.update(copy.deepcopy(config))
    for key in unset:
        merged.pop(key, None)
    node["config"] = merged


def _rename_node(draft: dict[str, Any], op: dict[str, Any]) -> None:
    id = _require_string(op, "id")
    newId = _require_string(op, "newId")
    node = _find(draft["nodes"], id)
    if node is None:
        raise _OpFailure("target-missing", f'Node "{id}" does not exist')
    if newId == id:
        return
    if _find(draft["nodes"], newId) is not None:
        raise _OpFailure("duplicate-id", f'Node "{newId}" already exists')
    node["id"] = newId
    for edge in draft["edges"]:
        if isinstance(edge, dict):
            for end in ("source", "target"):
                if _has_id(edge.get(end), id):
                    edge[end] = newId


def _remove_node(draft: dict[str, Any], op: dict[str, Any]) -> None:
    id = _require_string(op, "id")
    if _find(draft["nodes"], id) is None:
        raise _OpFailure("target-missing", f'Node "{id}" does not exist')
    _without(draft["nodes"], lambda node: _has_id(node.get("id"), id))
    _without(draft["edges"], lambda edge: _has_id(edge.get("source"), id) or _has_id(edge.get("target"), id))


def _add_edge(draft: dict[str, Any], op: dict[str, Any]) -> None:
    edge = _require_object(op.get("edge"), '"edge"')
    if (
        not _is_string(edge.get("id"))
        or not _is_string(edge.get("source"))
        or not _is_string(edge.get("target"))
        or not _is_number(edge.get("priority"))
        or not isinstance(edge.get("isDefault"), bool)
    ):
        raise _OpFailure("malformed", "addEdge requires id, source, target, a numeric priority and a boolean isDefault")
    if _find(draft["edges"], edge["id"]) is not None:
        raise _OpFailure("duplicate-id", f'Edge "{edge["id"]}" already exists')
    _require_endpoints(draft, edge["source"], edge["target"])
    draft["edges"].append(copy.deepcopy(edge))


def _update_edge(draft: dict[str, Any], op: dict[str, Any]) -> None:
    id = _require_string(op, "id")
    patch = _optional_patch(op)
    unset = _unset_list(op)
    if "id" in patch:
        raise _OpFailure("malformed", 'updateEdge patch may not change "id"')
    for key in unset:
        if key in _REQUIRED_EDGE_FIELDS:
            raise _OpFailure("malformed", f'"{key}" is required and cannot be unset')
    for key in unset:
        if key in patch:
            raise _OpFailure("malformed", f'"{key}" appears in both patch and unset')
    if (
        ("source" in patch and not _is_string(patch["source"]))
        or ("target" in patch and not _is_string(patch["target"]))
        or ("priority" in patch and not _is_number(patch["priority"]))
        or ("isDefault" in patch and not isinstance(patch["isDefault"], bool))
    ):
        raise _OpFailure("malformed", "updateEdge patch has a field of the wrong type")
    edge = _find(draft["edges"], id)
    if edge is None:
        raise _OpFailure("target-missing", f'Edge "{id}" does not exist')
    merged = copy.deepcopy(edge)
    merged.update(copy.deepcopy(patch))
    for key in unset:
        merged.pop(key, None)
    _require_endpoints(draft, merged.get("source"), merged.get("target"))
    edge.clear()
    edge.update(merged)


def _metadata(draft: dict[str, Any], op: dict[str, Any]) -> None:
    patch = _require_object(op.get("patch"), '"patch"')
    for key in patch:
        if key not in _METADATA_KEYS:
            raise _OpFailure("malformed", f'metadata patch may only contain name, description and version, not "{key}"')
    if (
        ("name" in patch and not _is_string(patch["name"]))
        or ("description" in patch and not isinstance(patch["description"], str))
        or ("version" in patch and not _is_number(patch["version"]))
    ):
        raise _OpFailure("malformed", "metadata patch has a field of the wrong type")
    draft.update(copy.deepcopy(patch))
