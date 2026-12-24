"""Non-finite numbers are rejected where they would enter an instance, so an instance can always be dumped."""

import json
import math
from typing import Any

import pytest
from test_engine_recovery import Handler, Host
from workflows import edge, end, node, start, workflow

from apitomy_flow import (
    ErrorResolution,
    InstanceStatus,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEngine,
    WorkflowError,
    WorkflowEventListener,
    WorkflowInstance,
    dump_instance,
    instance_from_dict,
    instance_to_dict,
    load_instance,
)
from apitomy_flow.errors import WorkflowErrorPhase
from apitomy_flow.snapshots import freeze, require_finite

COMPLETED = NodeResultStatus.COMPLETED
PENDING = NodeResultStatus.PENDING
NON_FINITE = [math.nan, math.inf, -math.inf]


def single(kind: str, config: dict[str, Any]) -> Workflow:
    """start -> n (the node under test) -> after (parked human task) -> end, with a parked ``repair`` task."""
    return workflow(
        [start(), node("n", kind, config), node("after", "human-task"), node("repair", "human-task"), end()],
        [edge("e1", "start", "n"), edge("e2", "n", "after"), edge("e3", "after", "end"), edge("e4", "repair", "end")],
    )


def action_flow(inputs: dict[str, Any] | None = None) -> Workflow:
    return single("action", {"actionType": "t", "inputs": inputs or {}})


def event_flow(*mappings: tuple[str, str]) -> Workflow:
    return single(
        "receive-event", {"eventType": "e", "outputs": [{"contextKey": k, "expression": x} for k, x in mappings]}
    )


def host(output: dict[str, Any] | None = None, status: NodeResultStatus = COMPLETED) -> Host:
    return Host({"n": [NodeResult(status, output)]})


def assert_saved(instance: WorkflowInstance) -> None:
    text = dump_instance(instance)
    assert load_instance(text) == instance


# ------------------------------------------------------------------------------------------------ inputs


@pytest.mark.parametrize(
    ("value", "path"),
    [
        ("context.fee / context.amount", "rate"),
        ("1 / 0", "rate"),
        ("-1 / 0", "rate"),
        ({"rows": [1, {"x": math.inf}]}, "rate.rows[1].x"),
    ],
)
def test_action_input_fails_before_the_executor_runs(value: object, path: str) -> None:
    executor, handler = host(), Handler(ErrorResolution.fail())
    result = WorkflowEngine(executor, None, handler).start_workflow(action_flow({"ok": 1, "rate": value}))
    assert executor.calls == []
    assert result.status is InstanceStatus.FAILED
    [error] = handler.errors
    assert (error.phase, error.nodeId, error.field) == (WorkflowErrorPhase.INPUT_RESOLUTION, "n", "rate")
    assert error.expression == (value if isinstance(value, str) else None)
    assert error.message == f"{path} is not a finite number"
    assert_saved(result)


def test_human_task_input_recovers_through_the_handler() -> None:
    flow = single("human-task", {"inputs": {"avg": "context.total / context.count"}})
    engine = WorkflowEngine(None, None, Handler(ErrorResolution.transition_to("repair")))
    result = engine.start_workflow(flow, {"total": 0, "count": 0})
    assert (result.status, result.current_node_id) == (InstanceStatus.WAITING, "repair")
    assert_saved(result)
    assert_saved(engine.cancel_workflow(flow, result))


def test_info_reports_an_input_that_became_non_finite() -> None:
    flow = single("action", {"actionType": "t", "inputs": {"rate": "1 / context.count"}})
    engine = WorkflowEngine(host({"count": 0}, PENDING))
    parked = engine.start_workflow(flow, {"count": 1})
    assert parked.status is InstanceStatus.WAITING
    with pytest.raises(WorkflowError) as caught:
        engine.get_action_info(flow, parked, "n")
    assert (caught.value.phase, caught.value.field) == (WorkflowErrorPhase.INPUT_RESOLUTION, "rate")
    assert_saved(parked)


# ------------------------------------------------------------------------------------------------ events


@pytest.mark.parametrize("status", [COMPLETED, PENDING])
@pytest.mark.parametrize("raw", ['{"v": NaN}', '{"v": 1e400}', '{"v": -Infinity}'])
@pytest.mark.parametrize(
    ("expression", "path"), [("event.v", "k"), ("event", "k.v"), ("1 / 0", "k")], ids=["scalar", "nested", "computed"]
)
def test_mapped_event_value_is_an_output_mapping_error(
    raw: str, expression: str, path: str, status: NodeResultStatus
) -> None:
    flow = event_flow(("ok", "1"), ("k", expression))
    handler = Handler(ErrorResolution.retry(), ErrorResolution.fail())
    engine = WorkflowEngine(None, None, handler)
    parked = engine.start_workflow(flow)
    result = NodeResult(status, json.loads(raw))
    assert engine.complete_node(flow, parked, "n", result) is parked
    failed = engine.complete_node(flow, parked, "n", result)
    assert failed.status is InstanceStatus.FAILED
    assert failed.context == {}
    error = handler.errors[0]
    assert (error.phase, error.field, error.expression) == (WorkflowErrorPhase.OUTPUT_MAPPING, "k", expression)
    assert error.message == f"{path} is not a finite number"
    assert_saved(failed)


def test_unmapped_event_value_is_ignored() -> None:
    flow = event_flow(("k", "event.id"), ("big", "event.bad > 5"))
    engine = WorkflowEngine()
    result = engine.complete_node(
        flow, engine.start_workflow(flow), "n", NodeResult(COMPLETED, {"id": 7, "bad": math.inf})
    )
    assert result.status is InstanceStatus.WAITING
    assert result.context == {"k": 7, "big": True}
    assert_saved(result)


# ------------------------------------------------------------------------------------------------ results


@pytest.mark.parametrize("value", NON_FINITE)
@pytest.mark.parametrize("status", [COMPLETED, PENDING])
def test_executor_output_is_a_result_validation_error(value: float, status: NodeResultStatus) -> None:
    handler = Handler(ErrorResolution.fail())
    engine = WorkflowEngine(host({"ok": 1, "a": {"b": [0, value]}}, status), None, handler)
    result = engine.start_workflow(action_flow())
    assert result.status is InstanceStatus.FAILED
    assert result.context == {}
    [error] = handler.errors
    assert (error.phase, error.nodeId, error.field) == (WorkflowErrorPhase.RESULT_VALIDATION, "n", "output")
    assert error.message == "output.a.b[1] is not a finite number"
    assert_saved(result)


@pytest.mark.parametrize("kind", ["human-task", "wait"])
@pytest.mark.parametrize("status", [COMPLETED, PENDING])
def test_external_completion_is_a_result_validation_error(kind: str, status: NodeResultStatus) -> None:
    flow = single(kind, {"duration": "PT1S"} if kind == "wait" else {})
    handler = Handler(ErrorResolution.retry(), ErrorResolution.fail())
    engine = WorkflowEngine(None, None, handler)
    parked = engine.start_workflow(flow)
    bad = NodeResult(status, {"score": math.nan})
    assert engine.complete_node(flow, parked, "n", bad) is parked
    failed = engine.complete_node(flow, parked, "n", bad)
    assert failed.status is InstanceStatus.FAILED
    assert handler.errors[0].phase is WorkflowErrorPhase.RESULT_VALIDATION
    assert_saved(failed)


def test_failed_result_stays_an_execution_error() -> None:
    handler = Handler(ErrorResolution.fail())
    engine = WorkflowEngine(host({"a": math.nan}, NodeResultStatus.FAILED), None, handler)
    result = engine.start_workflow(action_flow())
    assert handler.errors[0].phase is WorkflowErrorPhase.EXECUTION
    assert_saved(result)


# ------------------------------------------------------------------------------------- start, load, conditions


@pytest.mark.parametrize("value", NON_FINITE)
def test_start_context_is_rejected(value: float) -> None:
    executor = host()
    with pytest.raises(ValueError, match=r"^context\.a\.b\[0\] is not a finite number$"):
        WorkflowEngine(executor).start_workflow(action_flow(), {"a": {"b": [value]}})
    assert executor.calls == []


@pytest.mark.parametrize("raw", ["NaN", "1e400"])
@pytest.mark.parametrize("field", ["context", "input", "output"])
def test_loaded_instance_is_rejected(field: str, raw: str) -> None:
    flow = action_flow({"a": 1})
    wire: Any = instance_to_dict(WorkflowEngine(host({"b": 2})).start_workflow(flow, {"c": 3}))
    payload = wire["context"] if field == "context" else wire["history"][1][field]
    payload["x"] = json.loads(raw)
    with pytest.raises(ValueError, match=rf"{field}\.x is not a finite number$"):
        instance_from_dict(wire)
    with pytest.raises(ValueError, match="finite"):
        load_instance(json.dumps(wire))


def test_conditions_may_still_use_non_finite_values() -> None:
    flow = workflow(
        [start(), end("yes"), end("no")],
        [edge("e1", "start", "yes", "1 / 0 > 5"), edge("e2", "start", "no", priority=1, isDefault=True)],
    )
    engine = WorkflowEngine()
    assert engine.start_workflow(flow).current_node_id == "yes"
    assert engine.resolve_expression("1 / 0", {}) == math.inf


def test_require_finite_keeps_rejecting_shared_subtrees() -> None:
    shared = freeze({"bad": [math.nan]})
    for _ in range(2):
        with pytest.raises(ValueError, match=r"^a\.bad\[0\] is"):
            require_finite(shared, "a")
    with pytest.raises(ValueError, match=r"^b\[1\]\.bad\[0\] is"):
        require_finite(freeze([{"ok": 1.5}, shared]), "b")
    clean = freeze({"n": 10**400, "f": -0.0, "t": True, "s": "NaN", "o": object()})
    for _ in range(2):
        require_finite(clean, "c")


def test_start_history_ignores_later_changes_to_the_callers_context() -> None:
    context: dict[str, Any] = {"x": 1}

    class Changing(WorkflowEventListener):
        def on_workflow_started(self, instance: WorkflowInstance) -> None:
            context["x"] = math.nan

    flow = workflow(
        [start(inputs=[{"name": "x"}]), node("task", "human-task"), end()],
        [edge("e1", "start", "task"), edge("e2", "task", "end")],
    )
    result = WorkflowEngine(None, [Changing()]).start_workflow(flow, context)
    assert result.history[0].input == {"x": 1}
    assert_saved(result)
