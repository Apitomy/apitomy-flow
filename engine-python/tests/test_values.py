"""Input resolution, history inputs, result/output validation, and output mapping."""

from typing import Any

import pytest
from workflows import node

from apitomy_flow import WorkflowInstance, WorkflowNode, workflow_from_dict
from apitomy_flow.errors import WorkflowError, WorkflowErrorPhase
from apitomy_flow.expressions import ExpressionError
from apitomy_flow.spi import NodeResult, NodeResultStatus
from apitomy_flow.values import (
    context_keys,
    merge_output,
    recorded_inputs,
    resolve_inputs,
    validate_outputs,
    validate_result,
)


def build(kind: str, config: dict[str, Any]) -> WorkflowNode:
    model = workflow_from_dict({"id": "w", "nodes": [node("n", kind, config)], "edges": []})
    result = model.nodes[0]
    assert result is not None
    return result


def instance(context: dict[str, Any] | None) -> WorkflowInstance:
    return WorkflowInstance("i", "w", "n", None, context, [], None, None, None, None, None)


def test_inputs_resolve_strings_and_keep_literals() -> None:
    actionNode = build(
        "action",
        {"actionType": "t", "inputs": {"a": "context.x + 1", "b": 5, "c": None, "d": "  ", "e": {"k": "x"}, "f": ""}},
    )
    assert resolve_inputs(actionNode, {"x": 2}) == {"a": 3, "b": 5, "c": None, "d": None, "e": {"k": "x"}, "f": None}


def test_human_task_inputs_resolve_and_other_types_are_empty() -> None:
    assert resolve_inputs(build("human-task", {"inputs": {"a": "context.x"}}), {"x": 1}) == {"a": 1}
    assert resolve_inputs(build("wait", {"duration": "PT1S"}), {}) == {}


def test_input_resolution_failure_is_structured() -> None:
    actionNode = build("action", {"actionType": "t", "inputs": {"ok": "1", "bad": "x +"}})
    with pytest.raises(WorkflowError) as caught:
        resolve_inputs(actionNode, {})
    error = caught.value
    assert (error.phase, error.nodeId, error.field, error.expression) == (
        WorkflowErrorPhase.INPUT_RESOLUTION,
        "n",
        "bad",
        "x +",
    )
    assert isinstance(error.__cause__, ExpressionError)


def test_unsupported_syntax_is_input_resolution_failure() -> None:
    actionNode = build("action", {"actionType": "t", "inputs": {"a": "context.x.size()"}})
    with pytest.raises(WorkflowError) as caught:
        resolve_inputs(actionNode, {"x": [1]})
    cause = caught.value.__cause__
    assert isinstance(cause, ExpressionError) and cause.category == "unsupported"
    assert caught.value.phase is WorkflowErrorPhase.INPUT_RESOLUTION


def test_recorded_inputs() -> None:
    startNode = build("start", {"inputs": [{"name": "a"}, {"name": "b"}, {"type": "string"}]})
    assert recorded_inputs(startNode, {"a": None, "z": 1}) == {"a": None}
    assert recorded_inputs(build("start", {"inputs": []}), {"a": 1}) is None
    assert recorded_inputs(build("action", {"actionType": "t", "inputs": {}}), {}) is None
    assert recorded_inputs(build("action", {"actionType": "t", "inputs": {"a": "context.x"}}), {"x": 1}) == {"a": 1}
    assert recorded_inputs(build("end", {}), {}) is None


def test_recorded_inputs_are_quiet_but_execution_still_fails() -> None:
    actionNode = build("action", {"actionType": "t", "inputs": {"a": "x +"}})
    assert recorded_inputs(actionNode, {}) is None
    with pytest.raises(WorkflowError):
        resolve_inputs(actionNode, {})


def test_validate_result_malformed_boundaries() -> None:
    actionNode = build("action", {"actionType": "t"})
    missing = validate_result(actionNode, None)
    assert missing is not None and (missing.phase, missing.field) == (WorkflowErrorPhase.RESULT_VALIDATION, "result")
    noStatus = validate_result(actionNode, NodeResult(None, {}))
    assert noStatus is not None and noStatus.field == "status"
    badStatus = validate_result(actionNode, NodeResult("COMPLETED", {}))  # type: ignore[arg-type]
    assert badStatus is not None and badStatus.field == "status"
    badKeys = validate_result(actionNode, NodeResult(NodeResultStatus.COMPLETED, {1: "x"}))  # type: ignore[dict-item]
    assert badKeys is not None and (badKeys.field, badKeys.message) == (
        "output",
        "Node result output keys must be non-null strings",
    )
    assert validate_result(actionNode, NodeResult(NodeResultStatus.COMPLETED, None)) is None
    assert validate_result(actionNode, NodeResult(NodeResultStatus.PENDING, {})) is None


def test_failed_result_is_execution_error() -> None:
    actionNode = build("action", {"actionType": "t"})
    failed = validate_result(actionNode, NodeResult(NodeResultStatus.FAILED, None))
    assert failed is not None and (failed.phase, failed.message) == (
        WorkflowErrorPhase.EXECUTION,
        "Node returned FAILED",
    )
    detailed = validate_result(actionNode, NodeResult(NodeResultStatus.FAILED, {"why": "x"}))
    assert detailed is not None and detailed.message.startswith("Node returned FAILED: ")


def test_validate_outputs_checks_original_names() -> None:
    actionNode = build(
        "action",
        {"actionType": "t", "outputs": [{"name": "r", "required": True, "contextKey": "renamed"}, {"name": "o"}]},
    )
    assert validate_outputs(actionNode, {"r": 1}) is None
    for output in (None, {}, {"r": None}, {"renamed": 1}):
        error = validate_outputs(actionNode, output)
        assert error is not None
        assert (error.phase, error.field, error.message) == (
            WorkflowErrorPhase.OUTPUT_VALIDATION,
            "r",
            "Missing required output: r",
        )
    humanNode = build("human-task", {"outputs": [{"name": "h", "required": True}]})
    assert validate_outputs(humanNode, {}) is not None
    assert validate_outputs(build("wait", {}), None) is None


def test_context_keys_rename_preserving_undeclared_and_null() -> None:
    actionNode = build(
        "action", {"actionType": "t", "outputs": [{"name": "a", "contextKey": "b"}, {"name": "c", "contextKey": " "}]}
    )
    assert merge_output(instance({}), actionNode, {"a": None, "c": 1, "extra": 2}) == {"b": None, "c": 1, "extra": 2}
    assert merge_output(instance({}), actionNode, None) is None
    assert merge_output(instance({}), actionNode, {}) == {}


def test_context_key_collision_characterization() -> None:
    # Python: later output keys win. Java uses HashMap iteration, so no cross-language order is guaranteed.
    actionNode = build("action", {"actionType": "t", "outputs": [{"name": "a", "contextKey": "b"}]})
    assert context_keys(actionNode, {"a": 1, "b": 2}) == {"b": 2}
    assert context_keys(actionNode, {"b": 2, "a": 1}) == {"b": 1}


def test_event_mappings_read_original_context() -> None:
    eventNode = build(
        "receive-event",
        {
            "eventType": "e",
            "outputs": [
                {"contextKey": "x", "expression": "event.v"},
                {"contextKey": "y", "expression": "context.x"},
                {"contextKey": " ", "expression": "event.v"},
                {"contextKey": "z", "expression": ""},
            ],
        },
    )
    assert merge_output(instance({"x": "old"}), eventNode, {"v": "new"}) == {"x": "new", "y": "old"}


def test_event_without_mappings_yields_empty_result() -> None:
    eventNode = build("receive-event", {"eventType": "e"})
    assert merge_output(instance(None), eventNode, {"v": 1}) == {}
    assert merge_output(instance(None), eventNode, None) == {}


def test_event_mapping_failure_is_structured_and_atomic() -> None:
    eventNode = build(
        "receive-event",
        {
            "eventType": "e",
            "outputs": [{"contextKey": "a", "expression": "event.v"}, {"contextKey": "b", "expression": "("}],
        },
    )
    with pytest.raises(WorkflowError) as caught:
        merge_output(instance({}), eventNode, {"v": 1})
    assert (caught.value.phase, caught.value.field, caught.value.expression) == (
        WorkflowErrorPhase.OUTPUT_MAPPING,
        "b",
        "(",
    )
