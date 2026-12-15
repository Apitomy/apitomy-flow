"""Recovery policy validation, contextual wrapping, and external-delivery decisions."""

from typing import Any

import pytest
from workflows import action, edge, end, node, start, workflow

from apitomy_flow import Workflow, WorkflowInstance, WorkflowNode
from apitomy_flow.errors import WorkflowError, WorkflowErrorPhase
from apitomy_flow.recovery import Recovery, RecoveryPolicy, contextual_error
from apitomy_flow.spi import ErrorAction, ErrorResolution, NodeResult, WorkflowErrorHandler

FLOW: Workflow = workflow(
    [start(), action("a"), node("h", "human-task", {}), end()],
    [edge("e1", "start", "a"), edge("e2", "a", "end")],
)
INSTANCE = WorkflowInstance("i", "w", "a", None, {"k": 1}, [], None, None, None, None, None)
ERROR = WorkflowError(WorkflowErrorPhase.EDGE_CONDITION, "a", "e2", "x >", None, "bad condition")


def nodeOf(nodeId: str) -> WorkflowNode:
    return next(n for n in FLOW.nodes if n is not None and n.id == nodeId)


class Scripted(WorkflowErrorHandler):
    """Handler returning (or raising) a scripted value and counting calls."""

    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.calls: list[WorkflowError] = []

    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        self.calls.append(error)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome  # type: ignore[no-any-return]


def resolve(outcome: Any, nodeId: str = "a", error: WorkflowError = ERROR) -> tuple[Recovery, Scripted]:
    handler = Scripted(outcome)
    return RecoveryPolicy(handler).resolve(FLOW, INSTANCE, nodeOf(nodeId), None, error), handler


@pytest.mark.parametrize(
    "resolution",
    [
        ErrorResolution.fail(),
        ErrorResolution.retry(),
        ErrorResolution.transition_to("end"),
        ErrorResolution.transition_to("h"),
    ],
)
def test_valid_resolutions_pass_through(resolution: ErrorResolution) -> None:
    recovery, handler = resolve(resolution)
    assert recovery.resolution is resolution and recovery.error is ERROR
    assert handler.calls == [ERROR]


def test_default_policy_fails() -> None:
    recovery = RecoveryPolicy().resolve(FLOW, INSTANCE, nodeOf("a"), None, ERROR)
    assert recovery.action is ErrorAction.FAIL and recovery.error is ERROR


@pytest.mark.parametrize(
    ("outcome", "fragment"),
    [
        (None, "Error resolution and action must not be null"),
        (ErrorResolution(None), "Error resolution and action must not be null"),
        ("FAIL", "Error resolution and action must not be null"),
        (ErrorResolution(ErrorAction.TRANSITION, None), "TRANSITION target must not be null or blank"),
        (ErrorResolution(ErrorAction.TRANSITION, " "), "TRANSITION target must not be null or blank"),
        (ErrorResolution(ErrorAction.TRANSITION, "nope"), "TRANSITION target not found: nope"),
        (ErrorResolution(ErrorAction.TRANSITION, "start"), "Cannot transition to node type: START"),
        (ErrorResolution(ErrorAction.RETRY, "a"), "Only TRANSITION accepts targetNodeId"),
        (RuntimeError("handler boom"), "RuntimeError: handler boom"),
    ],
)
def test_invalid_handlers_fail_once_with_error_handler_phase(outcome: Any, fragment: str) -> None:
    recovery, handler = resolve(outcome)
    assert len(handler.calls) == 1
    assert recovery.resolution == ErrorResolution.fail()
    failure = recovery.error
    assert (failure.phase, failure.nodeId, failure.edgeId, failure.expression, failure.field) == (
        WorkflowErrorPhase.ERROR_HANDLER,
        "a",
        "e2",
        "x >",
        None,
    )
    assert failure.message.startswith("Error handler threw or returned an invalid resolution: ")
    assert fragment in failure.message
    assert failure.message.endswith("; original: " + ERROR.diagnostic())
    assert failure.original is ERROR
    assert isinstance(failure.__cause__, Exception)


def test_policy_does_not_mutate_instance() -> None:
    before = (INSTANCE.context, INSTANCE.status, INSTANCE.current_node_id)
    resolve(ErrorResolution.retry())
    assert (INSTANCE.context, INSTANCE.status, INSTANCE.current_node_id) == before


def test_awaits_external_delivery() -> None:
    execution = WorkflowError(WorkflowErrorPhase.EXECUTION, "a", None, None, None, "x")
    mapping = WorkflowError(WorkflowErrorPhase.OUTPUT_MAPPING, "a", None, None, None, "x")
    retry = ErrorResolution.retry()
    assert not Recovery(retry, execution).awaits_external_delivery(nodeOf("a"))
    assert Recovery(retry, mapping).awaits_external_delivery(nodeOf("a"))
    assert Recovery(retry, execution).awaits_external_delivery(nodeOf("h"))
    assert not Recovery(ErrorResolution.fail(), execution).awaits_external_delivery(nodeOf("h"))


def test_contextual_error_wrapping() -> None:
    target = nodeOf("a")
    structured = WorkflowError(WorkflowErrorPhase.INPUT_RESOLUTION, "a", None, "x", "f", "m")
    assert contextual_error(WorkflowErrorPhase.INPUT_RESOLUTION, target, structured) is structured
    wrapped = contextual_error(WorkflowErrorPhase.EXECUTION, target, structured)
    assert (
        wrapped is not structured and wrapped.phase is WorkflowErrorPhase.EXECUTION and wrapped.__cause__ is structured
    )
    lookup = contextual_error(WorkflowErrorPhase.EXECUTOR_LOOKUP, target, KeyError())
    assert (lookup.phase, lookup.nodeId, lookup.message) == (WorkflowErrorPhase.EXECUTOR_LOOKUP, "a", "KeyError")
    plain = contextual_error(WorkflowErrorPhase.EDGE_CONDITION, target, ValueError("v"))
    assert plain.message == "v" and plain.__cause__ is not None


def test_recovery_action_raises_for_unvalidated_resolution() -> None:
    """An action-less resolution raises a real error (not an ``assert``) so it survives ``python -O``."""
    from apitomy_flow.errors import WorkflowError, WorkflowErrorPhase
    from apitomy_flow.recovery import Recovery
    from apitomy_flow.spi import ErrorResolution

    error = WorkflowError(WorkflowErrorPhase.EXECUTION, "n", None, None, None, "boom", None)
    with pytest.raises(ValueError, match="no action"):
        _ = Recovery(ErrorResolution(None), error).action
