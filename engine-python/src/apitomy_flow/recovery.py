"""Recovery policy: contextual error wrapping and validated error-handler decisions."""

from __future__ import annotations

from dataclasses import dataclass

from .errors import WorkflowError, WorkflowErrorPhase, describe_exception
from .model import NodeType, Workflow, WorkflowInstance, WorkflowNode
from .spi import DefaultErrorHandler, ErrorAction, ErrorResolution, NodeResult, WorkflowErrorHandler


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
    ) -> Recovery:
        """Ask the handler once; invalid or raising handlers yield FAIL with an ``ERROR_HANDLER`` error."""
        try:
            resolution = self._handler.handle_error(instance, node, result, error)
            self._validate(workflow, resolution)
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
    def _validate(workflow: Workflow, resolution: object) -> None:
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
        elif targetId is not None:
            raise ValueError("Only TRANSITION accepts targetNodeId")
