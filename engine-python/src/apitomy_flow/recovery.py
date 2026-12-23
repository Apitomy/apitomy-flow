"""Recovery policy: contextual error wrapping and validated error-handler decisions."""

from __future__ import annotations

from collections import deque
from collections.abc import Set
from dataclasses import dataclass

from .errors import WorkflowError, WorkflowErrorPhase, describe_exception
from .graph import WorkflowGraphIndex
from .model import NodeType, Workflow, WorkflowInstance, WorkflowNode
from .spi import DefaultErrorHandler, ErrorAction, ErrorResolution, NodeResult, WorkflowErrorHandler
from .topology import ParallelRegion, analyze_parallel_regions


@dataclass(frozen=True, slots=True)
class Recovery:
    """A validated recovery decision and the error it answers (possibly an ``ERROR_HANDLER`` failure)."""

    resolution: ErrorResolution
    error: WorkflowError

    @property
    def action(self) -> ErrorAction:
        """The validated recovery action."""
        action = self.resolution.action
        if action is None:
            raise ValueError("Recovery resolution has no action; resolutions must be validated before use")
        return action

    def awaits_external_delivery(self, node: WorkflowNode) -> bool:
        """Whether a RETRY parks ``node`` for redelivery instead of re-executing it locally."""
        return self.action is ErrorAction.RETRY and (
            node.type != NodeType.ACTION or self.error.phase is WorkflowErrorPhase.OUTPUT_MAPPING
        )


def contextual_error(phase: WorkflowErrorPhase, node: WorkflowNode, error: Exception) -> WorkflowError:
    """Wrap ``error`` for ``phase``; existing structured errors pass through except for execution phases."""
    if phase not in (WorkflowErrorPhase.EXECUTION, WorkflowErrorPhase.EXECUTOR_LOOKUP) and isinstance(
        error, WorkflowError
    ):
        return error
    message = str(error)
    return WorkflowError(phase, node.id, None, None, None, message if message else type(error).__name__, error)


def is_allowed_target(workflow: Workflow, node_id: str | None, target_id: str, occupied: Set[str | None]) -> bool:
    """Whether a branch failing at ``node_id`` may recover to ``target_id`` (mirrors Java ``RecoveryTargets``).

    A transition bypasses the edges that validation checked, so it must not re-enter an unfinished region or
    lead a branch to nodes that another branch can also reach. ``occupied`` holds the nodes of all other
    branches, including joins holding recorded arrivals. Only the definition and those nodes are used, never
    history or branch-id structure, so instances resumed from JSON behave the same.
    """
    if not occupied:
        return True  # no unfinished region
    index = WorkflowGraphIndex(workflow)
    analysis = analyze_parallel_regions(workflow)
    enclosing = analysis.enclosing(node_id)
    if not enclosing:
        # Moving forward cannot reach anything the branch could not already reach.
        if target_id in _reachable(index, node_id):
            return True
    elif enclosing[0].arm_of(target_id) == enclosing[0].arm_of(node_id):
        return True

    # The branch abandons every enclosing region, so none of their joins can fire without it. It must never
    # come back; every interior node leads to its join, so the fork and join cover the arms too.
    path = _reachable(index, target_id)
    for region in enclosing:
        if region.fork in path or region.join in path or region.arm_of(target_id) is not None:
            return False
    # Branches in sibling arms are now confined to those regions. Any other branch has left its region too:
    # the paths must stay apart, and a repeated join would reuse the ids of its earlier branches.
    for other in occupied:
        if any(_is_sibling(region, node_id, other) for region in enclosing):
            continue
        if any(analysis.is_join(n) for n in path) or not path.isdisjoint(_reachable(index, other)):
            return False
    return True


def _is_sibling(region: ParallelRegion, nodeId: str | None, other: str | None) -> bool:
    arm = region.arm_of(other)
    return other == region.join or (arm is not None and arm != region.arm_of(nodeId))


def _reachable(index: WorkflowGraphIndex, start: str | None) -> set[str | None]:
    """``start`` and everything reachable from it, without END nodes: entering one ends the instance."""
    visited: set[str | None] = set()
    queue: deque[str | None] = deque([start])
    while queue:
        current = queue.popleft()
        node = index.node(current)
        if current in visited or (node is not None and node.type is NodeType.END):
            continue
        visited.add(current)
        queue.extend(edge.target for edge in index.outgoing(current))
    return visited


class RecoveryPolicy:
    """Consults the error handler and validates its decision; never mutates workflow state."""

    def __init__(self, handler: WorkflowErrorHandler | None = None) -> None:
        """Create a policy around ``handler`` (default: fail every error)."""
        self._handler = handler if handler is not None else DefaultErrorHandler()

    def resolve(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        node: WorkflowNode,
        result: NodeResult | None,
        error: WorkflowError,
        occupied: Set[str | None] = frozenset(),
    ) -> Recovery:
        """Ask the handler once; invalid or raising handlers yield FAIL with an ``ERROR_HANDLER`` error.

        ``occupied`` holds the nodes of all other branches, see :func:`is_allowed_target`.
        """
        try:
            resolution = self._handler.handle_error(instance, node, result, error)
            self._validate(workflow, node, resolution, occupied)
            return Recovery(resolution, error)
        except Exception as handlerError:
            failure = WorkflowError(
                WorkflowErrorPhase.ERROR_HANDLER,
                node.id,
                error.edgeId,
                error.expression,
                error.field,
                "Error handler threw or returned an invalid resolution: "
                + describe_exception(handlerError)
                + "; original: "
                + error.diagnostic(),
                handlerError,
                error,
            )
            return Recovery(ErrorResolution.fail(), failure)

    @staticmethod
    def _validate(workflow: Workflow, node: WorkflowNode, resolution: object, occupied: Set[str | None]) -> None:
        if not isinstance(resolution, ErrorResolution) or not isinstance(resolution.action, ErrorAction):
            raise ValueError("Error resolution and action must not be null")
        targetId = resolution.targetNodeId
        if resolution.action is ErrorAction.TRANSITION:
            if not isinstance(targetId, str) or targetId.strip() == "":
                raise ValueError("Error handler TRANSITION target must not be null or blank")
            target = next((n for n in workflow.nodes if n is not None and n.id == targetId), None)
            if target is None:
                raise ValueError(f"Error handler TRANSITION target not found: {targetId}")
            if target.type == NodeType.START:
                raise ValueError("Cannot transition to node type: START")
            if not is_allowed_target(workflow, node.id, targetId, occupied):
                raise ValueError(
                    f"Error handler TRANSITION target conflicts with an unfinished parallel region: {targetId}"
                )
        elif targetId is not None:
            raise ValueError("Only TRANSITION accepts targetNodeId")
