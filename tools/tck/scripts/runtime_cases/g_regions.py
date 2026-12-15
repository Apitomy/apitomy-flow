"""Parallel region classification cases migrated from ParallelRegionsTest (Java) and parallelRegions.test.ts.

Observed through the ``topology`` command: forks with their join, joins, the join's incoming edges (in edge
order) and analyzer problems. Unmodifiable-collection and fresh-set assertions are native object mechanics.
"""
from lib import *

J = "engine-java/src/test/java/io/apitomy/flow/engine/ParallelRegionsTest.java#ParallelRegionsTest."
U = "ui/src/simulation/parallelRegions.test.ts#analyzeParallelRegions > "
PAR = ["parallel-v1"]


def n(nodeId, type_, **config):
    return {"id": nodeId, "name": nodeId, "type": type_, "config": config, "position": POS}


def e(edgeId, source, target, condition=None, priority=0, isDefault=False):
    out = {"id": edgeId, "source": source, "target": target, "priority": priority, "isDefault": isDefault}
    if condition is not None:
        out["condition"] = condition
    return out


def act(nodeId):
    return n(nodeId, "action", actionType="t")


def topo(slug, workflow, assertions, sources, description=None):
    return case(f"topology.regions.{slug}", PAR, [{"id": "analyze", "op": "topology", "workflow": workflow}],
                assertions, description=description, provenance=sources)


def cases():
    cs = []
    diamond = wf([start(), act("a1"), act("a2"), act("j"), end()],
                 [e("e1", "start", "a1"), e("e2", "start", "a2"), e("e3", "a1", "j"), e("e4", "a2", "j"),
                  e("e5", "j", "end")])
    cs.append(topo("diamond-fork-and-join", diamond,
                   [eq("analyze", "/topology/forks", [{"nodeId": "start", "joinNodeId": "j"}]),
                    eq("analyze", "/topology/joins", ["j"]),
                    eq("analyze", "/topology/joinArrivals", {"j": ["e3", "e4"]}),
                    eq("analyze", "/topology/problems", [])],
                   [J + "classifiesForkAndJoin", J + "joinIncomingEdgesAreAllIncoming"]))
    waitFork = wf([start(), n("f", "wait"), act("a"), act("b"), n("j", "wait"), end()],
                  [e("s", "start", "f"), e("fa", "f", "a"), e("fb", "f", "b"), e("aj", "a", "j"), e("bj", "b", "j"),
                   e("je", "j", "end")])
    cs.append(topo("wait-fork-and-join", waitFork,
                   [eq("analyze", "/topology/forks", [{"nodeId": "f", "joinNodeId": "j"}]),
                    eq("analyze", "/topology/joins", ["j"]),
                    eq("analyze", "/topology/joinArrivals", {"j": ["aj", "bj"]}),
                    eq("analyze", "/topology/problems", [])],
                   [U + "classifies a fork and its matching join", U + "reports every incoming edge of the join"]))
    cs.append(topo("exclusive-choice-with-actions-is-not-a-fork",
                   wf([start(), act("a"), act("b"), end()],
                      [e("e1", "start", "a", "context.x == 1", 1), e("e2", "start", "b", priority=2147483647, isDefault=True),
                       e("e3", "a", "end"), e("e4", "b", "end")]),
                   [eq("analyze", "/topology/forks", []), eq("analyze", "/topology/problems", [])],
                   [J + "exclusiveChoiceIsNotAFork"]))
    cs.append(topo("exclusive-choice-to-ends-is-not-a-fork",
                   wf([start(), end("a"), end("b")],
                      [e("ea", "start", "a", "context.x == 1"), e("eb", "start", "b", isDefault=True)]),
                   [eq("analyze", "/topology/forks", []), eq("analyze", "/topology/problems", [])],
                   [U + "does not treat an exclusive choice as a fork"]))
    cs.append(topo("mixed-fork-edges-with-actions",
                   wf([start(), act("a"), act("b"), end()],
                      [e("e1", "start", "a"), e("e2", "start", "b", "context.x == 1", 1), e("e3", "a", "end"),
                       e("e4", "b", "end")]),
                   [eq("analyze", "/topology/forks", []),
                    eq("analyze", "/topology/problems", [{"code": "MIXED_FORK_EDGES", "nodeId": "start"}])],
                   [J + "mixedForkEdgesReported"]))
    cs.append(topo("mixed-fork-edges-to-ends",
                   wf([start(), end("a"), end("b")], [e("ea", "start", "a"), e("eb", "start", "b", "context.x == 1")]),
                   [eq("analyze", "/topology/forks", []),
                    eq("analyze", "/topology/problems", [{"code": "MIXED_FORK_EDGES", "nodeId": "start"}])],
                   [U + "reports MIXED_FORK_EDGES when unconditional and conditional edges are mixed"]))
    cs.append(topo("branches-to-separate-ends",
                   wf([start(), act("a1"), act("a2"), end("end1"), end("end2")],
                      [e("e1", "start", "a1"), e("e2", "start", "a2"), e("e3", "a1", "end1"), e("e4", "a2", "end2")]),
                   [eq("analyze", "/topology/problems", [{"code": "PARALLEL_BRANCH_REACHES_END", "nodeId": "start"}])],
                   [J + "forkWithoutJoinReported",
                    U + "reports FORK_WITHOUT_JOIN when branches never re-converge"]))
    cs.append(topo("branch-reaches-end-before-join",
                   wf([start(), act("a"), act("b"), n("j", "wait"), end("end1"), end("end2")],
                      [e("fa", "start", "a"), e("fb", "start", "b"), e("aj", "a", "j"), e("be", "b", "end2"),
                       e("je", "j", "end1")]),
                   [eq("analyze", "/topology/problems", [{"code": "PARALLEL_BRANCH_REACHES_END", "nodeId": "start"}])],
                   [U + "reports PARALLEL_BRANCH_REACHES_END when a branch reaches END without re-converging"]))
    cs.append(topo("reverse-priority-fork-finds-its-join",
                   wf([start(), n("fork", "wait"), act("a"), act("b"), n("join", "wait"), end()],
                      [e("s", "start", "fork"), e("fb", "fork", "b", priority=1), e("fa", "fork", "a", priority=0),
                       e("aj", "a", "join"), e("bj", "b", "join"), e("je", "join", "end")]),
                   [eq("analyze", "/topology/forks", [{"nodeId": "fork", "joinNodeId": "join"}]),
                    eq("analyze", "/topology/joinArrivals", {"join": ["aj", "bj"]}),
                    eq("analyze", "/topology/problems", [])],
                   [U + "finds correct join when fork edges are declared in reverse priority order"]))
    return cs
