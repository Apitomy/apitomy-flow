"""Graph index lookups: priority ordering, declaration ties, and per-definition binding."""

import dataclasses

import pytest
from workflows import action, edge, end, start, workflow

from apitomy_flow.graph import WorkflowGraphIndex


def test_outgoing_sorted_by_priority_with_declaration_order_ties() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), action("c"), end()],
        [
            edge("late", "start", "a", "context.x", 5),
            edge("tieFirst", "start", "b", "context.y", 1),
            edge("tieSecond", "start", "c", None, 1, True),
            edge("early", "start", "end", "context.z", -1),
        ],
    )
    index = WorkflowGraphIndex(wf)
    assert [e.id for e in index.outgoing("start")] == ["early", "tieFirst", "tieSecond", "late"]
    assert [e.id for e in index.incoming("end")] == ["early"]


def test_incoming_keeps_declaration_order_and_unknown_ids_are_empty() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), end()],
        [edge("s", "start", "a"), edge("z", "b", "end", priority=0), edge("y", "a", "end", priority=-5)],
    )
    index = WorkflowGraphIndex(wf)
    assert [e.id for e in index.incoming("end")] == ["z", "y"]
    assert index.outgoing("missing") == ()
    assert index.incoming("missing") == ()
    assert index.node("missing") is None


def test_duplicate_node_ids_resolve_to_first_declaration_and_first_start() -> None:
    wf = workflow([start("s1"), start("s2"), action("x", "first"), action("x", "second"), end()], [])
    index = WorkflowGraphIndex(wf)
    found = index.node("x")
    assert found is not None and found.config["actionType"] == "first"
    assert index.start is not None and index.start.id == "s1"


def test_same_id_different_definitions_never_share_an_index() -> None:
    one = workflow([start(), action("a"), end()], [edge("e1", "start", "a"), edge("e2", "a", "end")])
    two = dataclasses.replace(one, edges=(one.edges[0],))
    assert one.id == two.id and one.version == two.version
    assert [e.id for e in WorkflowGraphIndex(one).outgoing("a")] == ["e2"]
    assert WorkflowGraphIndex(two).outgoing("a") == ()


def test_index_is_immutable() -> None:
    index = WorkflowGraphIndex(workflow([start(), end()], [edge("e", "start", "end")]))
    with pytest.raises(AttributeError):
        index.start = None
    assert isinstance(index.outgoing("start"), tuple)


def test_null_endpoints_are_not_indexed_under_none() -> None:
    from apitomy_flow import Workflow, WorkflowEdge

    base = workflow([start(), end()], [])
    wf = Workflow("w", "W", None, None, base.nodes, [WorkflowEdge("e", None, None, None)])
    index = WorkflowGraphIndex(wf)
    assert index.outgoing(None) == () and index.incoming(None) == ()
