"""Parallel-region analysis ported from Java ``ParallelRegionsTest`` plus closed-region edge cases."""

import pytest
from workflows import action, diamond, edge, end, node, start, workflow

from apitomy_flow.topology import ParallelProblem, analyze_parallel_regions


def codes(problems: tuple[ParallelProblem, ...]) -> list[tuple[str, str | None]]:
    return [(p.code, p.nodeId) for p in problems]


def test_classifies_fork_join_and_arrival_edges() -> None:
    analysis = analyze_parallel_regions(diamond())
    assert analysis.forks == ("start",)
    assert analysis.is_fork("start") and analysis.is_join("j")
    assert analysis.join_for("start") == "j"
    assert analysis.join_for("a1") is None
    assert analysis.joins == ("j",)
    assert analysis.incoming_edge_ids("j") == frozenset({"e3", "e4"})
    assert analysis.arrival_edges == {"j": ("e3", "e4")}
    assert analysis.problems == ()


def test_exclusive_choice_is_not_a_fork() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), end()],
        [
            edge("e1", "start", "a", "context.x == 1", 1),
            edge("e2", "start", "b", isDefault=True),
            edge("e3", "a", "end"),
            edge("e4", "b", "end"),
        ],
    )
    analysis = analyze_parallel_regions(wf)
    assert not analysis.is_fork("start")
    assert analysis.problems == ()


def test_mixed_fork_edges_reported() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), end()],
        [
            edge("e1", "start", "a"),
            edge("e2", "start", "b", "context.x == 1", 1),
            edge("e3", "a", "end"),
            edge("e4", "b", "end"),
        ],
    )
    analysis = analyze_parallel_regions(wf)
    assert not analysis.is_fork("start")
    assert codes(analysis.problems) == [("MIXED_FORK_EDGES", "start")]


def test_fork_to_separate_ends_reaches_end() -> None:
    wf = workflow(
        [start(), action("a1"), action("a2"), end("end1"), end("end2")],
        [edge("e1", "start", "a1"), edge("e2", "start", "a2"), edge("e3", "a1", "end1"), edge("e4", "a2", "end2")],
    )
    assert codes(analyze_parallel_regions(wf).problems) == [("PARALLEL_BRANCH_REACHES_END", "start")]


def test_fork_without_join_when_branches_never_meet_or_end() -> None:
    wf = workflow(
        [start(), action("a1"), action("a2")],
        [edge("e1", "start", "a1"), edge("e2", "start", "a2"), edge("l1", "a1", "a1"), edge("l2", "a2", "a2")],
    )
    assert codes(analyze_parallel_regions(wf).problems) == [("FORK_WITHOUT_JOIN", "start")]


def test_branch_reaching_end_before_join_is_reported() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), action("j"), end()],
        [
            edge("e1", "start", "a"),
            edge("e2", "start", "b"),
            edge("e3", "a", "j"),
            edge("e4", "b", "j", "context.ok", 0),
            edge("e5", "b", "end", isDefault=True),
            edge("e6", "j", "end"),
        ],
    )
    problems = codes(analyze_parallel_regions(wf).problems)
    assert ("PARALLEL_BRANCH_REACHES_END", "start") in problems


def test_conditional_merge_before_join_is_balanced() -> None:
    wf = workflow(
        [start(), action("a"), action("x"), action("y"), action("m"), action("b"), action("j"), end()],
        [
            edge("f1", "start", "a"),
            edge("f2", "start", "b"),
            edge("c1", "a", "x", "context.go", 0),
            edge("c2", "a", "y", isDefault=True),
            edge("m1", "x", "m"),
            edge("m2", "y", "m"),
            edge("mj", "m", "j"),
            edge("bj", "b", "j"),
            edge("je", "j", "end"),
        ],
    )
    analysis = analyze_parallel_regions(wf)
    assert analysis.problems == ()
    assert analysis.arrival_edges == {"j": ("mj", "bj")}


def test_exclusive_paths_arriving_directly_at_join_are_unbalanced() -> None:
    wf = workflow(
        [start(), action("a"), action("x"), action("y"), action("b"), action("j"), end()],
        [
            edge("f1", "start", "a"),
            edge("f2", "start", "b"),
            edge("c1", "a", "x", "context.go", 0),
            edge("c2", "a", "y", isDefault=True),
            edge("xj", "x", "j"),
            edge("yj", "y", "j"),
            edge("bj", "b", "j"),
            edge("je", "j", "end"),
        ],
    )
    assert codes(analyze_parallel_regions(wf).problems) == [("UNBALANCED_PARALLEL", "start")]


def test_nested_regions_are_analyzed_independently() -> None:
    wf = workflow(
        [start(), action("a"), action("a1"), action("a2"), action("aj"), action("b"), action("j"), end()],
        [
            edge("f1", "start", "a"),
            edge("f2", "start", "b"),
            edge("n1", "a", "a1"),
            edge("n2", "a", "a2"),
            edge("n3", "a1", "aj"),
            edge("n4", "a2", "aj"),
            edge("n5", "aj", "j"),
            edge("bj", "b", "j"),
            edge("je", "j", "end"),
        ],
    )
    analysis = analyze_parallel_regions(wf)
    assert analysis.forks == ("start", "a")
    assert analysis.join_for("start") == "j" and analysis.join_for("a") == "aj"
    assert analysis.joins == ("j", "aj")
    assert analysis.problems == ()


def test_outside_arrival_at_join_is_crossing() -> None:
    wf = workflow(
        [start(), action("pre"), action("f"), action("a"), action("b"), action("j"), end()],
        [
            edge("s0", "start", "pre", "context.go", 0),
            edge("s1", "start", "j", isDefault=True),
            edge("p", "pre", "f"),
            edge("f1", "f", "a"),
            edge("f2", "f", "b"),
            edge("aj", "a", "j"),
            edge("bj", "b", "j"),
            edge("je", "j", "end"),
        ],
    )
    assert codes(analyze_parallel_regions(wf).problems) == [("CROSSING_PARALLEL_REGIONS", "f")]


def test_reentry_into_unjoined_fork_is_a_region_cycle() -> None:
    wf = workflow(
        [start(), action("f"), action("a"), action("b"), action("j"), end()],
        [
            edge("s", "start", "f"),
            edge("f1", "f", "a"),
            edge("f2", "f", "b"),
            edge("back", "a", "f", "context.again", 0),
            edge("aj", "a", "j", isDefault=True),
            edge("bj", "b", "j"),
            edge("je", "j", "end"),
        ],
    )
    assert ("PARALLEL_REGION_CYCLE", "f") in codes(analyze_parallel_regions(wf).problems)


def test_timeout_edges_never_make_a_fork() -> None:
    wf = workflow(
        [start(), node("recv", "receive-event", {"eventType": "x", "timeout": "PT1M"}), action("t"), end()],
        [
            edge("s", "start", "recv"),
            edge("ok", "recv", "end"),
            edge("late", "recv", "t", isTimeout=True),
            edge("te", "t", "end"),
        ],
    )
    analysis = analyze_parallel_regions(wf)
    assert analysis.forks == () and analysis.problems == ()


def fork_timeout_problems(forkType: str, target: str) -> list[tuple[str, str | None]]:
    """start -> f -> (a -> a2, b) -> j -> after -> end, with a timeout edge from f to ``target``."""
    wf = workflow(
        [
            start(),
            node("f", forkType, {"eventType": "x", "timeout": "PT1H"}),
            *(node(nodeId, "human-task") for nodeId in ("a", "a2", "b", "j", "after")),
            end(),
            end("expired"),
        ],
        [
            edge("s", "start", "f"),
            edge("fa", "f", "a"),
            edge("fb", "f", "b"),
            edge("a12", "a", "a2"),
            edge("aj", "a2", "j"),
            edge("bj", "b", "j"),
            edge("ja", "j", "after"),
            edge("ae", "after", "end"),
            edge("t", "f", target, isTimeout=True),
        ],
    )
    return codes(analyze_parallel_regions(wf).problems)


@pytest.mark.parametrize("forkType", ["human-task", "receive-event"])
@pytest.mark.parametrize("target", ["a", "a2", "b", "j"])
def test_fork_timeout_edge_into_its_own_region_crosses(forkType: str, target: str) -> None:
    assert fork_timeout_problems(forkType, target) == [("CROSSING_PARALLEL_REGIONS", "f")]


@pytest.mark.parametrize("forkType", ["human-task", "receive-event"])
@pytest.mark.parametrize("target", ["after", "end", "expired", "f"])
def test_fork_timeout_edge_outside_its_region_is_accepted(forkType: str, target: str) -> None:
    assert fork_timeout_problems(forkType, target) == []


def test_analysis_results_are_immutable_and_unknown_joins_are_empty() -> None:
    analysis = analyze_parallel_regions(diamond())
    with pytest.raises(AttributeError):
        analysis.problems.append(ParallelProblem("FAKE", "x"))  # type: ignore[attr-defined]
    assert isinstance(analysis.incoming_edge_ids("j"), frozenset)
    assert analysis.incoming_edge_ids("nope") == frozenset()
