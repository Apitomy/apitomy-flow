"""Phase-specific recovery, retry limits, shared budgets, and listener callback guarantees.

Mirrors ``WorkflowEngineErrorTest``, ``WorkflowEngineStructuredErrorTest`` and ``AsyncActionNodeTest``
mechanics natively. JSON-observable expectations are owned by ``recovery.json``/``actions.json`` and run
through ``test_engine_tck.py``; this file adds Python-specific checks (exception chaining, identity,
``BaseException`` propagation, registration snapshots, retained snapshots).
"""

from collections.abc import Callable
from typing import Any

import pytest
from workflows import action, edge, end, node, start, workflow

from apitomy_flow import (
    ErrorAction,
    ErrorResolution,
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowError,
    WorkflowErrorHandler,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
)
from apitomy_flow.errors import WorkflowErrorPhase


class Host(NodeExecutor, ExecutorProvider):
    """Single executor for every action type, answering from a per-node outcome script."""

    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = script
        self.calls: list[str | None] = []

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        return self

    def action_type(self) -> str:
        return "any"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        nodeId = context.node.id
        self.calls.append(nodeId)
        outcomes = self.script[str(nodeId)]
        outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        assert isinstance(outcome, NodeResult)
        return outcome


class Handler(WorkflowErrorHandler):
    """Handler answering from a decision script (the last decision repeats) and recording every error."""

    def __init__(self, *decisions: ErrorResolution | BaseException | None) -> None:
        self.decisions = list(decisions)
        self.errors: list[WorkflowError] = []

    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        self.errors.append(error)
        decision = self.decisions.pop(0) if len(self.decisions) > 1 else self.decisions[0]
        if isinstance(decision, BaseException):
            raise decision
        return decision  # type: ignore[return-value]


class Recorder(WorkflowEventListener):
    """Listener recording ``(callback, identity, snapshot)`` tuples; optionally raising on one callback."""

    def __init__(self, log: list[tuple[str, str, Any, WorkflowInstance]], name: str = "l") -> None:
        self.log = log
        self.name = name
        self.raiseOn: tuple[str, BaseException] | None = None

    def _record(self, callback: str, instance: WorkflowInstance, identity: Any = None) -> None:
        self.log.append((self.name, callback, identity, instance))
        if self.raiseOn is not None and self.raiseOn[0] == callback:
            raise self.raiseOn[1]

    def on_workflow_started(self, instance: WorkflowInstance) -> None:
        self._record("started", instance)

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self._record("entered", instance, node.id)

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        self._record("completed", instance, node.id)

    def on_edge_followed(self, instance: WorkflowInstance, edge: WorkflowEdge) -> None:
        self._record("edge", instance, edge.id)

    def on_workflow_completed(self, instance: WorkflowInstance) -> None:
        self._record("workflowCompleted", instance)

    def on_workflow_failed(self, instance: WorkflowInstance, error: Exception | None) -> None:
        self._record("workflowFailed", instance, error)

    def on_workflow_cancelled(self, instance: WorkflowInstance) -> None:
        self._record("workflowCancelled", instance)


def done(**output: Any) -> NodeResult:
    """A COMPLETED result."""
    return NodeResult(NodeResultStatus.COMPLETED, output)


FAILED = NodeResult(NodeResultStatus.FAILED, {})
PENDING = NodeResult(NodeResultStatus.PENDING, {})
RETRY = ErrorResolution(ErrorAction.RETRY)
FAIL = ErrorResolution(ErrorAction.FAIL)


def to(target: str) -> ErrorResolution:
    """A TRANSITION decision."""
    return ErrorResolution(ErrorAction.TRANSITION, target)


def human(nodeId: str, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    """A human task, optionally with input expressions."""
    return node(nodeId, "human-task", {} if inputs is None else {"inputs": inputs})


LINEAR = workflow([start(), action("a"), end()], [edge("e1", "start", "a"), edge("e2", "a", "end")])


def engine(host: Host, handler: Handler | None = None, *listeners: WorkflowEventListener) -> WorkflowEngine:
    """Build an engine around the test doubles."""
    return WorkflowEngine(host, list(listeners), handler)


# ---------------------------------------------------------------- retries


def test_local_action_retry_permits_eleven_total_attempts_then_fails_with_last_diagnostic() -> None:
    host = Host({"a": [RuntimeError("boom")]})
    handler = Handler(RETRY)

    result = engine(host, handler).start_workflow(LINEAR, {}, "i")

    assert host.calls == ["a"] * 11
    assert len(handler.errors) == 11
    assert result.status is InstanceStatus.FAILED
    assert result.failure_reason == "Exceeded retry limit (10): EXECUTION node=a: boom; cause: RuntimeError: boom"


def test_tenth_retry_may_still_succeed() -> None:
    host = Host({"a": [FAILED] * 10 + [done()]})

    result = engine(host, Handler(RETRY)).start_workflow(LINEAR, {}, "i")

    assert host.calls == ["a"] * 11
    assert result.status is InstanceStatus.COMPLETED


def test_external_action_retry_reexecutes_the_action() -> None:
    host = Host({"a": [PENDING, done(ok=True)]})
    eng = engine(host, Handler(RETRY))
    parked = eng.start_workflow(LINEAR, {}, "i")

    result = eng.complete_node(LINEAR, parked, "a", FAILED)

    assert host.calls == ["a", "a"]
    assert result.status is InstanceStatus.COMPLETED
    assert dict(result.context or {}) == {"ok": True}


def test_external_non_action_retry_remains_parked_without_executing() -> None:
    flow = workflow([start(), human("h"), end()], [edge("e1", "start", "h"), edge("e2", "h", "end")])
    host = Host({})
    eng = engine(host, Handler(RETRY))
    parked = eng.start_workflow(flow, {}, "i")

    result = eng.complete_node(flow, parked, "h", FAILED)

    assert result is parked
    assert host.calls == []


def test_edge_condition_retry_repeats_routing_only_and_consumes_the_shared_budget() -> None:
    flow = workflow([start(), action("a"), end()], [edge("e1", "start", "a"), edge("bad", "a", "end", "1 +")])
    host = Host({"a": [done()]})
    handler = Handler(RETRY)

    result = engine(host, handler).start_workflow(flow, {}, "i")

    assert host.calls == ["a"]
    assert result.status is InstanceStatus.FAILED
    assert len(handler.errors) == 99
    assert {e.phase for e in handler.errors} == {WorkflowErrorPhase.EDGE_CONDITION}
    assert (result.failure_reason or "").startswith("Exceeded transition limit (100)")
    assert "last error: EDGE_CONDITION node=a edge=bad" in (result.failure_reason or "")


def test_human_input_retry_on_entry_consumes_the_shared_budget() -> None:
    flow = workflow([start(), human("h", {"amount": "1 +"}), end()], [edge("e1", "start", "h"), edge("e2", "h", "end")])
    handler = Handler(RETRY)

    result = engine(Host({}), handler).start_workflow(flow, {}, "i")

    assert result.status is InstanceStatus.FAILED
    assert len(handler.errors) == 100
    assert handler.errors[-1].phase is WorkflowErrorPhase.INPUT_RESOLUTION
    assert handler.errors[-1].field == "amount"
    assert "last error: INPUT_RESOLUTION node=h field=amount" in (result.failure_reason or "")


def test_recovery_transition_cycle_is_bounded_without_recursion() -> None:
    host = Host({"a": [FAILED]})

    result = engine(host, Handler(to("a"))).start_workflow(LINEAR, {}, "i")

    assert result.status is InstanceStatus.FAILED
    assert len(host.calls) == 100
    assert "last error: EXECUTION node=a" in (result.failure_reason or "")


# ---------------------------------------------------------------- handler failures


@pytest.mark.parametrize(
    "decision",
    [None, ErrorResolution(None), ErrorResolution(ErrorAction.FAIL, "end"), to("missing"), to("start"), to(" ")],
)
def test_invalid_handler_response_fails_once_with_original_diagnostic(decision: ErrorResolution | None) -> None:
    host = Host({"a": [FAILED]})
    handler = Handler(decision)

    result = engine(host, handler).start_workflow(LINEAR, {}, "i")

    assert len(handler.errors) == 1
    assert host.calls == ["a"]
    assert result.status is InstanceStatus.FAILED
    assert (result.failure_reason or "").startswith("ERROR_HANDLER node=a: Error handler threw or returned")
    assert "; original: EXECUTION node=a" in (result.failure_reason or "")


def test_handler_error_chains_handler_cause_and_original_failure() -> None:
    log: list[Any] = []
    handlerFailure = ValueError("handler broke")
    host = Host({"a": [RuntimeError("boom")]})

    engine(host, Handler(handlerFailure), Recorder(log)).start_workflow(LINEAR, {}, "i")

    error = next(item[2] for item in log if item[1] == "workflowFailed")
    assert isinstance(error, WorkflowError)
    assert error.phase is WorkflowErrorPhase.ERROR_HANDLER
    assert error.cause is handlerFailure
    assert error.__cause__ is handlerFailure
    assert error.original is not None
    assert error.original.phase is WorkflowErrorPhase.EXECUTION
    assert isinstance(error.original.__cause__, RuntimeError)
    assert error.__context__ is error.original
    assert error.__notes__ == ["original: " + error.original.diagnostic()]
    assert "original: EXECUTION node=a: boom" in error.diagnostic()


@pytest.mark.parametrize("fatal", [KeyboardInterrupt(), SystemExit(3)])
@pytest.mark.parametrize("site", ["executor", "handler", "listener"])
def test_base_exceptions_propagate_from_host_code(fatal: BaseException, site: str) -> None:
    host = Host({"a": [fatal if site == "executor" else FAILED]})
    handler = Handler(fatal if site == "handler" else FAIL)
    recorder = Recorder([])
    if site == "listener":
        recorder.raiseOn = ("entered", fatal)

    with pytest.raises(type(fatal)):
        engine(host, handler, recorder).start_workflow(LINEAR, {}, "i")


# ---------------------------------------------------------------- listener guarantees


def test_callback_order_and_snapshots_follow_the_java_contract() -> None:
    log: list[Any] = []
    host = Host({"a": [done(x=1)]})

    result = engine(host, None, Recorder(log)).start_workflow(LINEAR, {}, "i")

    assert [(c, i) for _, c, i, _ in log] == [
        ("started", None),
        ("entered", "start"),
        ("edge", "e1"),
        ("entered", "a"),
        ("completed", "a"),
        ("edge", "e2"),
        ("entered", "end"),
        ("workflowCompleted", None),
    ]
    snapshots = {(c, i): s for _, c, i, s in log}
    # Start entry is notified before its history record; later entries follow theirs.
    assert snapshots[("entered", "start")].history == ()
    assert [h.node_id for h in snapshots[("entered", "a")].history or ()] == ["start", "a"]
    # Edge-followed precedes target entry.
    assert [h.node_id for h in snapshots[("edge", "e1")].history or ()] == ["start"]
    # Node-completed follows the output/history/context update.
    completedSnapshot = snapshots[("completed", "a")]
    assert dict(completedSnapshot.context or {}) == {"x": 1}
    assert list(completedSnapshot.history or ())[-1].completed_on is not None
    assert snapshots[("workflowCompleted", None)].status is InstanceStatus.COMPLETED
    assert result.status is InstanceStatus.COMPLETED


def test_edge_followed_precedes_join_arrival_accounting() -> None:
    log: list[Any] = []
    flow = workflow(
        [start(), human("h1"), human("h2"), action("j"), end()],
        [
            edge("e1", "start", "h1"),
            edge("e2", "start", "h2"),
            edge("e3", "h1", "j"),
            edge("e4", "h2", "j"),
            edge("e5", "j", "end"),
        ],
    )
    eng = engine(Host({"j": [done()]}), None, Recorder(log))
    parked = eng.start_workflow(flow, {}, "i")

    eng.complete_node(flow, parked, "h1", done())

    edgeSnapshot = next(s for _, c, i, s in log if (c, i) == ("edge", "e3"))
    assert dict(edgeSnapshot.join_arrivals) == {}


def test_pending_and_failed_results_omit_node_completed() -> None:
    log: list[Any] = []
    pendingFlow = engine(Host({"a": [PENDING]}), None, Recorder(log))
    pendingFlow.start_workflow(LINEAR, {}, "i")
    engine(Host({"a": [FAILED]}), Handler(FAIL), Recorder(log)).start_workflow(LINEAR, {}, "i")

    assert not any(c == "completed" for _, c, _, _ in log)


def test_recovery_transition_does_not_invent_an_edge_followed_callback() -> None:
    log: list[Any] = []
    result = engine(Host({"a": [FAILED]}), Handler(to("end")), Recorder(log)).start_workflow(LINEAR, {}, "i")

    assert result.status is InstanceStatus.COMPLETED
    assert [(c, i) for _, c, i, _ in log][-3:] == [("entered", "a"), ("entered", "end"), ("workflowCompleted", None)]
    assert [(h.node_id, h.edge_id) for h in result.history or ()][-1] == ("end", None)


def test_throwing_listener_does_not_stop_later_listeners_or_execution() -> None:
    log: list[Any] = []
    first, second = Recorder(log, "first"), Recorder(log, "second")
    first.raiseOn = ("entered", RuntimeError("listener failure"))

    result = engine(Host({"a": [done()]}), None, first, second).start_workflow(LINEAR, {}, "i")

    assert result.status is InstanceStatus.COMPLETED
    entered = [(name, i) for name, c, i, _ in log if c == "entered"]
    assert entered == [(n, i) for i in ("start", "a", "end") for n in ("first", "second")]


def test_registration_list_mutation_after_construction_has_no_effect() -> None:
    log: list[Any] = []
    registered: list[WorkflowEventListener] = [Recorder(log, "kept")]
    eng = WorkflowEngine(Host({"a": [done()]}), registered)
    registered.clear()
    registered.append(Recorder(log, "late"))

    eng.start_workflow(LINEAR, {}, "i")

    assert {name for name, _, _, _ in log} == {"kept"}


def test_retained_snapshots_are_not_changed_by_later_progress() -> None:
    log: list[Any] = []
    flow = workflow([start(), human("h"), end()], [edge("e1", "start", "h"), edge("e2", "h", "end")])
    eng = engine(Host({}), None, Recorder(log))
    parked = eng.start_workflow(flow, {}, "i")
    retained = next(s for _, c, i, s in log if (c, i) == ("entered", "h"))
    before = (retained.status, dict(retained.context or {}), len(retained.history or ()))

    eng.complete_node(flow, parked, "h", done(answer=42))

    assert (retained.status, dict(retained.context or {}), len(retained.history or ())) == before
    assert parked.status is InstanceStatus.WAITING
    assert dict(parked.context or {}) == {}


@pytest.mark.parametrize(
    ("run", "callback", "status"),
    [
        (lambda eng: eng.start_workflow(LINEAR, {}, "i"), "workflowFailed", InstanceStatus.FAILED),
        (
            lambda eng: eng.cancel_workflow(LINEAR, eng.start_workflow(LINEAR, {}, "i")),
            "workflowCancelled",
            InstanceStatus.CANCELLED,
        ),
    ],
)
def test_terminal_callbacks_observe_terminal_state_before_the_host_persists(
    run: Callable[[WorkflowEngine], WorkflowInstance], callback: str, status: InstanceStatus
) -> None:
    log: list[Any] = []
    outcome = [FAILED] if status is InstanceStatus.FAILED else [PENDING]
    eng = engine(Host({"a": outcome}), Handler(FAIL), Recorder(log))

    returned = run(eng)

    snapshot = next(s for _, c, _, s in log if c == callback)
    assert snapshot.status is status
    assert snapshot == returned
