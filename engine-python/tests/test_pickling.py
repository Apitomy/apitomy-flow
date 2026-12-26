"""Pickle and ``copy`` support of the public immutable values."""

import copy
import dataclasses
import math
import pickle
from collections.abc import Callable
from typing import Any

import pytest
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    ActiveBranch,
    Duration,
    ErrorResolution,
    EventLookback,
    ExecutorProvider,
    ExpressionError,
    HistoryEntry,
    InstanceStatus,
    Instant,
    LookbackMode,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    NodeType,
    Position,
    WorkflowEngine,
    WorkflowError,
    WorkflowErrorPhase,
    WorkflowInstance,
    WorkflowStateError,
    WorkflowValidationError,
    dump_instance,
    resolve_expression,
    thaw,
    validate_expression,
)
from apitomy_flow.document_tools import content_revision
from apitomy_flow.snapshots import OwnedList, OwnedMap, freeze, require_finite
from apitomy_flow.validation import validate_workflow

type Duplicate = Callable[[Any], Any]

DUPLICATES = [
    *(
        pytest.param(lambda value, p=protocol: pickle.loads(pickle.dumps(value, p)), id=f"pickle-{protocol}")
        for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1)
    ),
    pytest.param(copy.copy, id="copy"),
    pytest.param(copy.deepcopy, id="deepcopy"),
]
duplicates = pytest.mark.parametrize("duplicate", DUPLICATES)

DATA: dict[str, Any] = {"z": 1, "a": 1.5, "rows": [1, {"id": 2**60, "none": None}, []], "empty": {}, "t": True}


class Token:
    """A mutable host object, opaque to the engine."""

    def __init__(self, name: str) -> None:
        self.name = name


class Parking(NodeExecutor):
    def action_type(self) -> str:
        return "svc"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        return NodeResult(NodeResultStatus.PENDING, {"seen": {"ids": [1, 2]}})


FLOW = workflow(
    [start(), node("act", NodeType.ACTION, {"actionType": "svc", "inputs": {"data": "context.data"}}), end()],
    [edge("e1", "start", "act"), edge("e2", "act", "end")],
)


def waiting_instance() -> WorkflowInstance:
    return WorkflowEngine(ExecutorProvider.from_list([Parking()])).start_workflow(FLOW, {"data": DATA}, "i-1")


@duplicates
def test_containers_stay_equal_and_immutable(duplicate: Duplicate) -> None:
    source = freeze(DATA)
    result = duplicate(source)
    assert result == source == DATA
    assert list(result) == list(DATA)
    assert thaw(result) == DATA
    assert type(result) is OwnedMap
    assert type(result["rows"]) is OwnedList
    assert type(result["rows"][1]) is OwnedMap
    with pytest.raises(AttributeError):
        result._values = {}
    with pytest.raises(TypeError):
        result["z"] = 2
    with pytest.raises(TypeError):
        result["rows"][0] = 2
    rows = duplicate(freeze([1, [2]]))
    assert type(rows) is OwnedList
    assert rows == [1, [2]]
    assert type(rows[1]) is OwnedList


@duplicates
def test_instances_workflows_and_contexts_round_trip(duplicate: Duplicate) -> None:
    instance = waiting_instance()
    result = duplicate(instance)
    assert result == instance
    assert dump_instance(result) == dump_instance(instance)
    assert duplicate(FLOW) == FLOW
    assert duplicate(instance.context) == instance.context
    context = NodeExecutionContext(FLOW, instance, FLOW.nodes[1], {"data": DATA})  # type: ignore[arg-type]
    assert duplicate(context) == context
    # The copy is a working instance
    completed = WorkflowEngine().complete_node(FLOW, result, "act", NodeResult(NodeResultStatus.COMPLETED))
    assert completed.status is InstanceStatus.COMPLETED


@duplicates
def test_other_public_values_round_trip(duplicate: Duplicate) -> None:
    instant = Instant(5, 123_456_789)
    values: list[Any] = [
        instant,
        Duration.parse("PT1M0.5S"),
        EventLookback(LookbackMode.DURATION, Duration.parse("PT1M")),
        Position(1.0, 2.0),
        ActiveBranch("b", "n"),
        HistoryEntry("n", "N", None, None, instant, None, {"a": [1]}, assignees=["x"]),
        NodeResult(NodeResultStatus.COMPLETED, {"a": [1]}),
        ErrorResolution.transition_to("n"),
        FLOW.nodes[1].typed_config(),  # type: ignore[union-attr]
        WorkflowEngine().get_action_info(FLOW, waiting_instance()),
        validate_expression("1 +"),
        *validate_workflow(workflow([], [])),
        *WorkflowErrorPhase,
    ]
    for value in values:
        assert duplicate(value) == value


def test_dataclass_helpers_accept_snapshots() -> None:
    instance = waiting_instance()
    assert dataclasses.replace(instance) == instance
    assert dataclasses.replace(FLOW.nodes[1], name="Other").config == FLOW.nodes[1].config  # type: ignore
    fields = dataclasses.asdict(instance)
    assert fields["context"] == instance.context
    assert fields["history"][1]["node_id"] == "act"
    assert dataclasses.asdict(FLOW)["nodes"][1]["config"] == FLOW.nodes[1].config  # type: ignore[union-attr]


def test_deepcopy_copies_opaque_host_objects_once() -> None:
    token = Token("t")
    source = freeze({"a": token, "rows": [token]})
    assert isinstance(source, OwnedMap)
    shallow = copy.copy(source)
    assert shallow["a"] is token
    deep = copy.deepcopy({"first": source, "second": source, "token": token})
    assert deep["first"] is deep["second"]
    assert deep["token"] is not token
    assert deep["token"].name == "t"
    assert deep["first"]["a"] is deep["token"]
    assert deep["first"]["rows"][0] is deep["token"]
    assert source["a"] is token


@duplicates
def test_host_object_that_refers_back_to_its_container(duplicate: Duplicate) -> None:
    token = Token("t")
    source = freeze({"a": token, "rows": [token], "z": 1})
    token.name = source  # type: ignore[assignment]
    result = duplicate(source)
    assert list(result) == ["a", "rows", "z"]
    back = result["a"].name
    assert list(back) == ["a", "rows", "z"]
    assert back["a"] is back["rows"][0] is result["rows"][0] is result["a"]


def test_content_revision_ignores_the_layout_of_snapshots() -> None:
    node = {"id": "n", "type": "wait", "config": {"list": [1, {"a": 2}]}, "position": {"x": 1, "y": 2}}
    document: dict[str, Any] = {"id": "w", "nodes": [node], "edges": []}
    expected = content_revision(document)
    assert content_revision({**document, "nodes": [freeze(node)]}) == expected
    assert content_revision(freeze(document)) == expected  # type: ignore[arg-type]
    assert node["position"] == {"x": 1, "y": 2}


def test_unpickled_values_are_checked_for_finite_numbers_again() -> None:
    source = freeze({"rows": [1.5]})
    assert isinstance(source, OwnedMap)
    require_finite(source, "context")
    data = pickle.dumps(source, 2)
    tampered = data.replace(b"G?\xf8\x00\x00\x00\x00\x00\x00", b"G\x7f\xf0\x00\x00\x00\x00\x00\x00")
    assert tampered != data
    result = pickle.loads(tampered)
    assert result["rows"][0] == math.inf
    with pytest.raises(ValueError, match="rows"):
        require_finite(result, "context")


def test_executor_can_deepcopy_its_inputs() -> None:
    class Copying(NodeExecutor):
        def action_type(self) -> str:
            return "svc"

        def execute(self, context: NodeExecutionContext) -> NodeResult:
            return NodeResult(NodeResultStatus.COMPLETED, {"copied": copy.deepcopy(context.inputs["data"])})

    engine = WorkflowEngine(ExecutorProvider.from_list([Copying()]))
    instance = engine.start_workflow(FLOW, {"data": DATA})
    assert instance.status is InstanceStatus.COMPLETED
    assert instance.context is not None
    assert instance.context["copied"] == DATA


@duplicates
def test_errors_keep_their_fields(duplicate: Duplicate) -> None:
    with pytest.raises(ExpressionError) as caught:
        resolve_expression("1 +")
    result = duplicate(caught.value)
    assert type(result) is ExpressionError
    assert (str(result), result.expression, result.category, result.detail) == (
        str(caught.value),
        "1 +",
        "syntax",
        caught.value.detail,
    )

    invalid = WorkflowValidationError(validate_workflow(workflow([], [])))
    result = duplicate(invalid)
    assert type(result) is WorkflowValidationError
    assert (str(result), result.problems) == (str(invalid), invalid.problems)

    original = WorkflowError(WorkflowErrorPhase.EXECUTION, "n", None, None, None, "first")
    error = WorkflowError(WorkflowErrorPhase.ERROR_HANDLER, "n", "e", "x", "f", "second", ValueError("bad"), original)
    error.add_note("host note")
    result = duplicate(error)
    assert type(result) is WorkflowError
    assert result.phase is WorkflowErrorPhase.ERROR_HANDLER
    assert (result.nodeId, result.edgeId, result.expression, result.field) == ("n", "e", "x", "f")
    assert str(result) == "second"
    assert result.diagnostic() == error.diagnostic()
    assert result.__cause__ is result.cause
    assert result.__context__ is result.original
    assert result.original.diagnostic() == original.diagnostic()
    assert result.__notes__ == error.__notes__

    assert str(duplicate(WorkflowStateError("state"))) == "state"
