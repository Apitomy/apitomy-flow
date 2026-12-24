"""Public synchronous workflow engine lifecycle API (start, complete, cancel).

The engine is stateless: it owns only its registrations (executor provider, listeners, recovery policy,
clock). Every call returns a new :class:`WorkflowInstance`; supplied instances are never modified. Persist
returned instances and coordinate concurrent deliveries in the host.
"""

from __future__ import annotations

import uuid
from collections import deque
from collections.abc import Callable, Mapping, Sequence

from .config import ActionConfig, HumanTaskConfig, ReceiveEventConfig, StartConfig, WaitConfig
from .driver import BranchWork, Driver, WorkKind, complete_history_entry, is_branch_open, merge_context, updated
from .errors import WorkflowError, WorkflowErrorPhase, WorkflowStateError, WorkflowValidationError
from .events import event_key, matches, receive_event_config
from .expressions import resolve_expression as _resolve_expression
from .graph import WorkflowGraphIndex
from .info import (
    ActionInfo,
    HumanTaskInfo,
    NodeInfo,
    ReceiveEventInfo,
    WaitInfo,
    action_info,
    human_task_info,
    receive_event_info,
    wait_info,
)
from .model import ActiveBranch, HistoryEntry, InstanceStatus, NodeType, Workflow, WorkflowInstance, WorkflowNode
from .recovery import Recovery, RecoveryPolicy, contextual_error
from .snapshots import require_finite
from .spi import (
    ErrorAction,
    ExecutorProvider,
    NodeResult,
    NodeResultStatus,
    WorkflowErrorHandler,
    WorkflowEventListener,
)
from .temporal import Instant, system_instant
from .validation import has_errors, validate_workflow
from .values import merge_output, recorded_inputs, resolve_inputs, validate_outputs, validate_result

_TERMINAL = (InstanceStatus.COMPLETED, InstanceStatus.FAILED, InstanceStatus.CANCELLED)


class WorkflowEngine:
    """Stateless, synchronous workflow driver (Python port of Java ``WorkflowEngine``)."""

    __slots__ = ("_driver",)

    def __init__(
        self,
        executor_provider: ExecutorProvider | None = None,
        listeners: Sequence[WorkflowEventListener] | None = None,
        error_handler: WorkflowErrorHandler | None = None,
        *,
        clock: Callable[[], Instant] = system_instant,
    ) -> None:
        """Create an engine with owned registrations.

        ``None`` provider means no executors; ``None`` listeners means none (otherwise copied in order, with
        ``None`` entries rejected); ``None`` handler fails every error.

        Raises:
            TypeError: if a listener entry is ``None``.
        """
        registered = tuple(listeners) if listeners is not None else ()
        if any(listener is None for listener in registered):
            raise TypeError("listener must not be None")
        self._driver = Driver(executor_provider, registered, RecoveryPolicy(error_handler), clock)

    def __setattr__(self, name: str, value: object) -> None:
        if hasattr(self, "_driver"):
            raise AttributeError("WorkflowEngine is immutable")
        object.__setattr__(self, name, value)

    def start_workflow(
        self,
        workflow: Workflow,
        initial_context: Mapping[str, object] | None = None,
        instance_id: str | None = None,
    ) -> WorkflowInstance:
        """Validate ``workflow`` and advance a new instance to quiescence.

        Start-input defaults are not applied (Java parity). ``None`` ``instance_id`` generates a UUID.

        Raises:
            WorkflowValidationError: if validation reports error-severity problems.
            ValueError: if a required start input is missing or null, or the context holds a non-finite number.
        """
        context: Mapping[str, object] = initial_context if initial_context is not None else {}
        problems = validate_workflow(workflow)
        if has_errors(problems):
            raise WorkflowValidationError(problems)
        startNode = WorkflowGraphIndex(workflow).start
        if startNode is None:
            raise WorkflowStateError("No start node found")
        _validate_start_inputs(startNode, context)

        driver = self._driver
        now = driver.now()
        instance = WorkflowInstance(
            instance_id if instance_id is not None else str(uuid.uuid4()),
            workflow.id,
            startNode.id,
            InstanceStatus.RUNNING,
            context,
            (),
            (ActiveBranch("root", startNode.id),),
            {},
            None,
            now,
            now,
        )
        require_finite(instance.context, "context")
        started = instance
        driver.fire(lambda listener: listener.on_workflow_started(started))
        driver.fire(lambda listener: listener.on_node_entered(started, startNode))
        # From the checked snapshot: a listener may have changed the caller's mapping.
        inputs = recorded_inputs(startNode, instance.context or {})
        entry = HistoryEntry(startNode.id, startNode.name, None, None, now, now, {}, "root", inputs)
        instance = updated(instance, history=(entry,))
        return driver.advance(workflow, instance)

    def complete_node(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        node_id: str,
        result: NodeResult | None,
    ) -> WorkflowInstance:
        """Complete (or, for PENDING, repark) the parked branch at ``node_id`` and advance that branch only.

        ``None``/malformed results enter recovery; PENDING output may be partial.

        Raises:
            WorkflowStateError: if the instance is not WAITING or no branch is parked at ``node_id``.
        """
        _require_waiting(instance)
        branch = next((b for b in instance.active_branches if b.node_id == node_id), None)
        if branch is None:
            raise WorkflowStateError(f"No parked branch at node: {node_id}")
        node = WorkflowGraphIndex(workflow).node(node_id)
        if node is None:
            raise WorkflowStateError(f"Node not found: {node_id}")
        driver = self._driver

        resultError = validate_result(node, result)
        if resultError is not None:
            return self._failed_completion(workflow, instance, branch.branch_id, node, result, resultError)
        assert result is not None
        if result.status is NodeResultStatus.PENDING:
            reparked = instance
            if result.output:
                try:
                    reparked = merge_context(reparked, merge_output(instance, node, result.output))
                except Exception as error:
                    return self._failed_completion(
                        workflow,
                        instance,
                        branch.branch_id,
                        node,
                        result,
                        contextual_error(WorkflowErrorPhase.OUTPUT_MAPPING, node, error),
                    )
            return updated(reparked, status=InstanceStatus.WAITING, updated_on=driver.now())

        outputError = validate_outputs(node, result.output) if node.type is NodeType.ACTION else None
        if outputError is not None:
            return self._failed_completion(workflow, instance, branch.branch_id, node, result, outputError)
        try:
            output = merge_output(instance, node, result.output)
        except Exception as error:
            return self._failed_completion(
                workflow,
                instance,
                branch.branch_id,
                node,
                result,
                contextual_error(WorkflowErrorPhase.OUTPUT_MAPPING, node, error),
            )
        progressed = complete_history_entry(instance, branch.branch_id, node_id, driver.now(), output)
        progressed = updated(merge_context(progressed, output), status=InstanceStatus.RUNNING, updated_on=driver.now())
        completed = progressed
        driver.fire(lambda listener: listener.on_node_completed(completed, node, result))
        return driver.advance_branches(workflow, progressed, deque([BranchWork(branch, WorkKind.CONTINUE)]))

    def complete_current_node(
        self, workflow: Workflow, instance: WorkflowInstance, result: NodeResult | None
    ) -> WorkflowInstance:
        """Complete the sole parked branch via :meth:`complete_node`.

        Raises:
            WorkflowStateError: if the instance is not WAITING or several branches are parked.
        """
        _require_waiting(instance)
        nodeId = instance.current_node_id
        if nodeId is None:
            raise WorkflowStateError(
                "Multiple branches are waiting; use complete_node(workflow, instance, node_id, result)"
            )
        return self.complete_node(workflow, instance, nodeId, result)

    def cancel_workflow(self, workflow: Workflow, instance: WorkflowInstance) -> WorkflowInstance:
        """Return a CANCELLED copy of a nonterminal instance; terminal instances are returned unchanged."""
        if instance.status in _TERMINAL:
            return instance
        driver = self._driver
        cancelled = updated(instance, status=InstanceStatus.CANCELLED, updated_on=driver.now())
        driver.fire(lambda listener: listener.on_workflow_cancelled(cancelled))
        return cancelled

    # ------------------------------------------------------------------ parked-node introspection

    def get_action_info(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str | None = None
    ) -> ActionInfo | None:
        """Info for a parked (PENDING) action, or ``None`` when the node is not an eligible parked action.

        Without ``node_id``: the single current node, else the first parked action branch in order.

        Raises:
            WorkflowError: phase ``INPUT_RESOLUTION`` if an input fails; no recovery or mutation occurs.
        """
        return self._info(workflow, instance, node_id, NodeType.ACTION, self._action_info)

    def get_human_task_info(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str | None = None
    ) -> HumanTaskInfo | None:
        """Info for a parked human task resolved against the current context, or ``None`` if ineligible.

        Without ``node_id``: the single current node, else the first parked human-task branch in order.

        Raises:
            WorkflowError: phase ``INPUT_RESOLUTION`` if an input fails; no recovery or mutation occurs.
        """
        return self._info(workflow, instance, node_id, NodeType.HUMAN_TASK, self._human_task_info)

    def get_receive_event_info(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str | None = None
    ) -> ReceiveEventInfo | None:
        """Info for a parked receive-event node, or ``None`` if ineligible.

        Without ``node_id``: the single current node, else the first parked receive-event branch in order.
        """
        return self._info(workflow, instance, node_id, NodeType.RECEIVE_EVENT, self._receive_event_info)

    def get_wait_info(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str | None = None
    ) -> WaitInfo | None:
        """Info for a parked wait node, or ``None`` if ineligible.

        Without ``node_id``: the single current node, else the first parked wait branch in order.
        """
        return self._info(workflow, instance, node_id, NodeType.WAIT, self._wait_info)

    def resolve_expression(self, expression: str | None, context: Mapping[str, object]) -> object:
        """Evaluate an EL expression against ``context``; blank or ``None`` resolves to ``None``.

        Raises:
            ExpressionError: if the expression cannot be parsed or evaluated.
        """
        return _resolve_expression(expression, context)

    def _info[T: NodeInfo](
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        nodeId: str | None,
        kind: NodeType,
        build: Callable[[WorkflowNode, Mapping[str, object]], T],
    ) -> T | None:
        if nodeId is None:
            if instance.current_node_id is not None:
                return self._info(workflow, instance, instance.current_node_id, kind, build)
            if instance.status is not InstanceStatus.WAITING:
                return None
            for branch in instance.active_branches:
                info = self._info(workflow, instance, branch.node_id, kind, build) if branch.node_id else None
                if info is not None:
                    return info
            return None
        if not _is_parked(instance, nodeId):
            return None
        node = WorkflowGraphIndex(workflow).node(nodeId)
        if node is None or node.type is not kind:
            return None
        return build(node, instance.context if instance.context is not None else {})

    @staticmethod
    def _action_info(node: WorkflowNode, context: Mapping[str, object]) -> ActionInfo:
        config = node.typed_config()
        assert isinstance(config, ActionConfig)
        return action_info(node, config, resolve_inputs(node, context))

    @staticmethod
    def _human_task_info(node: WorkflowNode, context: Mapping[str, object]) -> HumanTaskInfo:
        config = node.typed_config()
        assert isinstance(config, HumanTaskConfig)
        return human_task_info(node, config, resolve_inputs(node, context), context)

    @staticmethod
    def _receive_event_info(node: WorkflowNode, context: Mapping[str, object]) -> ReceiveEventInfo:
        config = node.typed_config()
        assert isinstance(config, ReceiveEventConfig)
        return receive_event_info(node, config, context)

    @staticmethod
    def _wait_info(node: WorkflowNode, context: Mapping[str, object]) -> WaitInfo:
        config = node.typed_config()
        assert isinstance(config, WaitConfig)
        return wait_info(node, config)

    # ------------------------------------------------------------------ receive-event correlation and node timeouts

    def matches_event(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        event: Mapping[str, object],
        *,
        node_id: str | None = None,
    ) -> bool:
        """Whether ``event`` matches a parked receive-event node; never mutates state or delivers the event.

        With ``node_id``: that node must be an eligible parked receive-event branch. Without it: the single
        current node, else ``True`` if any parked receive-event branch matches.
        """
        if node_id is None:
            if instance.current_node_id is not None:
                return self.matches_event(workflow, instance, event, node_id=instance.current_node_id)
            if instance.status is not InstanceStatus.WAITING:
                return False
            return any(
                b.node_id is not None and self.matches_event(workflow, instance, event, node_id=b.node_id)
                for b in instance.active_branches
            )
        if not _is_parked(instance, node_id):
            return False
        config = receive_event_config(WorkflowGraphIndex(workflow).node(node_id))
        if config is None:
            return False
        return matches(config, instance.context if instance.context is not None else {}, event)

    def evaluate_event_key(self, workflow: Workflow, node_id: str, event: Mapping[str, object] | None) -> str | None:
        """Evaluate a receive-event node's correlation event key against ``event`` (event-only scope).

        Returns ``None`` for non-receive-event nodes, absent correlation keys, and failing or null keys.
        """
        config = receive_event_config(WorkflowGraphIndex(workflow).node(node_id))
        return None if config is None else event_key(config, event)

    def on_receive_event_timeout(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str
    ) -> WorkflowInstance:
        """Resume a parked receive-event branch as timed out and follow its timeout edge.

        The history entry completes with empty output (no event mapping). Returns ``instance`` unchanged
        when the instance is not WAITING or the node is not an open parked receive-event branch.

        Raises:
            WorkflowStateError: if the eligible parked node has no timeout edge.
        """
        return self._on_timeout(workflow, instance, node_id, NodeType.RECEIVE_EVENT, "Receive-event")

    def on_human_task_timeout(self, workflow: Workflow, instance: WorkflowInstance, node_id: str) -> WorkflowInstance:
        """Resume a parked human-task branch as timed out and follow its timeout edge.

        The history entry completes with empty output and nothing is merged into the context. Returns
        ``instance`` unchanged when the instance is not WAITING or the node is not an open parked human-task
        branch, for example because the task was already completed.

        Raises:
            WorkflowStateError: if the eligible parked node has no timeout edge.
        """
        return self._on_timeout(workflow, instance, node_id, NodeType.HUMAN_TASK, "Human-task")

    def _on_timeout(
        self, workflow: Workflow, instance: WorkflowInstance, node_id: str, kind: NodeType, kindName: str
    ) -> WorkflowInstance:
        if not _is_parked(instance, node_id):
            return instance
        index = WorkflowGraphIndex(workflow)
        node = index.node(node_id)
        if node is None or node.type is not kind:
            return instance
        timeoutEdge = next((e for e in index.outgoing(node_id) if e.is_timeout), None)
        if timeoutEdge is None:
            raise WorkflowStateError(f"{kindName} node has no timeout edge: {node_id}")
        branch = next(
            b
            for b in instance.active_branches
            if b.node_id == node_id and is_branch_open(instance, b.branch_id, node_id)
        )
        driver = self._driver
        progressed = complete_history_entry(instance, branch.branch_id, node_id, driver.now(), {})
        progressed = updated(progressed, status=InstanceStatus.RUNNING, updated_on=driver.now())
        completed = progressed
        timedOut = NodeResult(NodeResultStatus.COMPLETED, {})
        driver.fire(lambda listener: listener.on_node_completed(completed, node, timedOut))
        return driver.advance_branches(workflow, progressed, deque([BranchWork(branch, WorkKind.MOVE, timeoutEdge)]))

    # ------------------------------------------------------------------ recovery of external completions

    def _failed_completion(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        branchId: str | None,
        node: WorkflowNode,
        result: NodeResult | None,
        error: WorkflowError,
    ) -> WorkflowInstance:
        driver = self._driver
        recovery = driver.resolve(workflow, instance, branchId, node, result, error, deque())
        if recovery.awaits_external_delivery(node):
            return instance
        return self._resume_resolution(workflow, instance, branchId, node, recovery)

    def _resume_resolution(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        branchId: str | None,
        node: WorkflowNode,
        recovery: Recovery,
    ) -> WorkflowInstance:
        driver = self._driver
        running = updated(instance, status=InstanceStatus.RUNNING, updated_on=driver.now())
        work = driver.runnable_branches(running)
        if recovery.action is ErrorAction.RETRY:
            work.appendleft(BranchWork(ActiveBranch(branchId, node.id), WorkKind.RETRY, None, recovery.error))
            resolved = running
        else:
            resolved = driver.apply_resolution(workflow, running, branchId, node, recovery, work)
        if resolved.status is not InstanceStatus.RUNNING:
            return resolved
        return driver.advance_branches(workflow, resolved, work)


def _is_parked(instance: WorkflowInstance, nodeId: str) -> bool:
    """Whether an open (parked) branch of a WAITING instance sits at ``nodeId``."""
    return instance.status is InstanceStatus.WAITING and any(
        b.node_id == nodeId and is_branch_open(instance, b.branch_id, nodeId) for b in instance.active_branches
    )


def _require_waiting(instance: WorkflowInstance) -> None:
    if instance.status is not InstanceStatus.WAITING:
        status = instance.status.name if instance.status is not None else None
        raise WorkflowStateError(f"Cannot complete node: instance is not in WAITING status (current: {status})")


def _validate_start_inputs(node: WorkflowNode, context: Mapping[str, object]) -> None:
    config = node.typed_config()
    assert isinstance(config, StartConfig)
    for field in config.inputs():
        name = field.name()
        if field.required() and name not in context:
            raise ValueError(f"Missing required input: {name}")
        if field.required() and context.get(name) is None:  # type: ignore[arg-type]
            raise ValueError(f"Required input is null: {name}")
