"""Call-local advancement driver: branch work queue, node entry, action execution, routing, and budgets.

Ports the queue architecture of Java ``WorkflowEngine.advanceBranches``. A :class:`Driver` holds only immutable
collaborators (executor provider, listeners, recovery policy, clock); every advancement creates its own
:class:`collections.deque` of :class:`BranchWork` and its own budget counter, so no workflow state outlives a
call. Recovery entry is queued, never executed recursively inside an error handler.
"""

from __future__ import annotations

import dataclasses
import logging
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .config import ActionConfig, HumanTaskConfig
from .errors import WorkflowError, WorkflowErrorPhase
from .expressions import evaluate_condition, parse_template, resolve_expression
from .expressions.templates import render_value
from .graph import WorkflowGraphIndex
from .model import (
    ActiveBranch,
    HistoryEntry,
    InstanceStatus,
    NodeType,
    Workflow,
    WorkflowEdge,
    WorkflowInstance,
    WorkflowNode,
)
from .recovery import Recovery, RecoveryPolicy, contextual_error
from .snapshots import OwnedMap, merge
from .spi import (
    ErrorAction,
    ErrorResolution,
    ExecutorProvider,
    NodeExecutionContext,
    NodeResult,
    NodeResultStatus,
    WorkflowEventListener,
)
from .temporal import Instant
from .topology import ParallelAnalysis, analyze_parallel_regions
from .values import context_keys, recorded_inputs, resolve_inputs, validate_outputs, validate_result

log = logging.getLogger("apitomy_flow.engine")

MAX_TRANSITIONS = 100
"""Driver units available to one advancement, shared by every branch."""

MAX_RETRIES = 10
"""Local action retries allowed after the initial attempt."""


class WorkKind(Enum):
    """What a queued branch item asks the driver to do."""

    CONTINUE = "continue"
    MOVE = "move"
    ENTER = "enter"
    RETRY = "retry"


@dataclass(frozen=True, slots=True)
class BranchWork:
    """One immutable unit of call-local work for a branch."""

    branch: ActiveBranch
    kind: WorkKind
    edge: WorkflowEdge | None = None
    error: WorkflowError | None = None


type WorkQueue = deque[BranchWork]


def updated(instance: WorkflowInstance, **changes: Any) -> WorkflowInstance:
    """Return a copy of ``instance`` with ``changes`` (unchanged owned payloads are shared)."""
    return dataclasses.replace(instance, **changes)


def merge_context(instance: WorkflowInstance, additions: Mapping[str, object] | None) -> WorkflowInstance:
    """Overlay ``additions`` on the instance context."""
    if not additions:
        return instance
    return updated(instance, context=merge(instance.context, additions))


def without_branch(instance: WorkflowInstance, branchId: str | None) -> tuple[ActiveBranch, ...]:
    """Active branches other than ``branchId``."""
    return tuple(b for b in instance.active_branches if b.branch_id != branchId)


def history_of(instance: WorkflowInstance) -> tuple[HistoryEntry, ...]:
    """The instance history (``None`` treated as empty)."""
    return instance.history if instance.history is not None else ()


def is_branch_open(instance: WorkflowInstance, branchId: str | None, nodeId: str | None) -> bool:
    """Whether the latest visit of ``nodeId`` by ``branchId`` is still uncompleted (the branch is parked)."""
    for entry in reversed(history_of(instance)):
        if entry.branch_id == branchId and entry.node_id == nodeId:
            return entry.completed_on is None
    return False


def complete_history_entry(
    instance: WorkflowInstance,
    branchId: str | None,
    nodeId: str | None,
    completedOn: Instant,
    output: Mapping[str, object] | None,
) -> WorkflowInstance:
    """Complete the most recent open visit of ``nodeId`` by ``branchId``; ``None`` output keeps the old one."""
    history = list(history_of(instance))
    for i in range(len(history) - 1, -1, -1):
        h = history[i]
        if h.branch_id == branchId and h.node_id == nodeId and h.completed_on is None:
            history[i] = HistoryEntry(
                h.node_id,
                h.node_name,
                h.edge_id,
                h.edge_condition,
                h.entered_on,
                completedOn,
                output if output is not None else h.output,
                h.branch_id,
                h.input,
                h.title,
                h.body,
            )
            break
    return updated(instance, history=history)


def task_title(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> str | None:
    """Resolve a human-task title; blank, failing, or null titles fall back to the node name."""
    expression = config.title()
    if expression is None or expression.strip() == "":
        return node.name
    try:
        value = resolve_expression(expression, context)
        return node.name if value is None else render_value(value)
    except Exception as error:
        log.warning("Title expression failed for human task %s; using the node name: %s", node.id, error)
        return node.name


def task_body(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> str | None:
    """Render a human-task body; unparsable templates fall back to the description, failing values to ''."""
    source = config.body()
    if source is None or source.strip() == "":
        return config.description()
    try:
        segments = parse_template(source)
    except Exception as error:
        log.warning("Body template for human task %s cannot be parsed; using the description: %s", node.id, error)
        return config.description()
    parts: list[str] = []
    for segment in segments:
        if not segment.expression:
            parts.append(segment.text)
            continue
        try:
            parts.append(render_value(resolve_expression(segment.text, context)))
        except Exception as error:
            log.warning("Body expression failed for human task %s; rendering it empty: %s", node.id, error)
    return "".join(parts)


class Driver:
    """Advances instances to quiescence; holds only immutable collaborators."""

    __slots__ = ("_clock", "_listeners", "_provider", "_recovery")

    def __init__(
        self,
        provider: ExecutorProvider | None,
        listeners: Sequence[WorkflowEventListener],
        recovery: RecoveryPolicy,
        clock: Callable[[], Instant],
    ) -> None:
        """Create a driver over the engine's owned registrations."""
        self._provider = provider
        self._listeners = tuple(listeners)
        self._recovery = recovery
        self._clock = clock

    # ------------------------------------------------------------------ shared helpers

    def now(self) -> Instant:
        """Read the engine clock."""
        return self._clock()

    def fire(self, callback: Callable[[WorkflowEventListener], None]) -> None:
        """Invoke ``callback`` on every listener in order, logging and swallowing each listener's exception."""
        for listener in self._listeners:
            try:
                callback(listener)
            except Exception:
                log.warning("Event listener threw exception", exc_info=True)

    def fail(self, instance: WorkflowInstance, reason: str, error: Exception | None) -> WorkflowInstance:
        """Return a FAILED copy of ``instance`` and notify listeners."""
        failed = updated(instance, status=InstanceStatus.FAILED, failure_reason=reason, updated_on=self.now())
        self.fire(lambda listener: listener.on_workflow_failed(failed, error))
        return failed

    def resolve(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        node: WorkflowNode,
        result: NodeResult | None,
        error: WorkflowError,
    ) -> Recovery:
        """Consult the recovery policy."""
        return self._recovery.resolve(workflow, instance, node, result, error)

    # ------------------------------------------------------------------ queue seeding

    @staticmethod
    def runnable_branches(instance: WorkflowInstance) -> WorkQueue:
        """Queue CONTINUE work for every active branch whose current visit has completed."""
        return deque(
            BranchWork(b, WorkKind.CONTINUE)
            for b in instance.active_branches
            if not is_branch_open(instance, b.branch_id, b.node_id)
        )

    @staticmethod
    def enqueue_continuation(instance: WorkflowInstance, branchId: str | None, work: WorkQueue) -> None:
        """Queue the branch's continuation if completed and not already queued (e.g. by recovery)."""
        if any(item.branch.branch_id == branchId for item in work):
            return
        for branch in instance.active_branches:
            if branch.branch_id == branchId and not is_branch_open(instance, branchId, branch.node_id):
                work.append(BranchWork(branch, WorkKind.CONTINUE))
                return

    def advance(self, workflow: Workflow, instance: WorkflowInstance) -> WorkflowInstance:
        """Advance every runnable branch of ``instance`` to quiescence."""
        return self.advance_branches(workflow, instance, self.runnable_branches(instance))

    # ------------------------------------------------------------------ the driver loop

    def advance_branches(self, workflow: Workflow, instance: WorkflowInstance, work: WorkQueue) -> WorkflowInstance:
        """Drain ``work`` under one shared budget of :data:`MAX_TRANSITIONS` units.

        Each MOVE, ENTER, RETRY, or unsuccessful edge selection costs one unit; CONTINUE is free.
        """
        index = WorkflowGraphIndex(workflow)
        regions = analyze_parallel_regions(workflow)
        transitions = 0
        lastError: WorkflowError | None = None
        while work:
            head = work[0]
            if head.error is not None and head.kind is not WorkKind.CONTINUE:
                lastError = head.error
            if transitions >= MAX_TRANSITIONS:
                return self.fail(
                    instance,
                    f"Exceeded transition limit ({MAX_TRANSITIONS}) — possible infinite loop"
                    + ("" if lastError is None else "; last error: " + lastError.diagnostic()),
                    lastError,
                )
            item = work.popleft()
            if item.kind is not WorkKind.CONTINUE:
                transitions += 1
            branch = item.branch
            node = index.node(branch.node_id)
            if node is None:
                return self.fail(instance, f"Current node not found: {branch.node_id}", None)

            if item.kind is WorkKind.MOVE:
                assert item.edge is not None
                instance = self._move_branch(workflow, index, instance, branch.branch_id, item.edge, regions, work)
                if instance.status is not InstanceStatus.RUNNING:
                    return instance
                continue
            if item.kind is WorkKind.ENTER:
                instance = updated(
                    instance,
                    active_branches=(*without_branch(instance, branch.branch_id), branch),
                    current_node_id=node.id,
                    updated_on=self.now(),
                )
                instance = self._enter_node(workflow, instance, branch.branch_id, node, None, work)
                if instance.status is not InstanceStatus.RUNNING:
                    return instance
                continue
            if item.kind is WorkKind.RETRY:
                instance = self.execute_action(workflow, instance, branch.branch_id, node, work)
                if instance.status is not InstanceStatus.RUNNING:
                    return instance
                self.enqueue_continuation(instance, branch.branch_id, work)
                continue

            # CONTINUE: resolve the outgoing edges of this entered, executed node.
            targets: list[WorkflowEdge]
            if regions.is_fork(node.id):
                targets = [e for e in index.outgoing(node.id) if not e.is_timeout]
            else:
                try:
                    selected = self._select_edge(index, instance, node)
                except WorkflowError as error:
                    transitions += 1
                    lastError = error
                    instance = self.apply_resolution(
                        workflow,
                        instance,
                        branch.branch_id,
                        node,
                        self.resolve(workflow, instance, node, None, error),
                        work,
                    )
                    if instance.status is not InstanceStatus.RUNNING:
                        return instance
                    self.enqueue_continuation(instance, branch.branch_id, work)
                    continue
                if selected is None:
                    transitions += 1
                    lastError = WorkflowError(
                        WorkflowErrorPhase.EDGE_SELECTION, node.id, None, None, None, "No matching outgoing edge"
                    )
                    instance = self.apply_resolution(
                        workflow,
                        instance,
                        branch.branch_id,
                        node,
                        self.resolve(workflow, instance, node, None, lastError),
                        work,
                    )
                    if instance.status is not InstanceStatus.RUNNING:
                        return instance
                    self.enqueue_continuation(instance, branch.branch_id, work)
                    continue
                targets = [selected]

            instance = complete_history_entry(instance, branch.branch_id, node.id, self.now(), None)
            fork = len(targets) > 1
            if fork:
                instance = updated(instance, active_branches=without_branch(instance, branch.branch_id))
            for childIndex in range(len(targets) - 1, -1, -1):
                childId = f"{branch.branch_id}.{childIndex}" if fork else branch.branch_id
                work.appendleft(BranchWork(ActiveBranch(childId, node.id), WorkKind.MOVE, targets[childIndex]))
        return self._quiesce(instance)

    # ------------------------------------------------------------------ movement and entry

    def _move_branch(
        self,
        workflow: Workflow,
        index: WorkflowGraphIndex,
        instance: WorkflowInstance,
        branchId: str | None,
        edge: WorkflowEdge,
        regions: ParallelAnalysis,
        work: WorkQueue,
    ) -> WorkflowInstance:
        target = index.node(edge.target)
        if target is None:
            raise RuntimeError(f"Edge target not found: {edge.target}")
        edgeInstance = instance
        self.fire(lambda listener: listener.on_edge_followed(edgeInstance, edge))

        if regions.is_join(target.id):
            arrivals = dict(instance.join_arrivals)
            arrivals[target.id] = [*arrivals.get(target.id, ()), edge.id]
            instance = updated(
                instance,
                join_arrivals=arrivals,
                active_branches=without_branch(instance, branchId),
                updated_on=self.now(),
            )
            if regions.incoming_edge_ids(target.id) <= set(instance.join_arrivals.get(target.id, ())):
                continuingId = f"{target.id}#join"
                cleared = {k: v for k, v in instance.join_arrivals.items() if k != target.id}
                instance = updated(
                    instance,
                    active_branches=(*instance.active_branches, ActiveBranch(continuingId, target.id)),
                    join_arrivals=cleared,
                )
                return self._enter_node(workflow, instance, continuingId, target, edge, work)
            return instance

        instance = updated(
            instance,
            active_branches=(*without_branch(instance, branchId), ActiveBranch(branchId, target.id)),
            current_node_id=target.id,
            updated_on=self.now(),
        )
        return self._enter_node(workflow, instance, branchId, target, edge, work)

    def _enter_node(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        branchId: str | None,
        node: WorkflowNode,
        viaEdge: WorkflowEdge | None,
        work: WorkQueue,
    ) -> WorkflowInstance:
        now = self.now()
        context: Mapping[str, object] = instance.context if instance.context is not None else {}
        taskConfig = node.typed_config() if node.type is NodeType.HUMAN_TASK else None
        assert taskConfig is None or isinstance(taskConfig, HumanTaskConfig)
        body = None
        if taskConfig is not None:
            source = taskConfig.body()
            if source is not None and source.strip() != "":
                body = task_body(node, taskConfig, context)
        entry = HistoryEntry(
            node.id,
            node.name,
            viaEdge.id if viaEdge is not None else None,
            viaEdge.condition if viaEdge is not None else None,
            now,
            None,
            None,
            branchId,
            recorded_inputs(node, context),
            task_title(node, taskConfig, context) if taskConfig is not None else None,
            body,
        )
        instance = updated(instance, history=(*history_of(instance), entry), updated_on=now)
        enteredInstance = instance
        self.fire(lambda listener: listener.on_node_entered(enteredInstance, node))

        if node.type is NodeType.ACTION:
            instance = self.execute_action(workflow, instance, branchId, node, work)
            if instance.status is not InstanceStatus.RUNNING:
                return instance
            self.enqueue_continuation(instance, branchId, work)
            return instance
        if node.type is NodeType.HUMAN_TASK:
            try:
                resolve_inputs(node, context)
            except WorkflowError as error:
                recovery = self.resolve(workflow, instance, node, None, error)
                if recovery.action is ErrorAction.RETRY:
                    recovery = Recovery(ErrorResolution.transition_to(node.id), error)  # type: ignore[arg-type]
                return self.apply_resolution(workflow, instance, branchId, node, recovery, work)
            return instance
        if node.type in (NodeType.RECEIVE_EVENT, NodeType.WAIT):
            return instance
        if node.type is NodeType.END:
            instance = complete_history_entry(instance, branchId, node.id, self.now(), None)
            instance = updated(
                instance,
                status=InstanceStatus.COMPLETED,
                current_node_id=node.id,
                active_branches=(),
                updated_on=self.now(),
            )
            completedInstance = instance
            self.fire(lambda listener: listener.on_workflow_completed(completedInstance))
            return instance
        return self.fail(instance, f"Cannot transition to node type: {_type_name(node)}", None)

    def _quiesce(self, instance: WorkflowInstance) -> WorkflowInstance:
        if instance.status is not InstanceStatus.RUNNING:
            return instance
        active = instance.active_branches
        if not active:
            return self.fail(instance, "No active branches and workflow did not complete (parallel deadlock)", None)
        blocked = any(is_branch_open(instance, b.branch_id, b.node_id) for b in active)
        return updated(
            instance,
            status=InstanceStatus.WAITING if blocked else InstanceStatus.RUNNING,
            current_node_id=active[0].node_id if len(active) == 1 else None,
            updated_on=self.now(),
        )

    # ------------------------------------------------------------------ actions and routing

    def execute_action(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        branchId: str | None,
        node: WorkflowNode,
        work: WorkQueue,
    ) -> WorkflowInstance:
        """Execute an ACTION node synchronously, applying local retries and recovery."""
        config = node.typed_config()
        assert isinstance(config, ActionConfig)
        actionType = config.action_type()
        retries = 0
        while True:
            result: NodeResult | None = None
            error: WorkflowError | None = None
            phase = WorkflowErrorPhase.INPUT_RESOLUTION
            context: Mapping[str, object] = instance.context if instance.context is not None else {}
            try:
                inputs = resolve_inputs(node, context)
                phase = WorkflowErrorPhase.EXECUTOR_LOOKUP
                executor = self._provider.get_executor(actionType) if self._provider is not None else None  # type: ignore[arg-type]
                if executor is None:
                    raise RuntimeError(f"No executor found for action type: {actionType}")
                phase = WorkflowErrorPhase.EXECUTION
                result = executor.execute(NodeExecutionContext(workflow, instance, node, inputs))
                error = validate_result(node, result)
                if error is None and result is not None and result.status is NodeResultStatus.COMPLETED:
                    error = validate_outputs(node, result.output)
            except Exception as failure:
                error = contextual_error(phase, node, failure)

            if error is not None:
                recovery = self.resolve(workflow, instance, node, result, error)
                if recovery.action is ErrorAction.RETRY:
                    retries += 1
                    if retries > MAX_RETRIES:
                        return self.fail(instance, f"Exceeded retry limit ({MAX_RETRIES}): {error.diagnostic()}", error)
                    continue
                return self.apply_resolution(workflow, instance, branchId, node, recovery, work)

            assert result is not None
            if result.status is NodeResultStatus.PENDING:
                # Park: the visit stays open; WAITING is derived once the whole queue drains.
                if result.output:
                    instance = merge_context(instance, context_keys(node, result.output))
                return updated(instance, updated_on=self.now())

            output = context_keys(node, result.output)
            instance = complete_history_entry(instance, branchId, node.id, self.now(), output)
            instance = updated(merge_context(instance, output), updated_on=self.now())
            self._fire_completed(instance, node, result)
            return instance

    def _fire_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult) -> None:
        self.fire(lambda listener: listener.on_node_completed(instance, node, result))

    @staticmethod
    def _select_edge(index: WorkflowGraphIndex, instance: WorkflowInstance, node: WorkflowNode) -> WorkflowEdge | None:
        context: Mapping[str, object] = instance.context if instance.context is not None else OwnedMap._wrap({})
        default: WorkflowEdge | None = None
        for edge in index.outgoing(node.id):
            if edge.is_timeout:
                continue
            if edge.is_default:
                default = edge
                continue
            try:
                if evaluate_condition(edge.condition, context):
                    return edge
            except Exception as error:
                log.warning("Condition evaluation failed for edge %s: %s", edge.id, error)
                raise WorkflowError(
                    WorkflowErrorPhase.EDGE_CONDITION, node.id, edge.id, edge.condition, None, str(error), error
                ) from error
        return default

    def apply_resolution(
        self,
        workflow: Workflow,
        instance: WorkflowInstance,
        branchId: str | None,
        node: WorkflowNode,
        recovery: Recovery,
        work: WorkQueue,
    ) -> WorkflowInstance:
        """Apply a validated recovery decision to the failing branch."""
        if recovery.action is ErrorAction.FAIL:
            return self.fail(instance, recovery.error.diagnostic(), recovery.error)
        if recovery.action is ErrorAction.RETRY:
            work.append(BranchWork(ActiveBranch(branchId, node.id), WorkKind.CONTINUE, None, recovery.error))
            return instance
        targetId = recovery.resolution.targetNodeId
        target = WorkflowGraphIndex(workflow).node(targetId)
        if target is None:
            return self.fail(instance, f"Error handler TRANSITION target not found: {targetId}", None)
        if branchId is None or branchId.strip() == "":
            return self.fail(
                instance, f"Cannot apply TRANSITION recovery: no branch id for failing node {node.id}", None
            )
        remaining = [item for item in work if item.branch.branch_id != branchId]
        work.clear()
        work.extend(remaining)
        work.appendleft(BranchWork(ActiveBranch(branchId, target.id), WorkKind.ENTER, None, recovery.error))
        return complete_history_entry(instance, branchId, node.id, self.now(), None)


def _type_name(node: WorkflowNode) -> str:
    return node.type.name if node.type is not None else "None"
