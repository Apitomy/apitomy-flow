"""Static parallel-region analysis (mirrors Java ``ParallelRegions``).

A fork is a node with at least two non-timeout outgoing edges that are all unconditional and non-default.
Each fork is paired with its synchronizing join, and closed-region rules are checked: every branch owns
exactly one distinct join arrival edge, no outside edge enters the region or its join, branches cannot
re-enter their fork before joining, and no branch reaches an end node first. Timeout edges
are never fork branches. Pure and side-effect free; shared by validation and (later) the engine.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from types import MappingProxyType

from .graph import WorkflowGraphIndex
from .model import NodeType, Workflow, WorkflowEdge


@dataclass(frozen=True, slots=True)
class ParallelProblem:
    """A structural parallel-region problem reported against a fork (or mixed) node."""

    code: str
    nodeId: str | None


@dataclass(frozen=True, slots=True)
class ParallelRegion:
    """A paired fork and join with the interior nodes of each fork branch.

    For a well-formed workflow the arms are disjoint, exclude the fork and join, and contain any nested region
    completely.
    """

    fork: str
    join: str
    arms: tuple[frozenset[str | None], ...]

    def arm_of(self, node_id: str | None) -> int | None:
        """The index of the arm containing ``node_id``, or ``None`` if it is not inside this region."""
        return next((i for i, arm in enumerate(self.arms) if node_id in arm), None)


@dataclass(frozen=True, slots=True)
class ParallelAnalysis:
    """Forks in declaration order, their joins, join arrival edges, and problems.

    ``arrival_edges`` maps each join to every incoming edge ID in declaration order; a join fires once all of
    them have arrived.
    """

    forks: tuple[str, ...]
    fork_to_join: MappingProxyType[str, str]
    joins: tuple[str, ...]
    arrival_edges: MappingProxyType[str, tuple[str, ...]]
    problems: tuple[ParallelProblem, ...]
    regions: tuple[ParallelRegion, ...] = ()

    def is_fork(self, node_id: str | None) -> bool:
        """Whether ``node_id`` is a fork."""
        return node_id in self.forks

    def is_join(self, node_id: str | None) -> bool:
        """Whether ``node_id`` is the synchronizing join of some fork."""
        return node_id in self.joins

    def join_for(self, fork_node_id: str | None) -> str | None:
        """The join paired with ``fork_node_id``, or ``None``."""
        return None if fork_node_id is None else self.fork_to_join.get(fork_node_id)

    def incoming_edge_ids(self, join_node_id: str | None) -> frozenset[str]:
        """The incoming edge IDs ``join_node_id`` must collect before it fires."""
        if join_node_id is None:
            return frozenset()
        return frozenset(self.arrival_edges.get(join_node_id, ()))

    def enclosing(self, node_id: str | None) -> list[ParallelRegion]:
        """The regions containing ``node_id`` strictly between fork and join, innermost first."""
        containing = [region for region in self.regions if region.arm_of(node_id) is not None]
        return sorted(containing, key=lambda region: sum(map(len, region.arms)))


def analyze_parallel_regions(workflow: Workflow) -> ParallelAnalysis:
    """Analyze ``workflow``'s parallel structure."""
    index = WorkflowGraphIndex(workflow)
    forks: list[str] = []
    problems: list[ParallelProblem] = []
    for node in workflow.nodes:
        if node is None:
            continue
        outgoing = _branches(index, node.id)
        if len(outgoing) < 2:
            continue
        forkShaped = [_unconditional(e) and not e.is_default for e in outgoing]
        if all(forkShaped):
            if node.id is not None and node.id not in forks:
                forks.append(node.id)
        elif any(forkShaped):
            problems.append(ParallelProblem("MIXED_FORK_EDGES", node.id))

    forkToJoin: dict[str, str] = {}
    joins: list[str] = []
    arrivals: dict[str, tuple[str, ...]] = {}
    regions: list[ParallelRegion] = []
    for forkId in forks:
        join = _find_join(index, forkId, problems)
        if join is None:
            continue
        regions.append(ParallelRegion(forkId, join, _validate_region(workflow, index, forkId, join, problems)))
        forkToJoin[forkId] = join
        if join not in joins:
            joins.append(join)
        arrivals[join] = tuple(dict.fromkeys(e.id for e in index.incoming(join) if e.id is not None))
    return ParallelAnalysis(
        tuple(forks),
        MappingProxyType(forkToJoin),
        tuple(joins),
        MappingProxyType(arrivals),
        tuple(problems),
        tuple(regions),
    )


def _unconditional(edge: WorkflowEdge) -> bool:
    return edge.condition is None or edge.condition.strip() == ""


def _branches(index: WorkflowGraphIndex, nodeId: str | None) -> list[WorkflowEdge]:
    return [e for e in index.outgoing(nodeId) if not e.is_timeout]


def _validate_region(
    workflow: Workflow, index: WorkflowGraphIndex, forkId: str, join: str, problems: list[ParallelProblem]
) -> tuple[frozenset[str | None], ...]:
    """Report structural problems and return the interior nodes of each fork branch, in branch order."""
    arms: list[frozenset[str | None]] = []
    regionNodes: set[str | None] = set()
    arrivalEdges: set[str | None] = set()
    unbalanced = crossing = reentry = False
    for branch in _branches(index, forkId):
        branchNodes: set[str | None] = set()
        branchArrivals: set[str | None] = set()
        queue: deque[WorkflowEdge] = deque([branch])
        while queue:
            edge = queue.popleft()
            target = edge.target
            if target == join:
                branchArrivals.add(edge.id)
            elif target == forkId:
                reentry = True
            elif target not in branchNodes:
                branchNodes.add(target)
                queue.extend(index.outgoing(target))
        unbalanced |= len(branchArrivals) != 1 or not branchArrivals.isdisjoint(arrivalEdges)
        crossing |= not branchNodes.isdisjoint(regionNodes)
        arrivalEdges |= branchArrivals
        regionNodes |= branchNodes
        arms.append(frozenset(branchNodes))
    for candidate in workflow.edges:
        if candidate is None:
            continue
        edge = candidate
        if edge.target == join and edge.id not in arrivalEdges:
            crossing = True
        # Only branch edges may enter the region: the fork's timeout edge would activate a single branch.
        isBranch = edge.source == forkId and not edge.is_timeout
        if edge.target in regionNodes and not isBranch and edge.source not in regionNodes:
            crossing = True
    if reentry:
        problems.append(ParallelProblem("PARALLEL_REGION_CYCLE", forkId))
    if unbalanced:
        problems.append(ParallelProblem("UNBALANCED_PARALLEL", forkId))
    if crossing:
        problems.append(ParallelProblem("CROSSING_PARALLEL_REGIONS", forkId))
    return tuple(arms)


def _is_end(index: WorkflowGraphIndex, nodeId: str | None) -> bool:
    node = index.node(nodeId)
    return node is not None and node.type is NodeType.END


def _find_join(index: WorkflowGraphIndex, forkId: str, problems: list[ParallelProblem]) -> str | None:
    branches = _branches(index, forkId)
    reachablePerBranch: list[dict[str, None]] = []
    anyBranchReachesEnd = False
    for branch in branches:
        reachable: dict[str, None] = {}
        queue: deque[str | None] = deque([branch.target])
        while queue:
            current = queue.popleft()
            # A later activation of this fork is outside the region; traversing it would fake a join.
            if current is None or current == forkId or current in reachable:
                continue
            reachable[current] = None
            if _is_end(index, current):
                anyBranchReachesEnd = True
            queue.extend(e.target for e in index.outgoing(current))
        reachablePerBranch.append(reachable)

    common = set(reachablePerBranch[0])
    for reachable in reachablePerBranch[1:]:
        common &= reachable.keys()
    if not common:
        problems.append(
            ParallelProblem("PARALLEL_BRANCH_REACHES_END" if anyBranchReachesEnd else "FORK_WITHOUT_JOIN", forkId)
        )
        return None
    # The earliest common node in the first branch's BFS order is the join.
    join = next(candidate for candidate in reachablePerBranch[0] if candidate in common)
    for branch in branches:
        if _reaches_end_before_join(index, branch.target, join):
            problems.append(ParallelProblem("PARALLEL_BRANCH_REACHES_END", forkId))
            return None
    return join


def _reaches_end_before_join(index: WorkflowGraphIndex, start: str | None, join: str) -> bool:
    visited: set[str | None] = set()
    queue: deque[str | None] = deque([start])
    while queue:
        current = queue.popleft()
        if current == join or current in visited:
            continue
        visited.add(current)
        if _is_end(index, current):
            return True
        queue.extend(e.target for e in index.outgoing(current))
    return False
