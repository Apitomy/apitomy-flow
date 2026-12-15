"""Deterministic generated topology/resume cases (task 19).

Small series-parallel graphs (human-task nodes, nested fork/join pairs, at most ~14 nodes) are generated from a
fixed seed and materialized as concrete JSON cases before any adapter runs, so every engine receives identical
input. Each case completes the parked nodes in a seeded order. Expected results are not recorded from an
implementation: they come from the structural model below (a fork enters every child branch; a join fires once,
after its last arrival), which fixes the number of parked branches after every completion, that every node is
visited exactly once, and that the instance completes with no branches or pending arrivals. A serialization
round trip after the first completion must leave the parked branches unchanged.

Seeds that ever expose a failure are kept in REGRESSION_SEEDS (with the minimized case they produced) so they
stay in the corpus; none have failed so far.
"""
import random

from lib import *

SEED = 20261214
COUNT = 12
REGRESSION_SEEDS: list[int] = []
REQUIRES = ["routing-pending-v1", "parallel-v1"]


class Graph:
    def __init__(self):
        self.nodes = []
        self.edges = []

    def task(self, label):
        nodeId = f"n{len(self.nodes)}"
        self.nodes.append({"id": nodeId, "name": label, "type": "human-task", "config": {"description": label},
                           "position": POS})
        return nodeId

    def link(self, source, target):
        priority = sum(1 for e in self.edges if e["source"] == source)
        self.edges.append({"id": f"{source}-{target}", "source": source, "target": target, "priority": priority,
                           "isDefault": False})


def block(graph, rng, depth):
    """Add a series-parallel block; return its (entry, exit) node IDs."""
    roll = rng.random()
    if depth >= 2 or roll < 0.35:
        node = graph.task("task")
        return node, node
    if roll < 0.55:
        first = block(graph, rng, depth + 1)
        second = block(graph, rng, depth + 1)
        graph.link(first[1], second[0])
        return first[0], second[1]
    fork = graph.task("fork")
    children = [block(graph, rng, depth + 1) for _ in range(rng.choice([2, 2, 3]))]
    join = graph.task("join")
    for entry, exit_ in children:
        graph.link(fork, entry)
        graph.link(exit_, join)
    return fork, join


def generate(rng):
    graph = Graph()
    graph.nodes.append({"id": "start", "name": "Start", "type": "start", "config": {}, "position": POS})
    entry, exit_ = block(graph, rng, 0)
    if not any(node["name"] == "fork" for node in graph.nodes):  # every generated graph has parallelism
        graph.nodes[1:] = []
        graph.edges.clear()
        fork = graph.task("fork")
        a, b = graph.task("task"), graph.task("task")
        join = graph.task("join")
        for child in (a, b):
            graph.link(fork, child)
            graph.link(child, join)
        entry, exit_ = fork, join
    graph.nodes.append({"id": "end", "name": "End", "type": "end", "config": {}, "position": POS})
    graph.link("start", entry)
    graph.link(exit_, "end")
    return graph


def plan(graph, rng):
    """Structural model: completion order and the parked-branch count after each completion."""
    outgoing = {}
    indegree = {}
    for e in graph.edges:
        outgoing.setdefault(e["source"], []).append(e["target"])
        indegree[e["target"]] = indegree.get(e["target"], 0) + 1
    arrivals = {}
    parked = []

    def enter(node):
        if node == "end":
            return
        if indegree.get(node, 0) > 1:
            arrivals[node] = arrivals.get(node, 0) + 1
            if arrivals[node] < indegree[node]:
                return
            del arrivals[node]
        parked.append(node)

    for target in outgoing["start"]:
        enter(target)
    steps = [len(parked)]
    order = []
    while parked:
        node = rng.choice(sorted(parked))
        parked.remove(node)
        order.append(node)
        for target in outgoing.get(node, []):
            enter(target)
        steps.append(len(parked))
    assert not arrivals
    return order, steps


def cases():
    out = []
    rng = random.Random(SEED)
    seeds = [rng.randrange(1 << 30) for _ in range(COUNT)] + REGRESSION_SEEDS
    for index, seed in enumerate(seeds):
        local = random.Random(seed)
        graph = generate(local)
        order, steps = plan(graph, local)
        workflow = {"id": f"generated-{seed}", "name": "Generated", "nodes": graph.nodes, "edges": graph.edges}
        program = [cmd_start(workflow, {})] + [cmd_complete(f"c{i}", node, "completed", {}) for i, node in enumerate(order)]
        # Serializing between completions must not change the outcome (metamorphic resume check).
        program.insert(2, {"id": "persist", "op": "roundTrip"})
        assertions = [status("start", "waiting"), length("start", "/state/activeBranches", steps[0]),
                      status("persist", "waiting"), length("persist", "/state/activeBranches", steps[1])]
        for i, remaining in enumerate(steps[1:]):
            cid = f"c{i}"
            if remaining:
                assertions += [status(cid, "waiting"), length(cid, "/state/activeBranches", remaining)]
        last = f"c{len(order) - 1}"
        assertions += [status(last, "completed"), eq(last, "/state/activeBranches", []),
                       eq(last, "/state/joinArrivals", {}), length(last, "/state/history", len(graph.nodes))]
        out.append(case(f"parallel.generated.seed-{seed}", REQUIRES, program, assertions,
                        description=f"Generated series-parallel graph (seed {seed}, {len(graph.nodes)} nodes) "
                                    "completed in a seeded order; expectations from the structural fork/join model.",
                        provenance=[f"conformance/tck/v1 generator g_generated.py seed {SEED} index {index}"]))
    return out
