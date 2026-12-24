"""Explicit JSON codecs for workflows and instances.

Field names, order, null handling, and enum spellings match the Java Jackson wire format. Unknown fields
are ignored on decode (Jackson 3 default). Decoding rejects wrong types instead of coercing them; encoding
returns detached plain data and rejects non-JSON payloads with :class:`TypeError`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from .model import (
    ActiveBranch,
    HistoryEntry,
    InstanceStatus,
    NodeType,
    Position,
    Workflow,
    WorkflowEdge,
    WorkflowInstance,
    WorkflowNode,
)
from .snapshots import JsonValue, require_finite, thaw
from .temporal import Instant


def _object(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _optional_object(data: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    value = data.get(key)
    return None if value is None else _object(value, key)


def _optional_list(data: Mapping[str, Any], key: str) -> Sequence[Any] | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, str | bytes) or isinstance(value, Mapping) or not isinstance(value, Sequence):
        raise ValueError(f"{key} must be a JSON array")
    return value


def _text(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None or isinstance(value, str):
        return value
    raise ValueError(f"{key} must be a string")


def _int(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value


def _bool(data: Mapping[str, Any], key: str) -> bool:
    value = data.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be a boolean")
    return value


def _number(data: Mapping[str, Any], key: str) -> float:
    value = data.get(key)
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{key} must be a number")
    return float(value)


def _instant(data: Mapping[str, Any], key: str) -> Instant | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be an ISO-8601 instant string")
    try:
        return Instant.parse(value)
    except ValueError as error:
        raise ValueError(f"{key}: {error}") from error


def _enum[E: (NodeType, InstanceStatus)](data: Mapping[str, Any], key: str, enum: type[E]) -> E | None:
    value = data.get(key)
    if value is None:
        return None
    try:
        return enum(value)
    except ValueError as error:
        raise ValueError(f"{key} has unknown value {value!r}") from error


def _instant_text(value: Instant | None) -> str | None:
    return None if value is None else str(value)


def _node_from_dict(data: object) -> WorkflowNode | None:
    if data is None:
        return None
    node = _object(data, "node")
    positionData = _optional_object(node, "position")
    position = None if positionData is None else Position(_number(positionData, "x"), _number(positionData, "y"))
    return WorkflowNode(
        _text(node, "id"),
        _enum(node, "type", NodeType),
        _text(node, "name"),
        _optional_object(node, "config"),
        position,
    )


def _edge_from_dict(data: object) -> WorkflowEdge | None:
    if data is None:
        return None
    edge = _object(data, "edge")
    return WorkflowEdge(
        _text(edge, "id"),
        _text(edge, "source"),
        _text(edge, "target"),
        _text(edge, "condition"),
        _int(edge, "priority") or 0,
        _bool(edge, "isDefault"),
        _text(edge, "label"),
        _bool(edge, "isTimeout"),
    )


def workflow_from_dict(data: Mapping[str, object]) -> Workflow:
    """Decode a workflow from wire data.

    Raises:
        ValueError: on wrong field types or unknown enum values.
    """
    workflow = _object(data, "workflow")
    nodes = _optional_list(workflow, "nodes")
    edges = _optional_list(workflow, "edges")
    return Workflow(
        _text(workflow, "id"),
        _text(workflow, "name"),
        _text(workflow, "description"),
        _int(workflow, "version"),
        None if nodes is None else [_node_from_dict(node) for node in nodes],
        None if edges is None else [_edge_from_dict(edge) for edge in edges],
    )


def _node_to_dict(node: WorkflowNode | None) -> dict[str, JsonValue] | None:
    if node is None:
        return None
    position = None if node.position is None else {"x": float(node.position.x), "y": float(node.position.y)}
    return {
        "id": node.id,
        "type": None if node.type is None else node.type.value,
        "name": node.name,
        "config": thaw(node.config),
        "position": position,  # type: ignore[dict-item]
    }


def _edge_to_dict(edge: WorkflowEdge | None) -> dict[str, JsonValue] | None:
    if edge is None:
        return None
    result: dict[str, JsonValue] = {
        "id": edge.id,
        "source": edge.source,
        "target": edge.target,
        "condition": edge.condition,
        "priority": edge.priority,
        "isDefault": edge.is_default,
        "label": edge.label,
    }
    if edge.is_timeout:
        result["isTimeout"] = True
    return result


def workflow_to_dict(workflow: Workflow) -> dict[str, JsonValue]:
    """Encode a workflow as detached wire data."""
    return {
        "id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "version": workflow.version,
        "nodes": [_node_to_dict(node) for node in workflow.nodes],
        "edges": [_edge_to_dict(edge) for edge in workflow.edges],
    }


def _text_list(data: Mapping[str, Any], key: str) -> Sequence[str] | None:
    values = _optional_list(data, key)
    if values is not None and not all(isinstance(value, str) for value in values):
        raise ValueError(f"{key} must be an array of strings")
    return values


def _history_from_dict(data: object) -> HistoryEntry:
    entry = _object(data, "history entry")
    result = HistoryEntry(
        _text(entry, "nodeId"),
        _text(entry, "nodeName"),
        _text(entry, "edgeId"),
        _text(entry, "edgeCondition"),
        _instant(entry, "enteredOn"),
        _instant(entry, "completedOn"),
        _optional_object(entry, "output"),
        _text(entry, "branchId"),
        _optional_object(entry, "input"),
        _text(entry, "title"),
        _text(entry, "body"),
        _text_list(entry, "assignees"),
    )
    require_finite(result.output, "output")
    require_finite(result.input, "input")
    return result


def _history_to_dict(entry: HistoryEntry) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {
        "nodeId": entry.node_id,
        "nodeName": entry.node_name,
        "edgeId": entry.edge_id,
        "edgeCondition": entry.edge_condition,
        "enteredOn": _instant_text(entry.entered_on),
        "completedOn": _instant_text(entry.completed_on),
        "output": None if entry.output is None else thaw(entry.output),
        "branchId": entry.branch_id,
    }
    if entry.input is not None:
        result["input"] = thaw(entry.input)
    if entry.title is not None:
        result["title"] = entry.title
    if entry.body is not None:
        result["body"] = entry.body
    if entry.assignees is not None:
        result["assignees"] = list(entry.assignees)
    return result


def _join_arrivals(data: Mapping[str, Any]) -> dict[str, list[str]] | None:
    arrivals = _optional_object(data, "joinArrivals")
    if arrivals is None:
        return None
    result: dict[str, list[str]] = {}
    for key in arrivals:
        edges = _optional_list(arrivals, key)
        if edges is None or not all(isinstance(edge, str) for edge in edges):
            raise ValueError(f"joinArrivals.{key} must be an array of strings")
        result[key] = list(edges)
    return result


def instance_from_dict(data: Mapping[str, object]) -> WorkflowInstance:
    """Decode a workflow instance from wire data.

    Raises:
        ValueError: on wrong field types, malformed instants, unknown enum values, or non-finite numbers.
    """
    instance = _object(data, "instance")
    history = _optional_list(instance, "history")
    branches = _optional_list(instance, "activeBranches")
    activeBranches = None
    if branches is not None:
        activeBranches = []
        for branch in branches:
            branchData = _object(branch, "activeBranches entry")
            activeBranches.append(ActiveBranch(_text(branchData, "branchId"), _text(branchData, "nodeId")))
    result = WorkflowInstance(
        _text(instance, "id"),
        _text(instance, "workflowId"),
        _text(instance, "currentNodeId"),
        _enum(instance, "status", InstanceStatus),
        _optional_object(instance, "context"),
        None if history is None else [_history_from_dict(entry) for entry in history],
        activeBranches,
        _join_arrivals(instance),
        _text(instance, "failureReason"),
        _instant(instance, "createdOn"),
        _instant(instance, "updatedOn"),
    )
    require_finite(result.context, "context")
    return result


def instance_to_dict(instance: WorkflowInstance) -> dict[str, JsonValue]:
    """Encode a workflow instance as detached wire data.

    Raises:
        TypeError: if a payload holds an opaque (non-JSON) value.
    """
    return {
        "id": instance.id,
        "workflowId": instance.workflow_id,
        "currentNodeId": instance.current_node_id,
        "status": None if instance.status is None else instance.status.value,
        "context": None if instance.context is None else thaw(instance.context),
        "history": None if instance.history is None else [_history_to_dict(entry) for entry in instance.history],
        "activeBranches": [
            {"branchId": branch.branch_id, "nodeId": branch.node_id} for branch in instance.active_branches
        ],
        "joinArrivals": thaw(instance.join_arrivals),
        "failureReason": instance.failure_reason,
        "createdOn": _instant_text(instance.created_on),
        "updatedOn": _instant_text(instance.updated_on),
    }


def _dump(value: JsonValue) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except ValueError as error:
        raise TypeError(f"value is not JSON serializable: {error}") from error


def _load(text: str) -> Mapping[str, object]:
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def load_workflow(text: str) -> Workflow:
    """Parse workflow JSON text."""
    return workflow_from_dict(_load(text))


def dump_workflow(workflow: Workflow) -> str:
    """Serialize a workflow to compact JSON text."""
    return _dump(workflow_to_dict(workflow))


def load_instance(text: str) -> WorkflowInstance:
    """Parse workflow instance JSON text."""
    return instance_from_dict(_load(text))


def dump_instance(instance: WorkflowInstance) -> str:
    """Serialize a workflow instance to compact JSON text."""
    return _dump(instance_to_dict(instance))
