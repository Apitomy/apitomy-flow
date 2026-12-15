"""Linear workflow lifecycle: start, pending actions, parking, completion, cancellation, history, budgets."""

from collections.abc import Callable, Mapping
from typing import Any

import pytest
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    ExecutorProvider,
    InstanceStatus,
    Instant,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    WorkflowStateError,
    WorkflowValidationError,
)
from apitomy_flow.temporal import system_instant


class Scripted(NodeExecutor):
    """Executor returning scripted results and recording delivered inputs."""

    def __init__(self, actionType: str, results: list[NodeResult], repeatLast: bool = False) -> None:
        self.actionTypeName = actionType
        self.results = list(results)
        self.repeatLast = repeatLast
        self.calls: list[dict[str, Any]] = []

    def action_type(self) -> str:
        return self.actionTypeName

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        self.calls.append({"nodeId": context.node.id, "inputs": dict(context.inputs)})
        if len(self.results) == 1 and self.repeatLast:
            return self.results[0]
        return self.results.pop(0)


class Recorder(WorkflowEventListener):
    """Listener recording callback names and node/edge identities."""

    def __init__(self, throwOn: str | None = None) -> None:
        self.events: list[tuple[str, str | None, InstanceStatus | None]] = []
        self.throwOn = throwOn

    def _record(self, name: str, instance: WorkflowInstance, identity: str | None = None) -> None:
        self.events.append((name, identity, instance.status))
        if name == self.throwOn:
            raise RuntimeError("listener failure")

    def on_workflow_started(self, instance: WorkflowInstance) -> None:
        self._record("workflowStarted", instance)

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self._record("nodeEntered", instance, node.id)

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        self._record("nodeCompleted", instance, node.id)

    def on_edge_followed(self, instance: WorkflowInstance, edge: WorkflowEdge) -> None:
        self._record("edgeFollowed", instance, edge.id)

    def on_workflow_completed(self, instance: WorkflowInstance) -> None:
        self._record("workflowCompleted", instance)

    def on_workflow_failed(self, instance: WorkflowInstance, error: Exception | None) -> None:
        self._record("workflowFailed", instance)

    def on_workflow_cancelled(self, instance: WorkflowInstance) -> None:
        self._record("workflowCancelled", instance)


def ticking_clock() -> Callable[[], Instant]:
    """A deterministic clock advancing one second per reading."""
    ticks = [0]

    def clock() -> Instant:
        ticks[0] += 1
        return Instant(1_700_000_000 + ticks[0])

    return clock


def engine(*executors: NodeExecutor, listeners: list[WorkflowEventListener] | None = None) -> WorkflowEngine:
    return WorkflowEngine(ExecutorProvider.from_list(list(executors)), listeners, clock=ticking_clock())


def act(nodeId: str, inputs: Mapping[str, Any] | None = None, outputs: list[Any] | None = None) -> dict[str, Any]:
    return node(nodeId, "action", {"actionType": "svc", "inputs": dict(inputs or {}), "outputs": outputs or []})


def task(nodeId: str) -> dict[str, Any]:
    return node(nodeId, "human-task", {"description": "Review", "outputs": []})


def linear(middle: dict[str, Any] | None) -> Workflow:
    if middle is None:
        return workflow([start(), end()], [edge("e0", "start", "end")])
    return workflow([start(), middle, end()], [edge("e0", "start", middle["id"]), edge("e1", middle["id"], "end")])


def visits(instance: WorkflowInstance) -> list[tuple[str | None, str | None, str | None, bool]]:
    assert instance.history is not None
    return [(h.node_id, h.branch_id, h.edge_id, h.completed_on is not None) for h in instance.history]


def test_system_instant_reads_wall_clock() -> None:
    assert system_instant().epoch_seconds > 1_700_000_000


def test_start_to_end_completes_with_branch_attributed_history() -> None:
    recorder = Recorder()
    result = engine(listeners=[recorder]).start_workflow(linear(None), {"a": 1}, "i-1")
    assert result.id == "i-1" and result.workflow_id == "w"
    assert result.status is InstanceStatus.COMPLETED
    assert result.current_node_id == "end"
    assert result.active_branches == ()
    assert dict(result.context or {}) == {"a": 1}
    assert visits(result) == [("start", "root", None, True), ("end", "root", "e0", True)]
    assert [e[0] for e in recorder.events] == [
        "workflowStarted",
        "nodeEntered",
        "edgeFollowed",
        "nodeEntered",
        "workflowCompleted",
    ]


def test_generated_instance_id_when_none_supplied() -> None:
    first = engine().start_workflow(linear(None))
    second = engine().start_workflow(linear(None))
    assert first.id and second.id and first.id != second.id


def test_synchronous_action_receives_resolved_inputs_and_merges_renamed_output() -> None:
    executor = Scripted("svc", [NodeResult(NodeResultStatus.COMPLETED, {"score": 7, "extra": True})])
    flow = linear(act("a", {"amount": "context.amount * 2", "flag": 3}, [{"name": "score", "contextKey": "s"}]))
    result = engine(executor).start_workflow(flow, {"amount": 5}, "i")
    assert executor.calls == [{"nodeId": "a", "inputs": {"amount": 10, "flag": 3}}]
    assert result.status is InstanceStatus.COMPLETED
    assert dict(result.context or {}) == {"amount": 5, "s": 7, "extra": True}
    assert result.history is not None
    actionVisit = result.history[1]
    assert actionVisit.input == {"amount": 10, "flag": 3}
    assert actionVisit.output == {"s": 7, "extra": True}
    assert actionVisit.entered_on is not None and actionVisit.completed_on is not None
    assert actionVisit.entered_on.epoch_nanos() < actionVisit.completed_on.epoch_nanos()


def test_pending_action_parks_with_partial_output_then_completes() -> None:
    executor = Scripted("svc", [NodeResult(NodeResultStatus.PENDING, {"progress": 1})])
    flow = linear(act("a", outputs=[{"name": "score", "required": True}]))
    eng = engine(executor)
    parked = eng.start_workflow(flow, {}, "i")
    assert parked.status is InstanceStatus.WAITING
    assert parked.current_node_id == "a"
    assert dict(parked.context or {}) == {"progress": 1}
    assert visits(parked)[-1] == ("a", "root", "e0", False)

    finished = eng.complete_node(flow, parked, "a", NodeResult(NodeResultStatus.COMPLETED, {"score": 9}))
    assert finished.status is InstanceStatus.COMPLETED
    assert dict(finished.context or {}) == {"progress": 1, "score": 9}
    assert visits(finished) == [("start", "root", None, True), ("a", "root", "e0", True), ("end", "root", "e1", True)]
    assert len(executor.calls) == 1
    # The original snapshot is unchanged.
    assert parked.status is InstanceStatus.WAITING and visits(parked)[-1][3] is False


def test_pending_completion_reparks_and_merges_partial_output() -> None:
    flow = linear(task("t"))
    eng = engine()
    parked = eng.start_workflow(flow, {}, "i")
    again = eng.complete_node(flow, parked, "t", NodeResult(NodeResultStatus.PENDING, {"half": True}))
    assert again.status is InstanceStatus.WAITING
    assert dict(again.context or {}) == {"half": True}
    assert visits(again) == visits(parked)


def test_human_task_parks_and_complete_current_node_finishes() -> None:
    flow = linear(task("t"))
    recorder = Recorder()
    eng = engine(listeners=[recorder])
    parked = eng.start_workflow(flow, None, "i")
    assert parked.status is InstanceStatus.WAITING
    assert [(b.branch_id, b.node_id) for b in parked.active_branches] == [("root", "t")]
    recorder.events.clear()
    done = eng.complete_current_node(flow, parked, NodeResult(NodeResultStatus.COMPLETED, {"ok": True}))
    assert done.status is InstanceStatus.COMPLETED
    assert done.history is not None and done.history[1].output == {"ok": True}
    assert [e[0] for e in recorder.events] == [
        "nodeCompleted",
        "edgeFollowed",
        "nodeEntered",
        "workflowCompleted",
    ]


def test_wait_node_parks() -> None:
    flow = linear(node("w1", "wait", {"duration": "PT5M"}))
    parked = engine().start_workflow(flow, {}, "i")
    assert parked.status is InstanceStatus.WAITING
    assert parked.current_node_id == "w1"


def test_missing_and_null_required_start_inputs_are_rejected_before_execution() -> None:
    executor = Scripted("svc", [])
    flow = workflow(
        [start(inputs=[{"name": "amount", "required": True, "defaultValue": 1}]), act("a"), end()],
        [edge("e0", "start", "a"), edge("e1", "a", "end")],
    )
    eng = engine(executor)
    with pytest.raises(ValueError, match="Missing required input: amount"):
        eng.start_workflow(flow, {}, "i")
    with pytest.raises(ValueError, match="Required input is null: amount"):
        eng.start_workflow(flow, {"amount": None}, "i")
    assert executor.calls == []


def test_start_records_declared_inputs_without_applying_defaults() -> None:
    flow = workflow(
        [start(inputs=[{"name": "a", "required": True}, {"name": "b", "defaultValue": 2}]), end()],
        [edge("e0", "start", "end")],
    )
    result = engine().start_workflow(flow, {"a": 1, "z": 0}, "i")
    assert result.history is not None and result.history[0].input == {"a": 1}
    assert dict(result.context or {}) == {"a": 1, "z": 0}


def test_invalid_definition_raises_validation_error_without_executor_calls() -> None:
    executor = Scripted("svc", [])
    flow = workflow([start(), act("a")], [edge("e0", "start", "a")])
    with pytest.raises(WorkflowValidationError) as caught:
        engine(executor).start_workflow(flow, {}, "i")
    assert any(p.severity.value == "error" for p in caught.value.problems)
    assert executor.calls == []


def test_topology_error_rejected_at_start_without_executor_calls() -> None:
    executor = Scripted("svc", [])
    flow = workflow(
        [start(), act("a"), act("b"), end("e1"), end("e2")],
        [edge("x0", "start", "a"), edge("x1", "start", "b"), edge("x2", "a", "e1"), edge("x3", "b", "e2")],
    )
    with pytest.raises(WorkflowValidationError):
        engine(executor).start_workflow(flow, {}, "i")
    assert executor.calls == []


def test_cancel_waiting_instance_and_terminal_no_op() -> None:
    flow = linear(task("t"))
    recorder = Recorder()
    eng = engine(listeners=[recorder])
    parked = eng.start_workflow(flow, {}, "i")
    recorder.events.clear()
    cancelled = eng.cancel_workflow(flow, parked)
    assert cancelled.status is InstanceStatus.CANCELLED
    assert cancelled.active_branches == parked.active_branches
    assert cancelled.history == parked.history
    assert recorder.events == [("workflowCancelled", None, InstanceStatus.CANCELLED)]
    assert eng.cancel_workflow(flow, cancelled) is cancelled
    assert len(recorder.events) == 1


def test_completion_rejects_terminal_and_unparked_nodes() -> None:
    flow = linear(task("t"))
    eng = engine()
    parked = eng.start_workflow(flow, {}, "i")
    result = NodeResult(NodeResultStatus.COMPLETED, {})
    with pytest.raises(WorkflowStateError, match="No parked branch at node: end"):
        eng.complete_node(flow, parked, "end", result)
    done = eng.complete_node(flow, parked, "t", result)
    with pytest.raises(WorkflowStateError, match="not in WAITING status"):
        eng.complete_node(flow, done, "t", result)
    with pytest.raises(WorkflowStateError, match="not in WAITING status"):
        eng.complete_current_node(flow, done, result)


def test_loop_completes_the_open_visit_not_the_first() -> None:
    flow = workflow(
        [start(), task("t"), end()],
        [
            edge("e0", "start", "t"),
            edge("again", "t", "t", "context.again", priority=0),
            edge("out", "t", "end", isDefault=True, priority=1),
        ],
    )
    eng = engine()
    first = eng.start_workflow(flow, {}, "i")
    second = eng.complete_node(flow, first, "t", NodeResult(NodeResultStatus.COMPLETED, {"again": True, "n": 1}))
    assert visits(second) == [("start", "root", None, True), ("t", "root", "e0", True), ("t", "root", "again", False)]
    third = eng.complete_node(flow, second, "t", NodeResult(NodeResultStatus.COMPLETED, {"again": False, "n": 2}))
    assert third.status is InstanceStatus.COMPLETED
    assert third.history is not None
    assert third.history[1].output == {"again": True, "n": 1}
    assert third.history[2].output == {"again": False, "n": 2}


def test_failed_action_uses_default_fail_policy() -> None:
    executor = Scripted("svc", [NodeResult(NodeResultStatus.FAILED, {"why": "x"})])
    recorder = Recorder()
    result = engine(executor, listeners=[recorder]).start_workflow(linear(act("a")), {}, "i")
    assert result.status is InstanceStatus.FAILED
    assert result.failure_reason is not None and "EXECUTION node=a" in result.failure_reason
    assert visits(result)[-1] == ("a", "root", "e0", False)
    assert recorder.events[-1] == ("workflowFailed", None, InstanceStatus.FAILED)


def test_missing_required_output_fails_completed_action() -> None:
    executor = Scripted("svc", [NodeResult(NodeResultStatus.COMPLETED, {})])
    flow = linear(act("a", outputs=[{"name": "score", "required": True}]))
    result = engine(executor).start_workflow(flow, {}, "i")
    assert result.status is InstanceStatus.FAILED
    assert result.failure_reason is not None and "OUTPUT_VALIDATION" in result.failure_reason


def test_transition_budget_fails_with_retained_state() -> None:
    executor = Scripted("svc", [NodeResult(NodeResultStatus.COMPLETED, {})], repeatLast=True)
    flow = workflow(
        [start(), act("a"), end()],
        [
            edge("e0", "start", "a"),
            edge("loop", "a", "a", "true"),
            edge("out", "a", "end", priority=1, isDefault=True),
        ],
    )
    result = engine(executor).start_workflow(flow, {}, "i")
    assert result.status is InstanceStatus.FAILED
    assert result.failure_reason is not None and "transition limit (100)" in result.failure_reason
    assert len(executor.calls) == 100
    assert [(b.branch_id, b.node_id) for b in result.active_branches] == [("root", "a")]
    assert result.history is not None and len(result.history) == 101


def test_listener_failures_are_isolated() -> None:
    noisy = Recorder(throwOn="nodeEntered")
    quiet = Recorder()
    result = engine(listeners=[noisy, quiet]).start_workflow(linear(None), {}, "i")
    assert result.status is InstanceStatus.COMPLETED
    assert noisy.events == quiet.events


def test_engine_holds_no_instance_state_and_inputs_stay_unchanged() -> None:
    context: dict[str, Any] = {"nested": {"v": 1}}
    flow = linear(task("t"))
    eng = engine()
    before = dict(vars(eng)) if hasattr(eng, "__dict__") else None
    parked = eng.start_workflow(flow, context, "i")
    context["nested"]["v"] = 2
    assert parked.context == {"nested": {"v": 1}}
    eng.complete_node(flow, parked, "t", NodeResult(NodeResultStatus.COMPLETED, {"x": 1}))
    assert parked.context == {"nested": {"v": 1}}
    assert before is None or dict(vars(eng)) == before
