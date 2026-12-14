"""Immutable adjacency index over one workflow definition (mirrors Java ``WorkflowGraphIndex``).

The index is built from, and bound to, the exact workflow object passed in; it is never cached by workflow
ID or version, so two definitions sharing an identity cannot observe each other's topology.
"""

from __future__ import annotations

from types import MappingProxyType

from .model import NodeType, Workflow, WorkflowEdge, WorkflowNode

_EMPTY: tuple[WorkflowEdge, ...] = ()


class WorkflowGraphIndex:
    """Node lookup plus priority-ordered outgoing and declaration-ordered incoming edges.

    Outgoing edges are sorted by ascending ``priority`` with ties kept in declaration order (stable sort).
    Duplicate node IDs resolve to the first declaration; ``None`` entries are skipped so malformed
    definitions remain indexable for diagnostics.
    """

    __slots__ = ("_incoming", "_nodes", "_outgoing", "start")

    start: WorkflowNode | None
    _nodes: MappingProxyType[str | None, WorkflowNode]
    _outgoing: MappingProxyType[str | None, tuple[WorkflowEdge, ...]]
    _incoming: MappingProxyType[str | None, tuple[WorkflowEdge, ...]]

    def __init__(self, workflow: Workflow) -> None:
        """Index ``workflow``."""
        nodes: dict[str | None, WorkflowNode] = {}
        firstStart: WorkflowNode | None = None
        for node in workflow.nodes:
            if node is None:
                continue
            nodes.setdefault(node.id, node)
            if firstStart is None and node.type is NodeType.START:
                firstStart = node
        outgoing: dict[str | None, list[WorkflowEdge]] = {}
        incoming: dict[str | None, list[WorkflowEdge]] = {}
        for edge in workflow.edges:
            if edge is None:
                continue
            if edge.source is not None:
                outgoing.setdefault(edge.source, []).append(edge)
            if edge.target is not None:
                incoming.setdefault(edge.target, []).append(edge)
        object.__setattr__(self, "_nodes", MappingProxyType(nodes))
        object.__setattr__(
            self,
            "_outgoing",
            MappingProxyType({k: tuple(sorted(v, key=lambda e: e.priority)) for k, v in outgoing.items()}),
        )
        object.__setattr__(self, "_incoming", MappingProxyType({k: tuple(v) for k, v in incoming.items()}))
        object.__setattr__(self, "start", firstStart)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def node(self, node_id: str | None) -> WorkflowNode | None:
        """Return the first node declared with ``node_id``, or ``None``."""
        return self._nodes.get(node_id)

    def outgoing(self, node_id: str | None) -> tuple[WorkflowEdge, ...]:
        """Return edges leaving ``node_id`` in priority order (declaration order on ties)."""
        return self._outgoing.get(node_id, _EMPTY)

    def incoming(self, node_id: str | None) -> tuple[WorkflowEdge, ...]:
        """Return edges entering ``node_id`` in declaration order."""
        return self._incoming.get(node_id, _EMPTY)
