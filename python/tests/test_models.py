import dataclasses
from typing import Any

import pytest

from apitomy_flow import (
    ActiveBranch,
    HistoryEntry,
    InstanceStatus,
    Instant,
    NodeType,
    Position,
    Workflow,
    WorkflowEdge,
    WorkflowInstance,
    WorkflowNode,
)
from apitomy_flow.config import (
    ActionConfig,
    HumanTaskConfig,
    ReceiveEventConfig,
    StartConfig,
    WaitConfig,
    config_for,
)
from apitomy_flow.snapshots import OwnedMap, thaw
from apitomy_flow.temporal import Duration, LookbackMode


def node(nodeType: NodeType, config: dict[str, Any] | None) -> WorkflowNode:
    return WorkflowNode("n", nodeType, "N", config, Position(0.0, 0.0))


def test_models_are_frozen_and_snapshot_constructor_input() -> None:
    config: dict[str, Any] = {"inputs": {"a": [1]}}
    workflowNode = node(NodeType.ACTION, config)
    config["inputs"]["a"].append(2)
    assert thaw(workflowNode.config) == {"inputs": {"a": [1]}}
    with pytest.raises(dataclasses.FrozenInstanceError):
        workflowNode.name = "x"  # type: ignore[misc]


def test_null_config_and_collections_normalize() -> None:
    assert dict(node(NodeType.END, None).config) == {}
    workflow = Workflow("w", None, None, None, None, None)
    assert workflow.nodes == () and workflow.edges == ()
    edge = WorkflowEdge("e", "a", "b", None, 0, False, None)
    assert edge.is_timeout is False


def test_instance_snapshots_and_normalizes() -> None:
    context: dict[str, Any] = {"x": {"y": 1}}
    history = [HistoryEntry("s", "S", None, None, Instant(0, 0), Instant(1, 0), {"o": [1]})]
    instance = WorkflowInstance(
        "i", "w", "s", InstanceStatus.RUNNING, context, history, None, None, None, Instant(0, 0), Instant(0, 0)
    )
    context["x"]["y"] = 2
    history.clear()
    assert thaw(instance.context) == {"x": {"y": 1}}
    assert len(instance.history or ()) == 1
    assert instance.active_branches == ()
    assert isinstance(instance.join_arrivals, OwnedMap)
    entry = (instance.history or ())[0]
    assert entry.branch_id is None and entry.input is None and entry.title is None and entry.body is None


def test_join_arrivals_are_owned() -> None:
    arrivals = {"j": ["e1"]}
    instance = WorkflowInstance(
        "i", "w", None, InstanceStatus.RUNNING, {}, [], [ActiveBranch("b", "n")], arrivals, None, None, None
    )
    arrivals["j"].append("e2")
    assert thaw(instance.join_arrivals) == {"j": ["e1"]}


def test_config_view_preserves_wire_and_applies_defaults() -> None:
    raw = {"inputs": [{"name": "a", "x-ext": 1}], "x-other": None}
    view = config_for(node(NodeType.START, raw))
    assert isinstance(view, StartConfig)
    field = view.inputs()[0]
    assert field.type() == "string"
    assert field.required() is False
    assert thaw(field.wire) == {"name": "a", "x-ext": 1}
    assert thaw(view.wire) == raw


def test_required_must_be_boolean() -> None:
    field = config_for(node(NodeType.START, {"inputs": [{"name": "a", "required": 1}]}))
    assert isinstance(field, StartConfig)
    with pytest.raises(ValueError, match="required"):
        field.inputs()[0].required()


def test_text_accessors_reject_wrong_types() -> None:
    view = config_for(node(NodeType.ACTION, {"actionType": 5, "inputs": [], "outputs": {}}))
    assert isinstance(view, ActionConfig)
    with pytest.raises(ValueError, match="actionType"):
        view.action_type()
    with pytest.raises(ValueError, match="config object"):
        view.inputs()
    with pytest.raises(ValueError, match="outputs"):
        view.outputs()
    with pytest.raises(ValueError, match="entries"):
        ActionConfig({"outputs": [None]}).outputs()


def test_effective_context_key() -> None:
    view = HumanTaskConfig({"outputs": [{"name": "a", "contextKey": "  "}, {"name": "b", "contextKey": "k"}]})
    assert [field.effective_context_key() for field in view.outputs()] == ["a", "k"]


def test_receive_event_view() -> None:
    view = config_for(
        node(
            NodeType.RECEIVE_EVENT,
            {
                "eventType": "e",
                "match": ["${a}"],
                "outputs": [{"contextKey": "k", "expression": "${event}"}],
                "lookback": "PT1M",
                "timeout": "PT5S",
                "correlationKey": {"subscriptionKey": "s", "eventKey": "k"},
            },
        )
    )
    assert isinstance(view, ReceiveEventConfig)
    assert view.match() == ["${a}"]
    assert view.outputs()[0].expression() == "${event}"
    assert view.parsed_lookback().mode is LookbackMode.DURATION
    correlation = view.correlation_key()
    assert correlation is not None and correlation.subscription_key() == "s"
    assert ReceiveEventConfig({}).correlation_key() is None
    with pytest.raises(ValueError, match="match"):
        ReceiveEventConfig({"match": [1]}).match()


def test_wait_view_and_options() -> None:
    assert WaitConfig({"duration": "PT1S"}).duration() == "PT1S"
    options = HumanTaskConfig({"outputs": [{"name": "c", "options": [{"label": "L", "value": "v"}]}]})
    assert options.outputs()[0].options()[0].value() == "v"
    assert Duration.parse("PT1S") == Duration(10**9)
