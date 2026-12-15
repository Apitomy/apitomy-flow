"""Host-boundary ownership: what the engine copies, shares, retains, and never stores between calls."""

from dataclasses import dataclass
from typing import Any

import pytest
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEngine,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    dump_instance,
    instance_to_dict,
    load_instance,
)
from apitomy_flow.snapshots import OwnedList, OwnedMap


class Capturing(NodeExecutor):
    """Executor that keeps every execution context it receives and parks the node."""

    def __init__(self) -> None:
        self.contexts: list[NodeExecutionContext] = []

    def action_type(self) -> str:
        return "svc"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        self.contexts.append(context)
        return NodeResult(NodeResultStatus.PENDING)


class Retaining(WorkflowEventListener):
    """Listener that keeps the instance snapshot passed to each node-entered callback."""

    def __init__(self) -> None:
        self.entered: list[WorkflowInstance] = []

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self.entered.append(instance)


@dataclass(frozen=True)
class HostToken:
    """An opaque, immutable host value."""

    name: str


def action_flow(inputs: dict[str, Any]) -> Workflow:
    """start -> action(svc, inputs) -> task -> end."""
    return workflow(
        [
            start(),
            node("act", "action", {"actionType": "svc", "inputs": inputs}),
            node("task", "human-task", {"outputs": []}),
            end(),
        ],
        [edge("e0", "start", "act"), edge("e1", "act", "task"), edge("e2", "task", "end")],
    )


def make_engine(*executors: NodeExecutor, listeners: list[WorkflowEventListener] | None = None) -> WorkflowEngine:
    return WorkflowEngine(ExecutorProvider.from_list(list(executors)), listeners)


def test_executor_inputs_are_owned_snapshots_detached_from_host_context() -> None:
    executor = Capturing()
    context: dict[str, Any] = {"rows": [{"v": 1}, None]}
    make_engine(executor).start_workflow(action_flow({"rows": "context.rows"}), context, "i")
    context["rows"][0]["v"] = 99
    context["rows"].append("late")
    [captured] = executor.contexts
    assert isinstance(captured.inputs, OwnedMap)
    assert captured.inputs == {"rows": [{"v": 1}, None]}
    with pytest.raises(AttributeError):
        captured.inputs["rows"].append(1)


def test_callback_retained_snapshot_never_changes_after_later_progress() -> None:
    listener = Retaining()
    eng = make_engine(Capturing(), listeners=[listener])
    flow = action_flow({})
    parked = eng.start_workflow(flow, {"n": 1}, "i")
    retained = listener.entered[-1]
    eng.complete_node(flow, parked, "act", NodeResult(NodeResultStatus.COMPLETED, {"n": 2}))
    assert retained.status is InstanceStatus.RUNNING
    assert retained.context == {"n": 1}
    assert retained.history is not None and len(retained.history) == 2


def test_original_completion_payload_is_snapshotted_at_the_call() -> None:
    eng = make_engine(Capturing())
    flow = action_flow({})
    parked = eng.start_workflow(flow, {}, "i")
    payload: dict[str, Any] = {"result": {"items": [1, None]}}
    resumed = eng.complete_node(flow, parked, "act", NodeResult(NodeResultStatus.COMPLETED, payload))
    payload["result"]["items"].append(3)
    payload["extra"] = True
    assert resumed.context == {"result": {"items": [1, None]}}
    assert resumed.history is not None and resumed.history[1].output == {"result": {"items": [1, None]}}


def test_exported_dictionaries_are_detached_and_mutable() -> None:
    parked = make_engine(Capturing()).start_workflow(action_flow({}), {"nested": {"list": [None]}}, "i")
    exported: dict[str, Any] = instance_to_dict(parked)
    exported["context"]["nested"]["list"].append(1)
    exported["status"] = "completed"
    assert parked.context == {"nested": {"list": [None]}}
    assert parked.status is InstanceStatus.WAITING
    assert instance_to_dict(parked)["context"] == {"nested": {"list": [None]}}


def test_nested_lists_and_nulls_survive_the_wire_exactly() -> None:
    context: dict[str, Any] = {"a": [None, [1, None], {"n": None}], "empty": [], "none": None}
    parked = make_engine(Capturing()).start_workflow(action_flow({}), context, "i")
    restored = load_instance(dump_instance(parked))
    assert restored.context == context
    assert restored.context is not None and "none" in restored.context and restored.context["none"] is None
    assert dump_instance(restored) == dump_instance(parked)


def test_opaque_immutable_host_values_are_retained_by_reference_but_never_serialized() -> None:
    token = HostToken("db")
    executor = Capturing()
    eng = make_engine(executor)
    flow = action_flow({"token": "context.token"})
    parked = eng.start_workflow(flow, {"token": token}, "i")
    resumed = eng.complete_node(flow, parked, "act", NodeResult(NodeResultStatus.COMPLETED, {}))
    assert executor.contexts[0].inputs["token"] is token
    assert resumed.context is not None and resumed.context["token"] is token
    with pytest.raises(TypeError, match="JSON"):
        dump_instance(resumed)


def test_large_payload_is_shared_across_transitions_not_recopied(monkeypatch: pytest.MonkeyPatch) -> None:
    big = [{"index": index, "tags": ["a", None]} for index in range(5000)]
    eng = make_engine(Capturing())
    flow = action_flow({})
    parked = eng.start_workflow(flow, {"big": big}, "i")
    assert parked.context is not None
    shared = parked.context["big"]
    assert isinstance(shared, OwnedList)
    wraps = [0]
    for owned in (OwnedMap, OwnedList):
        original = owned.__dict__["_wrap"].__func__

        def counting(cls: type, values: Any, original: Any = original) -> Any:
            wraps[0] += 1
            return original(cls, values)

        monkeypatch.setattr(owned, "_wrap", classmethod(counting))
    resumed = eng.complete_node(flow, parked, "act", NodeResult(NodeResultStatus.COMPLETED, {"ok": True}))
    assert resumed.context is not None and resumed.context["big"] is shared
    assert 0 < wraps[0] < 50, f"completion copied {wraps[0]} containers; the 5000-row payload must be shared"


def test_one_provider_serves_independent_instances_without_engine_state() -> None:
    executor = Capturing()
    eng = make_engine(executor)
    snapshot = dict(vars(eng)) if hasattr(eng, "__dict__") else None
    flow = action_flow({"who": "context.who"})
    first = eng.start_workflow(flow, {"who": "first"}, "a")
    second = eng.start_workflow(flow, {"who": "second"}, "b")
    secondDone = eng.complete_node(flow, second, "act", NodeResult(NodeResultStatus.COMPLETED, {"step": 2}))
    firstDone = eng.complete_node(flow, first, "act", NodeResult(NodeResultStatus.COMPLETED, {"step": 1}))
    assert [captured.inputs["who"] for captured in executor.contexts] == ["first", "second"]
    assert firstDone.context == {"who": "first", "step": 1}
    assert secondDone.context == {"who": "second", "step": 2}
    assert first.context == {"who": "first"} and second.context == {"who": "second"}
    fresh = make_engine(executor).complete_node(flow, first, "act", NodeResult(NodeResultStatus.COMPLETED, {"step": 1}))
    assert instance_to_dict(fresh)["context"] == instance_to_dict(firstDone)["context"]
    assert snapshot is None or dict(vars(eng)) == snapshot
