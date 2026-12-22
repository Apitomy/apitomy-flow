"""Structural preflight (mirrors Java ``WorkflowShape``), over raw JSON or a constructed model.

Both entry points apply identical per-node configuration checks, so raw documents and models report the
same codes in the same order. Any shape problem stops validation before semantic traversal.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from ..model import NodeType, Workflow
from . import ValidationProblem, ValidationSeverity

_NODE_TYPES = {t.value: t for t in NodeType}
_FIELD_TEXT = ("type", "description", "label", "widget", "contextKey")


def _is_list(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, str | bytes)


def _blank(value: object) -> bool:
    return not isinstance(value, str) or value.strip() == ""


def _string_keys(value: Mapping[Any, Any]) -> bool:
    return all(isinstance(key, str) for key in value)


class _Collector:
    __slots__ = ("problems",)

    def __init__(self) -> None:
        self.problems: list[ValidationProblem] = []

    def error(self, code: str, message: str, nodeId: str | None = None, edgeId: str | None = None) -> None:
        self.problems.append(ValidationProblem(code, ValidationSeverity.ERROR, nodeId, edgeId, None, message))

    def check(self, valid: bool, code: str, path: str, expected: str, nodeId: str | None) -> None:
        if not valid:
            self.error(code, f"{path} must be {expected}", nodeId)


def validate_shape(data: object) -> tuple[ValidationProblem, ...]:
    """Preflight a raw JSON workflow document before any model construction.

    Reports ``INVALID_WORKFLOW`` for a non-object document or non-array ``nodes``/``edges``; otherwise the
    Java ``WorkflowShape`` checks over raw entries. Raw values with no valid model form map to the matching
    Java code (a non-string ID is ``MISSING_NODE_ID``, an unknown kind ``INVALID_NODE_TYPE``, a non-numeric
    coordinate ``INVALID_NODE_POSITION``, a non-string endpoint ``MISSING_EDGE_SOURCE``/``TARGET``).
    """
    out = _Collector()
    if not isinstance(data, Mapping):
        out.error("INVALID_WORKFLOW", "Workflow must be an object")
        return tuple(out.problems)
    nodes = data.get("nodes")
    edges = data.get("edges")
    for key, value in (("nodes", nodes), ("edges", edges)):
        if value is not None and not _is_list(value):
            out.error("INVALID_WORKFLOW", f"{key} must be a list")
    if out.problems:
        return tuple(out.problems)
    for entry in nodes or ():
        if not isinstance(entry, Mapping):
            out.error("INVALID_NODE", "Node must be an object")
            continue
        rawId = entry.get("id")
        nodeId = rawId if isinstance(rawId, str) else None
        kind = _NODE_TYPES.get(entry["type"]) if isinstance(entry.get("type"), str) else None
        _node(out, nodeId, kind, _raw_position_ok(entry.get("position")))
        config = entry.get("config")
        _config(out, nodeId, kind, config if isinstance(config, Mapping) else {})
    for entry in edges or ():
        if not isinstance(entry, Mapping):
            out.error("INVALID_EDGE", "Edge must be an object")
            continue
        rawId = entry.get("id")
        _edge(out, rawId if isinstance(rawId, str) else None, entry.get("source"), entry.get("target"))
    return tuple(out.problems)


def _raw_position_ok(position: object) -> bool:
    if position is None:
        return True
    if not isinstance(position, Mapping):
        return False
    for axis in ("x", "y"):
        value = position.get(axis)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            return False
    return True


def model_shape(workflow: Workflow | None) -> tuple[ValidationProblem, ...]:
    """Apply the Java ``WorkflowShape`` checks to a constructed model."""
    out = _Collector()
    if workflow is None:
        out.error("INVALID_WORKFLOW", "Workflow must be an object")
        return tuple(out.problems)
    for node in workflow.nodes:
        if node is None:
            out.error("INVALID_NODE", "Node must be an object")
            continue
        position = node.position
        positionOk = position is None or (math.isfinite(position.x) and math.isfinite(position.y))
        _node(out, node.id, node.type, positionOk)
        _config(out, node.id, node.type, node.config)
    for edge in workflow.edges:
        if edge is None:
            out.error("INVALID_EDGE", "Edge must be an object")
            continue
        _edge(out, edge.id, edge.source, edge.target)
    return tuple(out.problems)


def _node(out: _Collector, nodeId: str | None, kind: NodeType | None, positionOk: bool) -> None:
    out.check(not _blank(nodeId), "MISSING_NODE_ID", "id", "a non-blank string", nodeId)
    out.check(kind is not None, "INVALID_NODE_TYPE", "type", "a supported node kind", nodeId)
    out.check(positionOk, "INVALID_NODE_POSITION", "position", "finite coordinates", nodeId)


def _edge(out: _Collector, edgeId: str | None, source: object, target: object) -> None:
    if _blank(edgeId):
        out.error("MISSING_EDGE_ID", "Edge must have an ID", None, edgeId)
    if _blank(source):
        out.error("MISSING_EDGE_SOURCE", "Edge must have a source", None, edgeId)
    if _blank(target):
        out.error("MISSING_EDGE_TARGET", "Edge must have a target", None, edgeId)


def _optional_string(out: _Collector, config: Mapping[str, Any], key: str, code: str, nodeId: str | None) -> None:
    value = config.get(key)
    out.check(value is None or isinstance(value, str), code, f"config.{key}", "a string", nodeId)


def _config(out: _Collector, nodeId: str | None, kind: NodeType | None, config: Mapping[str, Any]) -> None:
    if kind is NodeType.ACTION:
        _optional_string(out, config, "actionType", "INVALID_ACTION_TYPE_VALUE", nodeId)
    if kind is NodeType.HUMAN_TASK:
        _optional_string(out, config, "title", "INVALID_TASK_TITLE", nodeId)
        _optional_string(out, config, "description", "INVALID_TASK_DESCRIPTION", nodeId)
        _optional_string(out, config, "body", "INVALID_TASK_BODY", nodeId)
        assignees = config.get("assignees")
        out.check(
            assignees is None or (_is_list(assignees) and all(isinstance(a, str) for a in assignees)),
            "INVALID_TASK_ASSIGNEES",
            "config.assignees",
            "a list of strings",
            nodeId,
        )
        _optional_string(out, config, "timeout", "INVALID_HUMAN_TASK_TIMEOUT", nodeId)
    if kind is NodeType.WAIT:
        _optional_string(out, config, "duration", "INVALID_WAIT_DURATION", nodeId)
    if kind is NodeType.RECEIVE_EVENT:
        _optional_string(out, config, "eventType", "INVALID_EVENT_TYPE_VALUE", nodeId)
        _optional_string(out, config, "timeout", "INVALID_RECEIVE_EVENT_TIMEOUT", nodeId)
        _optional_string(out, config, "lookback", "INVALID_LOOKBACK", nodeId)
        match = config.get("match")
        out.check(
            match is None or (_is_list(match) and all(isinstance(m, str) for m in match)),
            "INVALID_MATCH_TYPE",
            "config.match",
            "a list of strings",
            nodeId,
        )
        key = config.get("correlationKey")
        out.check(
            key is None
            or (
                isinstance(key, Mapping)
                and (key.get("subscriptionKey") is None or isinstance(key.get("subscriptionKey"), str))
                and (key.get("eventKey") is None or isinstance(key.get("eventKey"), str))
            ),
            "INVALID_CORRELATION_KEY",
            "config.correlationKey",
            "an object with string subscriptionKey and eventKey",
            nodeId,
        )
    if kind in (NodeType.ACTION, NodeType.HUMAN_TASK):
        inputs = config.get("inputs")
        out.check(
            inputs is None or (isinstance(inputs, Mapping) and _string_keys(inputs)),
            "INVALID_INPUTS_TYPE",
            "config.inputs",
            "a map with string keys",
            nodeId,
        )
    if kind is NodeType.START:
        _definitions(out, config.get("inputs"), "inputs", "INVALID_INPUT_DEFINITION", False, nodeId)
    if kind in (NodeType.ACTION, NodeType.HUMAN_TASK, NodeType.RECEIVE_EVENT):
        _definitions(
            out, config.get("outputs"), "outputs", "INVALID_OUTPUT_DEFINITION", kind is NodeType.RECEIVE_EVENT, nodeId
        )


def _definitions(out: _Collector, value: object, key: str, code: str, eventMappings: bool, nodeId: str | None) -> None:
    if value is None:
        return
    if not _is_list(value):
        listCode = "INVALID_INPUTS_TYPE" if key == "inputs" else "INVALID_OUTPUTS_TYPE"
        out.check(False, listCode, f"config.{key}", "a list", nodeId)
        return
    assert isinstance(value, Sequence)
    for i, entry in enumerate(value):
        path = f"config.{key}[{i}]"
        if not isinstance(entry, Mapping):
            out.check(False, "MISSING_OUTPUT_CONTEXT_KEY" if eventMappings else code, path, "an object", nodeId)
            continue
        out.check(_string_keys(entry), code, path, "an object with string keys", nodeId)
        if eventMappings:
            contextKey = entry.get("contextKey")
            expression = entry.get("expression")
            out.check(
                contextKey is None or isinstance(contextKey, str),
                "MISSING_OUTPUT_CONTEXT_KEY",
                f"{path}.contextKey",
                "a string",
                nodeId,
            )
            out.check(
                expression is None or isinstance(expression, str),
                "MISSING_OUTPUT_EXPRESSION",
                f"{path}.expression",
                "a string",
                nodeId,
            )
            continue
        out.check(isinstance(entry.get("name"), str), code, f"{path}.name", "a string", nodeId)
        for field in _FIELD_TEXT:
            fieldValue = entry.get(field)
            out.check(fieldValue is None or isinstance(fieldValue, str), code, f"{path}.{field}", "a string", nodeId)
        required = entry.get("required")
        out.check(required is None or isinstance(required, bool), code, f"{path}.required", "a boolean", nodeId)
        options = entry.get("options")
        out.check(options is None or _is_list(options), code, f"{path}.options", "a list", nodeId)
        if _is_list(options):
            assert isinstance(options, Sequence)
            for j, option in enumerate(options):
                out.check(
                    isinstance(option, Mapping)
                    and _string_keys(option)
                    and (option.get("label") is None or isinstance(option.get("label"), str))
                    and (option.get("value") is None or isinstance(option.get("value"), str)),
                    "MALFORMED_OUTPUT_OPTION",
                    f"{path}.options[{j}]",
                    "an object with string keys and string label/value",
                    nodeId,
                )
