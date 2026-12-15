"""Host extension contracts: node executors, executor providers, results, and error handlers.

Constructors here are deliberately permissive where Java is permissive (for example a ``None`` status or
action); malformed values are diagnosed at engine boundaries as structured :class:`WorkflowError` values.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .errors import WorkflowError
from .model import Workflow, WorkflowEdge, WorkflowInstance, WorkflowNode
from .snapshots import OwnedMap, freeze, freeze_map


class NodeResultStatus(Enum):
    """Outcome reported by a node executor or an external completion."""

    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PENDING = "PENDING"


class ErrorAction(Enum):
    """Recovery action chosen by a :class:`WorkflowErrorHandler`."""

    FAIL = "FAIL"
    RETRY = "RETRY"
    TRANSITION = "TRANSITION"


def _snapshot(value: object) -> Any:
    """Snapshot mappings as owned maps; other (malformed) values are retained for boundary diagnosis."""
    return freeze_map(value) if isinstance(value, Mapping) else freeze(value)


@dataclass(frozen=True, slots=True, init=False)
class NodeResult:
    """A node outcome; ``output`` is an owned snapshot. ``None`` values are accepted and diagnosed later."""

    status: NodeResultStatus | None
    output: OwnedMap | None

    def __init__(self, status: NodeResultStatus | None, output: Mapping[str, object] | None = None) -> None:
        """Create a result, snapshotting ``output``."""
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "output", _snapshot(output))


@dataclass(frozen=True, slots=True)
class ErrorResolution:
    """A handler's recovery decision; validated by the recovery policy, not by this constructor."""

    action: ErrorAction | None
    targetNodeId: str | None = None

    @classmethod
    def fail(cls) -> ErrorResolution:
        """Fail the workflow."""
        return cls(ErrorAction.FAIL)

    @classmethod
    def retry(cls) -> ErrorResolution:
        """Retry the failed node (or wait for redelivery for non-action nodes)."""
        return cls(ErrorAction.RETRY)

    @classmethod
    def transition_to(cls, nodeId: str) -> ErrorResolution:
        """Transition to ``nodeId``.

        Raises:
            TypeError: if ``nodeId`` is ``None``.
        """
        if nodeId is None:
            raise TypeError("targetNodeId must not be None")
        return cls(ErrorAction.TRANSITION, nodeId)


@dataclass(frozen=True, slots=True, init=False)
class NodeExecutionContext:
    """Everything an executor sees for one execution; ``inputs`` is an owned snapshot."""

    workflow: Workflow
    instance: WorkflowInstance
    node: WorkflowNode
    inputs: OwnedMap

    def __init__(
        self, workflow: Workflow, instance: WorkflowInstance, node: WorkflowNode, inputs: Mapping[str, object] | None
    ) -> None:
        """Create a context, snapshotting ``inputs`` (``None`` becomes empty)."""
        object.__setattr__(self, "workflow", workflow)
        object.__setattr__(self, "instance", instance)
        object.__setattr__(self, "node", node)
        object.__setattr__(self, "inputs", freeze_map(inputs if inputs is not None else {}))

    @property
    def node_config(self) -> OwnedMap:
        """The node's raw configuration snapshot."""
        return self.node.config


class NodeExecutor:
    """Executes ACTION nodes of one action type. Subclasses override both methods."""

    def action_type(self) -> str:
        """Return the action type this executor handles."""
        raise NotImplementedError

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        """Execute the node and return its result."""
        raise NotImplementedError


class ExecutorProvider:
    """Looks up executors by action type. Hosts may subclass and override :meth:`get_executor`."""

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        """Return the executor for ``action_type`` or ``None``."""
        raise NotImplementedError

    @staticmethod
    def from_list(executors: Sequence[NodeExecutor]) -> ExecutorProvider:
        """Snapshot ``executors`` into a provider keyed by each executor's action type.

        Raises:
            TypeError: if ``executors`` or any executor is ``None``.
            ValueError: if an action type is ``None``/blank or duplicated.
            Exception: whatever an executor's ``action_type()`` raises propagates unchanged.
        """
        if executors is None:
            raise TypeError("executors must not be None")
        registry: dict[str, NodeExecutor] = {}
        for executor in list(executors):
            if executor is None:
                raise TypeError("executor must not be None")
            actionType = executor.action_type()
            if not isinstance(actionType, str) or actionType.strip() == "":
                raise ValueError("Executor actionType must not be null or blank")
            if actionType in registry:
                raise ValueError(f"Duplicate executor actionType: {actionType}")
            registry[actionType] = executor
        return _RegistryProvider(registry.get)


class _RegistryProvider(ExecutorProvider):
    __slots__ = ("_lookup",)

    def __init__(self, lookup: Callable[[str], NodeExecutor | None]) -> None:
        self._lookup = lookup

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        return self._lookup(action_type)


class WorkflowErrorHandler:
    """Decides how to recover from a structured runtime failure; the default fails the workflow."""

    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        """Return the recovery decision for ``error`` raised while processing ``node``."""
        return ErrorResolution.fail()


class DefaultErrorHandler(WorkflowErrorHandler):
    """Error handler that always fails the workflow."""


class WorkflowEventListener:
    """Lifecycle observer; every method is a no-op by default. Exceptions raised here are logged and ignored.

    Callbacks are observations, not transaction boundaries: each receives the snapshot current at the event.
    """

    def on_workflow_started(self, instance: WorkflowInstance) -> None:
        """Called once a new instance is created, before the start node is entered."""

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        """Called after a node visit is recorded in history."""

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        """Called after a node's result is recorded and merged into the context."""

    def on_edge_followed(self, instance: WorkflowInstance, edge: WorkflowEdge) -> None:
        """Called when a branch follows ``edge``, before its target is entered."""

    def on_workflow_completed(self, instance: WorkflowInstance) -> None:
        """Called when an END node completes the instance."""

    def on_workflow_failed(self, instance: WorkflowInstance, error: Exception | None) -> None:
        """Called when the instance fails; ``error`` is the structured cause when one exists."""

    def on_workflow_cancelled(self, instance: WorkflowInstance) -> None:
        """Called when a nonterminal instance is cancelled."""
