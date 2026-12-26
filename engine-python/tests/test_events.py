"""Receive-event correlation and timeout mechanics not observable through the shared JSON cases.

The JSON-observable expectations are owned by ``events.json``/``introspection.json`` and run through
``test_engine_tck.py``; these tests cover immutability, callback objects, and Python-specific key text.
"""

from typing import Any

import pytest
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    Duration,
    InstanceStatus,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    WorkflowStateError,
)
from apitomy_flow.info import key_text


def receive(nodeId: str, eventType: str, **config: Any) -> dict[str, Any]:
    """Build a receive-event node."""
    return node(nodeId, "receive-event", {"eventType": eventType, "match": [], **config})


def timed() -> Workflow:
    """start -> recv (PT1H) -> done | timeout -> expired."""
    return workflow(
        [start(), receive("recv", "payment", timeout="PT1H"), end("done"), end("expired")],
        [
            edge("e1", "start", "recv"),
            edge("e2", "recv", "done"),
            edge("t1", "recv", "expired", isTimeout=True),
        ],
    )


class Recorder(WorkflowEventListener):
    """Records completed nodes (with result output) and followed edges."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        assert result is not None
        self.events.append(("completed", (node.id, dict(result.output or {}))))

    def on_edge_followed(self, instance: WorkflowInstance, edge: WorkflowEdge) -> None:
        self.events.append(("edge", edge.id))


def test_matching_never_mutates_or_delivers() -> None:
    flow = workflow(
        [start(), receive("wait", "t", correlationKey={"subscriptionKey": "context.k", "eventKey": "event.k"}), end()],
        [edge("e1", "start", "wait"), edge("e2", "wait", "end")],
    )
    engine = WorkflowEngine()
    instance = engine.start_workflow(flow, {"k": "a"})
    before = (instance.status, instance.context, instance.history, instance.active_branches)
    assert engine.matches_event(flow, instance, {"type": "t", "k": "a"})
    assert engine.matches_event(flow, instance, {"type": "t", "k": "a"}, node_id="wait")
    assert (instance.status, instance.context, instance.history, instance.active_branches) == before


def test_evaluate_event_key_accepts_none_event() -> None:
    flow = workflow(
        [start(), receive("wait", "t", correlationKey={"subscriptionKey": "context.k", "eventKey": "event.k"}), end()],
        [edge("e1", "start", "wait"), edge("e2", "wait", "end")],
    )
    assert WorkflowEngine().evaluate_event_key(flow, "wait", None) is None


def test_timeout_fires_real_callbacks_with_empty_output_and_leaves_input_untouched() -> None:
    recorder = Recorder()
    engine = WorkflowEngine(listeners=[recorder])
    flow = timed()
    parked = engine.start_workflow(flow, {})
    recorder.events.clear()
    timedOut = engine.on_receive_event_timeout(flow, parked, "recv")
    assert parked.status is InstanceStatus.WAITING
    assert timedOut.status is InstanceStatus.COMPLETED
    assert recorder.events[:2] == [("completed", ("recv", {})), ("edge", "t1")]
    assert [h.node_id for h in timedOut.history or ()] == ["start", "recv", "expired"]


def test_timeout_on_unknown_or_ineligible_node_returns_same_instance() -> None:
    engine = WorkflowEngine()
    flow = timed()
    parked = engine.start_workflow(flow, {})
    assert engine.on_receive_event_timeout(flow, parked, "missing") is parked
    assert engine.on_receive_event_timeout(flow, parked, "done") is parked


def test_timeout_without_timeout_edge_raises_state_error() -> None:
    flow = workflow(
        [start(), receive("recv", "payment"), end()],
        [edge("e1", "start", "recv"), edge("e2", "recv", "end")],
    )
    engine = WorkflowEngine()
    parked = engine.start_workflow(flow, {})
    with pytest.raises(WorkflowStateError, match="no timeout edge: recv"):
        engine.on_receive_event_timeout(flow, parked, "recv")


def timed_task(timeout: object = "PT1H") -> Workflow:
    """start -> task (timeout) -> done | timeout -> expired."""
    return workflow(
        [start(), node("task", "human-task", {"timeout": timeout}), end("done"), end("expired")],
        [
            edge("e1", "start", "task"),
            edge("e2", "task", "done"),
            edge("t1", "task", "expired", isTimeout=True),
        ],
    )


def test_human_task_timeout_fires_callbacks_and_is_exposed_as_a_duration() -> None:
    recorder = Recorder()
    engine = WorkflowEngine(listeners=[recorder])
    flow = timed_task()
    parked = engine.start_workflow(flow, {})
    info = engine.get_human_task_info(flow, parked)
    assert info is not None and info.timeout == Duration.parse("PT1H")
    recorder.events.clear()
    timedOut = engine.on_human_task_timeout(flow, parked, "task")
    assert parked.status is InstanceStatus.WAITING
    assert timedOut.status is InstanceStatus.COMPLETED
    assert recorder.events[:2] == [("completed", ("task", {})), ("edge", "t1")]
    assert [h.node_id for h in timedOut.history or ()] == ["start", "task", "expired"]


def test_human_task_timeout_returns_same_instance_when_not_a_parked_human_task() -> None:
    engine = WorkflowEngine()
    flow = timed_task()
    parked = engine.start_workflow(flow, {})
    assert engine.on_human_task_timeout(flow, parked, "missing") is parked
    assert engine.on_human_task_timeout(flow, parked, "done") is parked
    assert engine.on_receive_event_timeout(flow, parked, "task") is parked
    done = engine.complete_node(flow, parked, "task", NodeResult(NodeResultStatus.COMPLETED, {}))
    assert engine.on_human_task_timeout(flow, done, "task") is done
    eventFlow = timed()
    eventParked = engine.start_workflow(eventFlow, {})
    assert engine.on_human_task_timeout(eventFlow, eventParked, "recv") is eventParked


def test_human_task_timeout_without_timeout_edge_raises_state_error() -> None:
    flow = workflow(
        [start(), node("task", "human-task"), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")]
    )
    engine = WorkflowEngine()
    parked = engine.start_workflow(flow, {})
    with pytest.raises(WorkflowStateError, match="Human-task node has no timeout edge: task"):
        engine.on_human_task_timeout(flow, parked, "task")


@pytest.mark.parametrize(
    ("value", "text"),
    [(7, "7"), (2**64 + 1, "18446744073709551617"), ("o-1", "o-1"), (True, "true"), (None, None)],
)
def test_key_text_scalar_forms(value: object, text: str | None) -> None:
    assert key_text(value) == text


def test_failing_match_expression_logs_exception_with_traceback(caplog: pytest.LogCaptureFixture) -> None:
    """A failing match expression is a non-match but is logged with its traceback for diagnosis."""
    import logging

    from apitomy_flow.config import ReceiveEventConfig
    from apitomy_flow.events import matches

    parsed = workflow([start(), receive("r", "ping", match=["${undefinedFn(1)}"]), end()], [])
    receiveNode = parsed.nodes[1]
    config = receiveNode.typed_config()
    assert isinstance(config, ReceiveEventConfig)
    with caplog.at_level(logging.WARNING, logger="apitomy_flow.events"):
        assert matches(config, {}, {"type": "ping"}) is False
    records = [record for record in caplog.records if "Event match expression failed" in record.getMessage()]
    assert len(records) == 1
    assert records[0].exc_info is not None
