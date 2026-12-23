"""Immutable workflow and instance models mirroring the Java ``io.apitomy.flow.model`` records.

Constructors take ownership snapshots of JSON payloads (see :mod:`apitomy_flow.snapshots`), so later
caller mutation cannot change a model. Legacy null node/edge collections, node configuration, active
branches, and join arrivals normalize to empty values; context, history, and history output keep ``None``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from .snapshots import OwnedList, OwnedMap, freeze, freeze_map
from .temporal import Instant

if TYPE_CHECKING:
    from .config import NodeConfig


class NodeType(Enum):
    """Workflow node types with their wire values."""

    START = "start"
    END = "end"
    ACTION = "action"
    HUMAN_TASK = "human-task"
    RECEIVE_EVENT = "receive-event"
    WAIT = "wait"


class InstanceStatus(Enum):
    """Workflow instance statuses with their wire values."""

    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _set(target: object, name: str, value: object) -> None:
    object.__setattr__(target, name, value)


@dataclass(frozen=True, slots=True)
class Position:
    """Canvas position of a node."""

    x: float = 0.0
    y: float = 0.0


@dataclass(frozen=True, slots=True)
class WorkflowNode:
    """A workflow node; ``config`` is an owned snapshot (``None`` becomes empty)."""

    id: str | None
    type: NodeType | None
    name: str | None
    config: OwnedMap
    position: Position | None

    def __init__(
        self,
        id: str | None,
        type: NodeType | None,
        name: str | None,
        config: Mapping[str, Any] | None,
        position: Position | None,
    ) -> None:
        """Create a node, snapshotting ``config``."""
        _set(self, "id", id)
        _set(self, "type", type)
        _set(self, "name", name)
        _set(self, "config", freeze_map(config if config is not None else {}))
        _set(self, "position", position)

    def typed_config(self) -> NodeConfig:
        """Return the typed configuration view for this node."""
        from .config import config_for

        return config_for(self)


@dataclass(frozen=True, slots=True)
class WorkflowEdge:
    """A directed edge between two nodes."""

    id: str | None
    source: str | None
    target: str | None
    condition: str | None
    priority: int = 0
    is_default: bool = False
    label: str | None = None
    is_timeout: bool = False


@dataclass(frozen=True, slots=True)
class Workflow:
    """A workflow definition; ``None`` node/edge collections normalize to empty tuples."""

    id: str | None
    name: str | None
    description: str | None
    version: int | None
    nodes: tuple[WorkflowNode | None, ...]
    edges: tuple[WorkflowEdge | None, ...]

    def __init__(
        self,
        id: str | None,
        name: str | None,
        description: str | None,
        version: int | None,
        nodes: Iterable[WorkflowNode | None] | None,
        edges: Iterable[WorkflowEdge | None] | None,
    ) -> None:
        """Create a workflow, copying the node and edge collections."""
        _set(self, "id", id)
        _set(self, "name", name)
        _set(self, "description", description)
        _set(self, "version", version)
        _set(self, "nodes", tuple(nodes) if nodes is not None else ())
        _set(self, "edges", tuple(edges) if edges is not None else ())


@dataclass(frozen=True, slots=True)
class ActiveBranch:
    """A runnable branch cursor."""

    branch_id: str | None
    node_id: str | None


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """A record of a node visit; ``output`` and ``input`` are owned snapshots (``None`` retained)."""

    node_id: str | None
    node_name: str | None
    edge_id: str | None
    edge_condition: str | None
    entered_on: Instant | None
    completed_on: Instant | None
    output: OwnedMap | None
    branch_id: str | None
    input: OwnedMap | None
    title: str | None
    body: str | None
    assignees: tuple[str, ...] | None

    def __init__(
        self,
        node_id: str | None,
        node_name: str | None,
        edge_id: str | None,
        edge_condition: str | None,
        entered_on: Instant | None,
        completed_on: Instant | None,
        output: Mapping[str, Any] | None,
        branch_id: str | None = None,
        input: Mapping[str, Any] | None = None,
        title: str | None = None,
        body: str | None = None,
        assignees: Iterable[str] | None = None,
    ) -> None:
        """Create a history entry, snapshotting ``output``, ``input`` and ``assignees``."""
        _set(self, "node_id", node_id)
        _set(self, "node_name", node_name)
        _set(self, "edge_id", edge_id)
        _set(self, "edge_condition", edge_condition)
        _set(self, "entered_on", entered_on)
        _set(self, "completed_on", completed_on)
        _set(self, "output", freeze_map(output))
        _set(self, "branch_id", branch_id)
        _set(self, "input", freeze_map(input))
        _set(self, "title", title)
        _set(self, "body", body)
        _set(self, "assignees", None if assignees is None else tuple(assignees))


@dataclass(frozen=True, slots=True)
class WorkflowInstance:
    """A workflow run snapshot.

    ``context`` and ``history`` keep ``None`` when supplied as ``None``; ``active_branches`` and
    ``join_arrivals`` normalize ``None`` to empty values.
    """

    id: str | None
    workflow_id: str | None
    current_node_id: str | None
    status: InstanceStatus | None
    context: OwnedMap | None
    history: tuple[HistoryEntry, ...] | None
    active_branches: tuple[ActiveBranch, ...]
    join_arrivals: OwnedMap
    failure_reason: str | None
    created_on: Instant | None
    updated_on: Instant | None

    def __init__(
        self,
        id: str | None,
        workflow_id: str | None,
        current_node_id: str | None,
        status: InstanceStatus | None,
        context: Mapping[str, Any] | None,
        history: Iterable[HistoryEntry] | None,
        active_branches: Iterable[ActiveBranch] | None,
        join_arrivals: Mapping[str, Iterable[str]] | None,
        failure_reason: str | None,
        created_on: Instant | None,
        updated_on: Instant | None,
    ) -> None:
        """Create an instance, snapshotting payloads and copying collections."""
        _set(self, "id", id)
        _set(self, "workflow_id", workflow_id)
        _set(self, "current_node_id", current_node_id)
        _set(self, "status", status)
        _set(self, "context", freeze_map(context))
        _set(self, "history", tuple(history) if history is not None else None)
        _set(self, "active_branches", tuple(active_branches) if active_branches is not None else ())
        arrivals = freeze(
            {}
            if join_arrivals is None
            else {key: value if isinstance(value, OwnedList) else list(value) for key, value in join_arrivals.items()}
        )
        assert isinstance(arrivals, OwnedMap)
        _set(self, "join_arrivals", arrivals)
        _set(self, "failure_reason", failure_reason)
        _set(self, "created_on", created_on)
        _set(self, "updated_on", updated_on)
