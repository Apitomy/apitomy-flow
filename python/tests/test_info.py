"""Native parked-node introspection tests: getters are read-only, typed, and follow Java eligibility."""

from dataclasses import replace
from typing import Any

import pytest
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    ActionInfo,
    Duration,
    EventLookback,
    ExecutorProvider,
    HumanTaskInfo,
    InstanceStatus,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    OutputDefinition,
    OutputOption,
    ReceiveEventInfo,
    WaitInfo,
    WorkflowEngine,
    WorkflowError,
    WorkflowErrorPhase,
)
from apitomy_flow.snapshots import freeze_map


def linear(middle: dict[str, Any]) -> Any:
    """start -> middle -> end."""
    return workflow(
        [start(), middle, end()],
        [edge("e1", "start", middle["id"]), edge("e2", middle["id"], "end")],
    )


def test_human_task_info_applies_output_defaults_and_resolves_presentation() -> None:
    flow = linear(
        node(
            "task",
            "human-task",
            {
                "title": "'Review ' += context.n",
                "description": "Desc",
                "body": "Count: ${context.n}, flag ${context.ok}",
                "inputs": {"v": "context.n + 1"},
                "outputs": [
                    {"name": "ok", "type": "boolean"},
                    {"name": "c", "widget": "select", "options": [{"label": "A", "value": "a"}], "contextKey": "k"},
                ],
            },
        )
    )
    engine = WorkflowEngine()
    instance = engine.start_workflow(flow, {"n": 2, "ok": True})
    info = engine.get_human_task_info(flow, instance)
    assert isinstance(info, HumanTaskInfo)
    assert info.title == "Review 2"
    assert info.body == "Count: 2, flag true"
    assert dict(info.inputs) == {"v": 3}
    assert info.outputs == (
        OutputDefinition("ok", "boolean", False, "ok", None, "checkbox", None, None, None),
        OutputDefinition("c", "string", False, "c", None, "select", None, (OutputOption("A", "a"),), "k"),
    )
    assert engine.get_human_task_info(flow, instance, "task") == info
    assert engine.get_action_info(flow, instance) is None
    assert engine.get_wait_info(flow, instance) is None
    assert engine.get_receive_event_info(flow, instance) is None


def test_info_is_read_only_and_reflects_current_context_while_history_keeps_entry_values() -> None:
    flow = workflow(
        [
            start(),
            node("edit", "human-task", {}),
            node("task", "human-task", {"title": "context.t", "body": "${context.t}"}),
            end(),
        ],
        [
            edge("e0", "start", "edit"),
            edge("e1", "start", "task"),
            edge("e2", "edit", "end"),
            edge("e3", "task", "end"),
        ],
    )
    engine = WorkflowEngine()
    instance = engine.start_workflow(flow, {"t": "one"})
    instance = engine.complete_node(flow, instance, "edit", NodeResult(NodeResultStatus.COMPLETED, {"t": "two"}))
    info = engine.get_human_task_info(flow, instance, "task")
    assert info is not None and (info.title, info.body) == ("two", "two")
    entry = next(h for h in instance.history or () if h.node_id == "task")
    assert (entry.title, entry.body) == ("one", "one")


def test_unresolvable_inputs_raise_without_mutation() -> None:
    flow = linear(node("call", "action", {"actionType": "p", "inputs": {"x": "context.n.a.b"}}))

    class Pending(NodeExecutor):
        def action_type(self) -> str:
            return "p"

        def execute(self, context: Any) -> NodeResult:
            return NodeResult(NodeResultStatus.PENDING, {})

    class Provider(ExecutorProvider):
        def get_executor(self, action_type: str) -> NodeExecutor | None:
            return Pending()

    engine = WorkflowEngine(Provider())
    instance = engine.start_workflow(flow, {"n": {"a": {"b": 1}}})
    assert engine.get_action_info(flow, instance) == ActionInfo("call", "call", "p", {"x": 1}, ())
    broken = replace(instance, context=freeze_map({"n": None}))
    with pytest.raises(WorkflowError) as raised:
        engine.get_action_info(flow, broken)
    assert raised.value.phase is WorkflowErrorPhase.INPUT_RESOLUTION
    assert broken.status is InstanceStatus.WAITING


def test_wait_and_receive_event_info_use_precise_durations() -> None:
    flow = linear(node("w", "wait", {"duration": "P1D"}))
    engine = WorkflowEngine()
    instance = engine.start_workflow(flow)
    assert engine.get_wait_info(flow, instance) == WaitInfo("w", "w", Duration.parse("PT24H"))

    eventFlow = workflow(
        [
            start(),
            node(
                "ev",
                "receive-event",
                {
                    "eventType": "x",
                    "lookback": "PT10M",
                    "correlationKey": {"subscriptionKey": "context.ok", "eventKey": "event.k"},
                    "outputs": [{"contextKey": "a", "expression": "event"}],
                },
            ),
            end(),
        ],
        [edge("e1", "start", "ev"), edge("e2", "ev", "end")],
    )
    instance = engine.start_workflow(eventFlow, {"ok": False})
    info = engine.get_receive_event_info(eventFlow, instance)
    assert isinstance(info, ReceiveEventInfo)
    assert info.lookback == EventLookback.of_duration(Duration.parse("PT10M"))
    assert info.subscription_key == "false"
    assert info.timeout is None
    assert info.to_dict()["outputMappings"] == [{"contextKey": "a", "expression": "event"}]


def test_resolve_expression_delegates_to_evaluator() -> None:
    assert WorkflowEngine().resolve_expression("context.a + 1", {"a": 1}) == 2
    assert WorkflowEngine().resolve_expression(None, {}) is None
