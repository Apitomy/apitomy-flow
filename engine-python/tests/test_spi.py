"""Executor registration, result/resolution construction, and default handler contracts."""

import pytest
from workflows import action, end, start

from apitomy_flow import WorkflowInstance, workflow_from_dict
from apitomy_flow.errors import WorkflowError, WorkflowErrorPhase
from apitomy_flow.snapshots import OwnedMap
from apitomy_flow.spi import (
    DefaultErrorHandler,
    ErrorAction,
    ErrorResolution,
    ExecutorProvider,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowErrorHandler,
)


class Fixed(NodeExecutor):
    """Executor with a fixed (possibly malformed) action type."""

    def __init__(self, actionType: object) -> None:
        self.actionType = actionType

    def action_type(self) -> str:
        if isinstance(self.actionType, Exception):
            raise self.actionType
        return self.actionType  # type: ignore[return-value]

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        return NodeResult(NodeResultStatus.COMPLETED, {})


def test_empty_provider_finds_nothing() -> None:
    assert ExecutorProvider.from_list([]).get_executor("x") is None


def test_provider_snapshots_registrations() -> None:
    first = Fixed("a")
    executors: list[NodeExecutor] = [first]
    provider = ExecutorProvider.from_list(executors)
    executors.append(Fixed("b"))
    assert provider.get_executor("a") is first
    assert provider.get_executor("b") is None


def test_provider_rejects_none_list_and_executor() -> None:
    with pytest.raises(TypeError):
        ExecutorProvider.from_list(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="executor must not be None"):
        ExecutorProvider.from_list([None])  # type: ignore[list-item]


@pytest.mark.parametrize("actionType", [None, "", "  "])
def test_provider_rejects_blank_types(actionType: object) -> None:
    with pytest.raises(ValueError, match="must not be null or blank"):
        ExecutorProvider.from_list([Fixed(actionType)])


def test_provider_rejects_duplicates() -> None:
    with pytest.raises(ValueError, match="Duplicate executor actionType: a"):
        ExecutorProvider.from_list([Fixed("a"), Fixed("a")])


def test_action_type_exception_propagates() -> None:
    boom = RuntimeError("boom")
    with pytest.raises(RuntimeError) as caught:
        ExecutorProvider.from_list([Fixed(boom)])
    assert caught.value is boom


def test_result_is_permissive_and_snapshots_output() -> None:
    source: dict[str, object] = {"a": [1]}
    result = NodeResult(NodeResultStatus.COMPLETED, source)
    source["b"] = 2
    assert isinstance(result.output, OwnedMap)
    assert dict(result.output) == {"a": [1]}
    assert NodeResult(None, None).status is None
    assert NodeResult(None, {1: "x"}).output == {1: "x"}  # type: ignore[dict-item]


def test_resolution_factories_and_permissive_construction() -> None:
    assert ErrorResolution.fail() == ErrorResolution(ErrorAction.FAIL, None)
    assert ErrorResolution.retry().action is ErrorAction.RETRY
    assert ErrorResolution.transition_to("n") == ErrorResolution(ErrorAction.TRANSITION, "n")
    assert ErrorResolution(None).action is None
    with pytest.raises(TypeError):
        ErrorResolution.transition_to(None)  # type: ignore[arg-type]


def test_execution_context_owns_inputs() -> None:
    workflow = workflow_from_dict({"id": "w", "nodes": [start(), action("a"), end()], "edges": []})
    node = workflow.nodes[1]
    assert node is not None
    instance = WorkflowInstance("i", "w", "a", None, {}, [], None, None, None, None, None)
    inputs: dict[str, object] = {"x": {"y": 1}}
    context = NodeExecutionContext(workflow, instance, node, inputs)
    inputs["x"] = 2
    assert context.inputs == {"x": {"y": 1}}
    assert context.node_config is node.config
    assert NodeExecutionContext(workflow, instance, node, None).inputs == {}


def test_default_handler_fails() -> None:
    error = WorkflowError(WorkflowErrorPhase.EXECUTION, "n", None, None, None, "x")
    for handler in (WorkflowErrorHandler(), DefaultErrorHandler()):
        assert handler.handle_error(None, None, None, error) == ErrorResolution.fail()  # type: ignore[arg-type]


def test_phase_observation_names() -> None:
    assert [p.observation_name for p in WorkflowErrorPhase] == [
        "input-resolution",
        "executor-lookup",
        "execution",
        "result-validation",
        "output-validation",
        "output-mapping",
        "edge-condition",
        "edge-selection",
        "error-handler",
    ]
    assert WorkflowError.Phase is WorkflowErrorPhase


def test_workflow_error_diagnostic_walks_causes() -> None:
    root = ValueError("root")
    middle = RuntimeError("middle")
    middle.__cause__ = root
    error = WorkflowError(WorkflowErrorPhase.INPUT_RESOLUTION, "n", "e", "a +", "f", "bad", middle)
    assert error.__cause__ is middle
    assert error.diagnostic() == (
        "INPUT_RESOLUTION node=n edge=e field=f expression=a +: bad"
        "; cause: RuntimeError: middle; cause: ValueError: root"
    )
    with pytest.raises(TypeError):
        WorkflowError("execution", None, None, None, None, "x")  # type: ignore[arg-type]
