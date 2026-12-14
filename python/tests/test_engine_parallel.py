"""Structured fork/join execution: branch identity, join accounting, parking, fail-fast, and shared budgets.

Mirrors ``WorkflowEngineParallelTest`` / ``ParallelTopologyTest`` mechanics natively; the JSON-observable
expectations are owned by ``parallel.json`` and ``budgets.json`` and run through ``test_engine_tck.py``.
"""

import json
from typing import Any

import pytest
from workflows import action, edge, end, node, start, workflow

from apitomy_flow import (
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEngine,
    WorkflowInstance,
    WorkflowStateError,
    instance_from_dict,
    instance_to_dict,
)
from apitomy_flow.config import ActionConfig


class Outputs(NodeExecutor, ExecutorProvider):
    """Provider/executor answering each action type from a table and logging node visits in order."""

    def __init__(self, table: dict[str, NodeResult]) -> None:
        self.table = table
        self.visits: list[str | None] = []
        self.current = ""

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        self.current = action_type
        return self if action_type in self.table else None

    def action_type(self) -> str:
        return self.current

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        self.visits.append(context.node.id)
        config = context.node.typed_config()
        assert isinstance(config, ActionConfig)
        return self.table[str(config.action_type())]


def done(**output: Any) -> NodeResult:
    """A COMPLETED result with ``output``."""
    return NodeResult(NodeResultStatus.COMPLETED, output)


PENDING = NodeResult(NodeResultStatus.PENDING, {})


def human(nodeId: str) -> dict[str, Any]:
    """A human task with no declared fields."""
    return node(nodeId, "human-task", {})


def branches(instance: WorkflowInstance) -> list[tuple[str | None, str | None]]:
    """Active branches as ``(branchId, nodeId)`` pairs."""
    return [(b.branch_id, b.node_id) for b in instance.active_branches]


def visits(instance: WorkflowInstance) -> list[tuple[str | None, str | None, str | None]]:
    """History as ``(nodeId, branchId, edgeId)`` triples."""
    return [(h.node_id, h.branch_id, h.edge_id) for h in instance.history or ()]


def round_trip(instance: WorkflowInstance) -> WorkflowInstance:
    """Persist and reload ``instance`` through the JSON wire form."""
    return instance_from_dict(json.loads(json.dumps(instance_to_dict(instance))))


def human_diamond() -> Workflow:
    """start forks to human tasks h1/h2 joining at action j."""
    return workflow(
        [start(), human("h1"), human("h2"), action("j", "join"), end()],
        [
            edge("e1", "start", "h1"),
            edge("e2", "start", "h2"),
            edge("e3", "h1", "j"),
            edge("e4", "h2", "j"),
            edge("e5", "j", "end"),
        ],
    )


def test_fork_runs_both_branches_then_joins_once_with_branch_attributed_history() -> None:
    flow = workflow(
        [start(), action("a1", "left"), action("a2", "right"), action("j", "join"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "j"),
            edge("e4", "a2", "j"),
            edge("e5", "j", "end"),
        ],
    )
    host = Outputs({"left": done(left=1), "right": done(right=2), "join": done(joined=True)})

    result = WorkflowEngine(host).start_workflow(flow, {}, "i")

    assert result.status is InstanceStatus.COMPLETED
    assert host.visits == ["a1", "a2", "j"]
    assert dict(result.context or {}) == {"left": 1, "right": 2, "joined": True}
    assert visits(result) == [
        ("start", "root", None),
        ("a1", "root.0", "e1"),
        ("a2", "root.1", "e2"),
        ("j", "j#join", "e4"),
        ("end", "j#join", "e5"),
    ]
    assert result.active_branches == ()
    assert dict(result.join_arrivals) == {}


@pytest.mark.parametrize("order", [("h1", "h2"), ("h2", "h1")])
def test_join_waits_for_every_arrival_in_either_completion_order(order: tuple[str, str]) -> None:
    flow = human_diamond()
    host = Outputs({"join": done(joined=True)})
    engine = WorkflowEngine(host)
    parked = engine.start_workflow(flow, {}, "i")
    assert branches(parked) == [("root.0", "h1"), ("root.1", "h2")]
    assert parked.current_node_id is None

    first = engine.complete_node(flow, parked, order[0], done(**{order[0]: True}))

    assert first.status is InstanceStatus.WAITING
    remaining = order[1]
    assert branches(first) == [("root.0" if remaining == "h1" else "root.1", remaining)]
    assert first.current_node_id == remaining
    arrived = "e3" if order[0] == "h1" else "e4"
    assert {k: list(v) for k, v in first.join_arrivals.items()} == {"j": [arrived]}
    assert host.visits == []

    final = engine.complete_node(flow, round_trip(first), remaining, done(**{remaining: True}))

    assert final.status is InstanceStatus.COMPLETED
    assert host.visits == ["j"]
    assert dict(final.join_arrivals) == {}
    assert dict(final.context or {}) == {"h1": True, "h2": True, "joined": True}


def test_completing_one_parked_node_does_not_run_unanswered_siblings() -> None:
    flow = workflow(
        [start(), action("p1", "park"), action("p2", "park"), action("p3", "park"), action("j", "join"), end()],
        [
            edge("e1", "start", "p1"),
            edge("e2", "start", "p2"),
            edge("e3", "start", "p3"),
            edge("e4", "p1", "j"),
            edge("e5", "p2", "j"),
            edge("e6", "p3", "j"),
            edge("e7", "j", "end"),
        ],
    )
    host = Outputs({"park": PENDING, "join": done()})
    engine = WorkflowEngine(host)
    parked = engine.start_workflow(flow, {}, "i")
    assert host.visits == ["p1", "p2", "p3"]

    resumed = engine.complete_node(flow, parked, "p2", done(p2=True))

    assert host.visits == ["p1", "p2", "p3"]
    assert branches(resumed) == [("root.0", "p1"), ("root.2", "p3")]
    assert {k: list(v) for k, v in resumed.join_arrivals.items()} == {"j": ["e5"]}
    assert [(h.node_id, h.completed_on is not None) for h in resumed.history or ()] == [
        ("start", True),
        ("p1", False),
        ("p2", True),
        ("p3", False),
    ]


def test_nested_fork_continues_on_java_join_branch_identity_and_fires_each_join_once() -> None:
    flow = workflow(
        [
            start(),
            action("outer", "pass"),
            action("i1", "pass"),
            action("i2", "pass"),
            action("ij", "pass"),
            action("side", "pass"),
            action("oj", "pass"),
            end(),
        ],
        [
            edge("e1", "start", "outer"),
            edge("e2", "start", "side"),
            edge("e3", "outer", "i1"),
            edge("e4", "outer", "i2"),
            edge("e5", "i1", "ij"),
            edge("e6", "i2", "ij"),
            edge("e7", "ij", "oj"),
            edge("e8", "side", "oj"),
            edge("e9", "oj", "end"),
        ],
    )
    host = Outputs({"pass": done()})

    result = WorkflowEngine(host).start_workflow(flow, {}, "i")

    assert result.status is InstanceStatus.COMPLETED
    assert host.visits.count("ij") == 1
    assert host.visits.count("oj") == 1
    byNode = {nodeId: branchId for nodeId, branchId, _ in visits(result)}
    assert byNode["i1"] == "root.0.0"
    assert byNode["i2"] == "root.0.1"
    assert byNode["outer"] == "root.0"
    assert byNode["ij"] == "ij#join"
    assert byNode["side"] == "root.1"
    assert byNode["oj"] == "oj#join"
    assert byNode["end"] == "oj#join"


def test_looped_fork_repeats_with_fresh_join_accounting() -> None:
    flow = workflow(
        [start(), action("f", "fork"), human("h1"), human("h2"), action("j", "count"), end()],
        [
            edge("e0", "start", "f"),
            edge("e1", "f", "h1"),
            edge("e2", "f", "h2"),
            edge("e3", "h1", "j"),
            edge("e4", "h2", "j"),
            edge("again", "j", "f", condition="context.again == true", priority=0),
            edge("e5", "j", "end", isDefault=True, priority=1),
        ],
    )
    counts = iter([done(again=True), done(again=False)])

    class Counter(Outputs):
        def execute(self, context: NodeExecutionContext) -> NodeResult:
            self.visits.append(context.node.id)
            return next(counts) if context.node.id == "j" else done()

    host = Counter({"count": done(), "fork": done()})
    engine = WorkflowEngine(host)
    first = engine.start_workflow(flow, {}, "i")
    first = engine.complete_node(flow, first, "h2", done())
    looped = engine.complete_node(flow, first, "h1", done())

    assert looped.status is InstanceStatus.WAITING
    assert branches(looped) == [("j#join.0", "h1"), ("j#join.1", "h2")]
    assert dict(looped.join_arrivals) == {}
    assert [n for n, _, _ in visits(looped)].count("h1") == 2

    looped = engine.complete_node(flow, looped, "h1", done())
    final = engine.complete_node(flow, looped, "h2", done())

    assert final.status is InstanceStatus.COMPLETED
    assert host.visits == ["f", "j", "f", "j"]


def test_mixed_pending_and_synchronous_branches_park_only_the_pending_one() -> None:
    flow = workflow(
        [start(), action("a1", "sync"), action("a2", "park"), action("j", "join"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "j"),
            edge("e4", "a2", "j"),
            edge("e5", "j", "end"),
        ],
    )
    host = Outputs({"sync": done(left=1), "park": PENDING, "join": done()})

    result = WorkflowEngine(host).start_workflow(flow, {}, "i")

    assert result.status is InstanceStatus.WAITING
    assert branches(result) == [("root.1", "a2")]
    assert result.current_node_id == "a2"
    assert {k: list(v) for k, v in result.join_arrivals.items()} == {"j": ["e3"]}
    assert "j" not in host.visits


def test_branch_failure_fails_the_whole_instance_before_sibling_continuations() -> None:
    flow = workflow(
        [start(), action("a1", "ok"), action("a2", "bad"), action("j", "join"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "j"),
            edge("e4", "a2", "j"),
            edge("e5", "j", "end"),
        ],
    )
    host = Outputs({"ok": done(left=1), "bad": NodeResult(NodeResultStatus.FAILED, {}), "join": done()})

    result = WorkflowEngine(host).start_workflow(flow, {}, "i")

    assert result.status is InstanceStatus.FAILED
    assert host.visits == ["a1", "a2"]
    assert dict(result.join_arrivals) == {}
    # Java failWorkflow retains branch/history state as of the failure (fork children entered first).
    assert branches(result) == [("root.0", "a1"), ("root.1", "a2")]
    assert [
        (n, b, e, h.completed_on is not None) for (n, b, e), h in zip(visits(result), result.history or (), strict=True)
    ] == [
        ("start", "root", None, True),
        ("a1", "root.0", "e1", True),
        ("a2", "root.1", "e2", False),
    ]
    assert dict(result.context or {}) == {"left": 1}


def test_convenience_completion_rejects_multiple_branches_but_explicit_completion_succeeds() -> None:
    flow = human_diamond()
    engine = WorkflowEngine(Outputs({"join": done()}))
    parked = engine.start_workflow(flow, {}, "i")

    with pytest.raises(WorkflowStateError, match="Multiple branches are waiting"):
        engine.complete_current_node(flow, parked, done())

    resumed = engine.complete_node(flow, parked, "h1", done(left=1))
    assert branches(resumed) == [("root.1", "h2")]
    final = engine.complete_current_node(flow, resumed, done(right=2))
    assert final.status is InstanceStatus.COMPLETED


def wide_fork(children: int) -> Workflow:
    """start forks to ``children`` human tasks, declared in reverse priority order, each ending at end."""
    nodes: list[Any] = [start(), end()] + [human(f"task{i}") for i in range(children)]
    edges: list[Any] = []
    for i in reversed(range(children)):
        edges.append(edge(f"child{i}", "start", f"task{i}", priority=i))
        edges.append(edge(f"finish{i}", f"task{i}", "end"))
    return workflow(nodes, edges)


def test_exact_budget_fork_parks_all_100_children_in_priority_order() -> None:
    result = WorkflowEngine(Outputs({})).start_workflow(wide_fork(100), {"retained": "context"}, "i")

    assert result.status is InstanceStatus.WAITING
    assert branches(result) == [(f"root.{i}", f"task{i}") for i in range(100)]


def test_excess_fork_fails_with_only_the_entered_prefix_and_no_fabricated_child() -> None:
    result = WorkflowEngine(Outputs({})).start_workflow(wide_fork(101), {"retained": "context"}, "i")

    assert result.status is InstanceStatus.FAILED
    assert "transition limit" in (result.failure_reason or "")
    assert branches(result) == [(f"root.{i}", f"task{i}") for i in range(100)]
    assert visits(result)[1:] == [(f"task{i}", f"root.{i}", f"child{i}") for i in range(100)]
    assert dict(result.context or {}) == {"retained": "context"}
    assert dict(result.join_arrivals) == {}
    assert round_trip(result) == result


def conditional_region(chooser: dict[str, Any]) -> Workflow:
    """start forks to human h1 and ``chooser`` c; c routes exclusively to x or y, merging at m before join j."""
    return workflow(
        [
            start(),
            human("h1"),
            chooser,
            action("x", "x"),
            action("y", "y"),
            action("m", "merge"),
            action("j", "join"),
            end(),
        ],
        [
            edge("e1", "start", "h1"),
            edge("e2", "start", "c"),
            edge("cx", "c", "x", condition="context.pick == 'x'"),
            edge("cy", "c", "y", isDefault=True, priority=1),
            edge("xm", "x", "m"),
            edge("ym", "y", "m"),
            edge("h1j", "h1", "j"),
            edge("mj", "m", "j"),
            edge("e5", "j", "end"),
        ],
    )


@pytest.mark.parametrize("pick", ["x", "y"])
@pytest.mark.parametrize("humanFirst", [True, False])
def test_conditional_exclusive_paths_inside_a_region_reach_the_join(pick: str, humanFirst: bool) -> None:
    other = "y" if pick == "x" else "x"
    host = Outputs({"choose": done(), "x": done(xOut=1), "y": done(yOut=2), "merge": done(), "join": done()})
    engine = WorkflowEngine(host)
    if humanFirst:
        # c is parked too, so h1 completes (arrives) before the conditional branch routes.
        flow = conditional_region(human("c"))
        parked = engine.start_workflow(flow, {"pick": pick}, "i")
        assert branches(parked) == [("root.0", "h1"), ("root.1", "c")]
        waiting = engine.complete_node(flow, parked, "h1", done())
        assert {k: list(v) for k, v in waiting.join_arrivals.items()} == {"j": ["h1j"]}
        final = engine.complete_node(flow, waiting, "c", done())
    else:
        # c routes synchronously, so the conditional branch arrives before h1 completes.
        flow = conditional_region(action("c", "choose"))
        parked = engine.start_workflow(flow, {"pick": pick}, "i")
        assert branches(parked) == [("root.0", "h1")]
        assert {k: list(v) for k, v in parked.join_arrivals.items()} == {"j": ["mj"]}
        final = engine.complete_node(flow, parked, "h1", done())

    assert final.status is InstanceStatus.COMPLETED
    assert host.visits.count(pick) == 1
    assert host.visits.count(other) == 0
    assert host.visits.count("m") == 1
    assert host.visits.count("j") == 1
    assert [n for n, _, _ in visits(final)].count(other) == 0
    outputs = {"x": "xOut", "y": "yOut"}
    assert outputs[pick] in (final.context or {})
    assert outputs[other] not in (final.context or {})


def test_partially_arrived_join_persists_ordered_arrivals_then_completes() -> None:
    flow = workflow(
        [start(), action("a1", "sync"), action("a2", "sync"), human("h"), action("j", "join"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "start", "h"),
            edge("a1j", "a1", "j"),
            edge("a2j", "a2", "j"),
            edge("hj", "h", "j"),
            edge("e5", "j", "end"),
        ],
    )
    host = Outputs({"sync": done(), "join": done(joined=True)})
    engine = WorkflowEngine(host)

    partial = engine.start_workflow(flow, {}, "i")

    assert partial.status is InstanceStatus.WAITING
    assert branches(partial) == [("root.2", "h")]
    assert {k: list(v) for k, v in partial.join_arrivals.items()} == {"j": ["a1j", "a2j"]}
    restored = round_trip(partial)
    assert restored == partial
    assert {k: list(v) for k, v in restored.join_arrivals.items()} == {"j": ["a1j", "a2j"]}
    assert "j" not in host.visits

    final = engine.complete_node(flow, restored, "h", done())

    assert final.status is InstanceStatus.COMPLETED
    assert host.visits.count("j") == 1
    assert dict(final.join_arrivals) == {}
    assert [(n, b) for n, b, _ in visits(final)][-2:] == [("j", "j#join"), ("end", "j#join")]
