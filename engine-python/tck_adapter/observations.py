"""Convert actual Python engine values, instances and exceptions into protocol observation JSON.

Every field is read from the real object; nothing is derived from topology or expected results.
"""

import math
from enum import Enum
from typing import Any

from apitomy_flow import (
    WorkflowError,
    WorkflowInstance,
    WorkflowStateError,
    WorkflowValidationError,
    thaw,
)
from apitomy_flow.expressions import ExpressionError
from apitomy_flow.validation import ValidationProblem


class ScriptedFailure(Exception):
    """Raised by a host executor, provider, handler or listener because its script said ``throw``."""


class HarnessFailure(Exception):
    """Raised when a script is exhausted or invalid; the harness error is recorded separately."""


def lower(value: Enum | None) -> str | None:
    """Return an enum constant's lower-hyphenated wire spelling (``RESULT_VALIDATION`` -> ``result-validation``)."""
    return None if value is None else value.name.lower().replace("_", "-")


def is_mapped(error: BaseException) -> bool:
    """Return whether :func:`normalized_error` maps ``error`` to a category other than ``harness``."""
    return isinstance(
        error,
        WorkflowError
        | WorkflowValidationError
        | ExpressionError
        | WorkflowStateError
        | ValueError
        | TypeError
        | ScriptedFailure
        | HarnessFailure,
    )


def normalized_error(error: BaseException | None) -> dict[str, Any] | None:
    """Normalize an exception to the closed categories of ``protocol.schema.json#/$defs/normalizedError``."""
    if error is None:
        return None
    result: dict[str, Any]
    if isinstance(error, WorkflowError):
        result = {"category": "workflow-error", "phase": error.phase.value}
        for key in ("nodeId", "edgeId", "expression", "field"):
            if getattr(error, key) is not None:
                result[key] = getattr(error, key)
    elif isinstance(error, WorkflowValidationError):
        result = {"category": "validation"}
    elif isinstance(error, ExpressionError):
        result = {"category": "expression"}
        if error.expression is not None:
            result["expression"] = error.expression
    elif isinstance(error, WorkflowStateError):
        result = {"category": "invalid-call"}
    elif isinstance(error, ValueError | TypeError):
        result = {"category": "invalid-argument"}
    elif isinstance(error, ScriptedFailure):
        result = {"category": "scripted"}
    else:
        result = {"category": "harness"}
    if str(error):
        result["message"] = str(error)
    return result


def is_json(value: object) -> bool:
    """Return whether ``value`` has a finite JSON form (string-keyed objects, lists, scalars)."""
    if value is None or isinstance(value, str | bool | int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and is_json(item) for key, item in value.items())
    if isinstance(value, list):
        return all(is_json(item) for item in value)
    return False


def typed_value(value: object) -> dict[str, Any] | None:
    """Tag an expression result as ``json`` or ``nonFinite``; ``None`` when it has no JSON form."""
    if isinstance(value, float) and not math.isfinite(value):
        text = "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
        return {"kind": "nonFinite", "value": text}
    plain = thaw(value) if not is_json(value) else value
    if not is_json(plain):
        return None
    return {"kind": "json", "value": plain}


def problems(found: list[ValidationProblem] | tuple[ValidationProblem, ...]) -> list[dict[str, Any]]:
    """Serialize validation problems as code/severity/node/edge/field tuples in engine order."""
    return [problem.to_dict() for problem in found]


def checkpoint(instance: WorkflowInstance) -> dict[str, Any]:
    """Return the behavioral checkpoint of an actual instance per the README observation contract."""
    history: list[dict[str, Any]] = []
    for entry in instance.history or ():
        visit: dict[str, Any] = {
            "nodeId": entry.node_id,
            "branchId": entry.branch_id,
            "edgeId": entry.edge_id,
            "completed": entry.completed_on is not None,
            "output": thaw(entry.output),
        }
        if entry.input is not None:
            visit["input"] = thaw(entry.input)
        if entry.title is not None:
            visit["title"] = entry.title
        if entry.body is not None:
            visit["body"] = entry.body
        if entry.assignees is not None:
            visit["assignees"] = list(entry.assignees)
        history.append(visit)
    return {
        "instanceId": instance.id,
        "workflowId": instance.workflow_id,
        "status": None if instance.status is None else instance.status.value,
        "currentNodeId": instance.current_node_id,
        "context": thaw(instance.context),
        "activeBranches": [{"branchId": b.branch_id, "nodeId": b.node_id} for b in instance.active_branches],
        "joinArrivals": thaw(instance.join_arrivals),
        "failureReason": instance.failure_reason,
        "history": history,
    }
