"""Semantic workflow validation phases (mirrors Java ``WorkflowValidator``).

Iteration order reproduces Java's, including the ``HashMap`` order Java uses when grouping edges by source
and counting priorities, so problem lists compare equal across engines.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import Any

from ..config import ActionConfig, Field, HumanTaskConfig, OutputMapping, ReceiveEventConfig, StartConfig, WaitConfig
from ..expressions import ExpressionSyntax, classify_expression, classify_template
from ..graph import WorkflowGraphIndex
from ..model import NodeType, Workflow, WorkflowEdge, WorkflowNode
from ..temporal import Duration, EventLookback
from ..topology import analyze_parallel_regions
from . import ValidationProblem, ValidationSeverity
from .shape import model_shape

_ERROR = ValidationSeverity.ERROR
_WARNING = ValidationSeverity.WARNING
_STRUCTURAL_EDGE_CODES = frozenset(
    {"INVALID_EDGE_SOURCE", "INVALID_EDGE_TARGET", "MISSING_EDGE_SOURCE", "MISSING_EDGE_TARGET"}
)
_PARALLEL_MESSAGES = {
    "MIXED_FORK_EDGES": "Node mixes unconditional (fork) edges with conditional/default edges; make all outgoing "
    "edges unconditional to fork, or add conditions/a default for exclusive choice",
    "FORK_WITHOUT_JOIN": "Parallel branches from this fork do not re-converge at a single join",
    "UNBALANCED_PARALLEL": "Each parallel branch must reach its join through one distinct incoming edge; merge "
    "exclusive paths and finish nested regions before the join",
    "CROSSING_PARALLEL_REGIONS": "An edge crosses a parallel region boundary (regions must be well-nested)",
    "PARALLEL_BRANCH_REACHES_END": "A parallel branch can reach an end node without first joining",
    "PARALLEL_REGION_CYCLE": "A parallel branch can re-enter its fork before joining; repeat regions only after "
    "their join",
}


def validate_workflow(workflow: Workflow) -> tuple[ValidationProblem, ...]:
    """Validate a constructed workflow, returning problems in Java engine order (never raises for bad input)."""
    shape = model_shape(workflow)
    if shape:
        return shape
    run = _Run(workflow)
    run.structure()
    run.connectivity()
    run.edge_conditions()
    run.semantics()
    run.parallel_structure()
    return tuple(run.problems)


def _problem(
    severity: ValidationSeverity, code: str, message: str, nodeId: str | None, edgeId: str | None = None
) -> ValidationProblem:
    return ValidationProblem(code, severity, nodeId, edgeId, None, message)


def _blank(value: str | None) -> bool:
    return value is None or value.strip() == ""


def _java_string_hash(text: str) -> int:
    value = 0
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        value = (31 * value + int.from_bytes(data[i : i + 2], "little")) & 0xFFFFFFFF
    return value


def _java_hash(key: Hashable) -> int:
    if isinstance(key, str):
        return _java_string_hash(key)
    if isinstance(key, int):
        return key & 0xFFFFFFFF
    raise TypeError(f"unsupported key {key!r}")


def _java_hash_order[K: Hashable](keys: Iterable[K]) -> list[K]:
    """Order distinct keys as a default Java ``HashMap`` built by inserting them in order would iterate."""
    ordered = list(dict.fromkeys(keys))
    capacity = 16
    while len(ordered) > capacity * 3 // 4:
        capacity *= 2

    def bucket(key: K) -> int:
        h = _java_hash(key)
        return (h ^ (h >> 16)) & (capacity - 1)

    return sorted(ordered, key=bucket)


def _json_equal(a: object, b: object) -> bool:
    """Java ``Objects.equals`` over JSON-like values (booleans never equal numbers)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, Sequence) and isinstance(b, Sequence) and not isinstance(a, str) and not isinstance(b, str):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, int | float) and isinstance(b, int | float):
        # Java Integer/Long/Double are distinct classes; int and float never compare equal.
        return type(a) is type(b) and a == b
    return a == b


class _Run:
    """One validation pass over a shape-valid workflow."""

    def __init__(self, workflow: Workflow) -> None:
        self.workflow = workflow
        self.index = WorkflowGraphIndex(workflow)
        self.nodes: list[WorkflowNode] = [n for n in workflow.nodes if n is not None]
        self.edges: list[WorkflowEdge] = [e for e in workflow.edges if e is not None]
        self.problems: list[ValidationProblem] = []

    # -- problem helpers ----------------------------------------------------------------------------------

    def _add(
        self, severity: ValidationSeverity, code: str, message: str, nodeId: str | None, edgeId: str | None
    ) -> None:
        self.problems.append(ValidationProblem(code, severity, nodeId, edgeId, None, message))

    def error(self, code: str, message: str, nodeId: str | None = None) -> None:
        self._add(_ERROR, code, message, nodeId, None)

    def warning(self, code: str, message: str, nodeId: str | None = None) -> None:
        self._add(_WARNING, code, message, nodeId, None)

    def edge_error(self, code: str, message: str, edgeId: str | None) -> None:
        self._add(_ERROR, code, message, None, edgeId)

    def edge_warning(self, code: str, message: str, edgeId: str | None) -> None:
        self._add(_WARNING, code, message, None, edgeId)

    def _of_type(self, kind: NodeType) -> list[WorkflowNode]:
        return [n for n in self.nodes if n.type is kind]

    def _expression(
        self,
        syntax: ExpressionSyntax,
        invalid: ValidationProblem,
        subject: str,
    ) -> None:
        """Report Java's ``invalid`` problem, or the Python subset's dialect warning at the same identity."""
        if syntax == "invalid":
            self.problems.append(invalid)
        elif syntax == "unsupported":
            self._add(
                _WARNING,
                "UNSUPPORTED_EXPRESSION_DIALECT",
                f"{subject} uses syntax unsupported by the Python engine",
                invalid.nodeId,
                invalid.edgeId,
            )

    # -- structure ----------------------------------------------------------------------------------------

    def structure(self) -> None:
        wf = self.workflow
        if _blank(wf.id):
            self.error("MISSING_WORKFLOW_ID", "Workflow has no ID")
        if _blank(wf.name):
            self.error("MISSING_WORKFLOW_NAME", "Workflow has no name")
        if not self.nodes:
            self.error("EMPTY_WORKFLOW", "Workflow has no nodes")
            return
        nodeIds: set[str] = set()
        for node in self.nodes:
            assert node.id is not None  # guaranteed by shape preflight
            if _blank(node.name):
                self.warning("MISSING_NODE_NAME", "Node has no name", node.id)
            if node.id in nodeIds:
                self.error("DUPLICATE_NODE_ID", f"Duplicate node ID: {node.id}", node.id)
            nodeIds.add(node.id)
        edgeIds: set[str] = set()
        for edge in self.edges:
            assert edge.id is not None
            if edge.id in edgeIds:
                self.edge_error("DUPLICATE_EDGE_ID", f"Duplicate edge ID: {edge.id}", edge.id)
            edgeIds.add(edge.id)

        starts = self._of_type(NodeType.START)
        if not starts:
            self.error("NO_START_NODE", "No start node found")
        elif len(starts) > 1:
            self.error("MULTIPLE_START_NODES", f"Found {len(starts)} start nodes")
        if not self._of_type(NodeType.END):
            self.error("NO_END_NODE", "No end node found")

        for edge in self.edges:
            if edge.source not in nodeIds:
                self.edge_error(
                    "INVALID_EDGE_SOURCE",
                    f"Edge {edge.id} references nonexistent source: {edge.source}",
                    edge.id,
                )
            if edge.target not in nodeIds:
                self.edge_error(
                    "INVALID_EDGE_TARGET",
                    f"Edge {edge.id} references nonexistent target: {edge.target}",
                    edge.id,
                )
        for edge in self.edges:
            if edge.source == edge.target:
                self.edge_warning("SELF_LOOP_EDGE", f"Edge connects a node to itself: {edge.source}", edge.id)
        pairs: set[tuple[str | None, str | None]] = set()
        for edge in self.edges:
            pair = (edge.source, edge.target)
            if pair in pairs:
                self.edge_warning("DUPLICATE_EDGE", f"Duplicate edge from {edge.source} to {edge.target}", edge.id)
            pairs.add(pair)
        for startNode in starts:
            if any(e.target == startNode.id for e in self.edges):
                self.error("START_HAS_INCOMING", "Start node must not have incoming edges", startNode.id)
        for endNode in self._of_type(NodeType.END):
            if any(e.source == endNode.id for e in self.edges):
                self.error("END_HAS_OUTGOING", "End node must not have outgoing edges", endNode.id)

        for node in self._of_type(NodeType.ACTION):
            config = node.typed_config()
            assert isinstance(config, ActionConfig)
            actionType = config.action_type()
            if actionType is None:
                self.error("MISSING_ACTION_TYPE", "Action node missing actionType in config", node.id)
            elif actionType.strip() == "":
                self.error("INVALID_ACTION_TYPE_VALUE", "Action node actionType must be a non-blank string", node.id)
            if config.wire.get("inputs") is None:
                self.warning("MISSING_ACTION_INPUTS", "Action node has no inputs defined", node.id)
            else:
                for name, expr in config.inputs().items():
                    if expr is None or (isinstance(expr, str) and expr.strip() == ""):
                        self.warning(
                            "EMPTY_ACTION_INPUT_EXPRESSION", f'Action node input "{name}" has no EL expression', node.id
                        )
            if config.wire.get("outputs") is not None:
                self._output_names(config.outputs(), node.id)

    # -- connectivity -------------------------------------------------------------------------------------

    def connectivity(self) -> None:
        for node in self.nodes:
            incoming = self.index.incoming(node.id)
            outgoing = self.index.outgoing(node.id)
            if node.type is not NodeType.START and not incoming and not outgoing:
                self.error("DISCONNECTED_NODE", "Node is completely disconnected", node.id)
                continue
            if node.type is not NodeType.END and not outgoing:
                self.error("NO_OUTGOING_EDGES", "Non-end node has no outgoing edges", node.id)
            if node.type is not NodeType.START and not incoming:
                self.warning("NO_INCOMING_EDGES", "Node has no incoming edges — unreachable", node.id)

        start = self.index.start
        if start is None:
            return
        reachable: set[str | None] = set()
        queue: deque[str | None] = deque([start.id])
        while queue:
            current = queue.popleft()
            if current not in reachable:
                reachable.add(current)
                queue.extend(e.target for e in self.edges if e.source == current and e.target is not None)
        for node in self.nodes:
            if node.id not in reachable and node.type is not NodeType.START:
                self.warning("UNREACHABLE_NODE", "Node cannot be reached from start", node.id)

        canReachEnd: set[str | None] = {n.id for n in self._of_type(NodeType.END)}
        reverse: deque[str | None] = deque(n.id for n in self._of_type(NodeType.END))
        while reverse:
            current = reverse.popleft()
            for edge in self.edges:
                if edge.target == current and edge.source is not None and edge.source not in canReachEnd:
                    canReachEnd.add(edge.source)
                    reverse.append(edge.source)
        for node in self.nodes:
            if node.id in reachable and node.id not in canReachEnd and node.type is not NodeType.END:
                self.warning("NO_PATH_TO_END", "Node has no path to any end node", node.id)

    # -- edge conditions ----------------------------------------------------------------------------------

    def edge_conditions(self) -> None:
        bySource: dict[str, list[WorkflowEdge]] = {}
        for edge in self.edges:
            if edge.source is not None and not edge.is_timeout:
                bySource.setdefault(edge.source, []).append(edge)
        for source in _java_hash_order(bySource):
            outgoing = bySource[source]
            for edge in outgoing:
                if edge.is_default and not _blank(edge.condition):
                    self.edge_warning(
                        "DEFAULT_EDGE_WITH_CONDITION",
                        "Default edge has a condition that will never be evaluated",
                        edge.id,
                    )
            if len(outgoing) == 1:
                only = outgoing[0]
                if not only.is_default and not _blank(only.condition):
                    self.warning(
                        "SINGLE_CONDITIONAL_EDGE",
                        "Node has a single outgoing edge with a condition but no fallback",
                        source,
                    )
                if only.is_default and _blank(only.condition):
                    self.edge_warning(
                        "REDUNDANT_DEFAULT_EDGE",
                        "Default edge is the node's only outgoing edge; a default is only needed as the "
                        "fallback for conditional edges.",
                        only.id,
                    )
                continue
            defaults = [e for e in outgoing if e.is_default]
            if len(defaults) > 1:
                self.warning("MULTIPLE_DEFAULT_EDGES", "Node has multiple default edges", source)
            if any(not _blank(e.condition) for e in outgoing) and not defaults:
                self.warning("NO_DEFAULT_EDGE", "Node has conditional edges but no default fallback", source)
            counts: dict[int, int] = {}
            for edge in outgoing:
                counts[edge.priority] = counts.get(edge.priority, 0) + 1
            for priority in _java_hash_order(counts):
                if counts[priority] > 1:
                    self.warning(
                        "DUPLICATE_EDGE_PRIORITY",
                        f"Multiple edges from node {source} share priority {priority}",
                        source,
                    )
        for edge in self.edges:
            condition = edge.condition
            if condition is not None and not _blank(condition):
                self._expression(
                    classify_expression(condition),
                    _problem(
                        _WARNING, "INVALID_CONDITION", f"Edge condition is not valid EL: {condition}", None, edge.id
                    ),
                    "Edge condition",
                )

    # -- semantics ----------------------------------------------------------------------------------------

    def semantics(self) -> None:
        for node in self._of_type(NodeType.RECEIVE_EVENT):
            self._receive_event(node)

        for edge in self.edges:
            if not edge.is_timeout:
                continue
            source = self.index.node(edge.source)
            validSource = False
            if source is not None and source.type is NodeType.RECEIVE_EVENT:
                sourceConfig = source.typed_config()
                assert isinstance(sourceConfig, ReceiveEventConfig)
                validSource = sourceConfig.timeout() is not None
            if not validSource:
                self.edge_error(
                    "INVALID_TIMEOUT_EDGE",
                    "Timeout edges may only leave a receive-event node with a timeout configured",
                    edge.id,
                )
            if edge.is_default or not _blank(edge.condition):
                self.edge_warning(
                    "TIMEOUT_EDGE_WITH_CONDITION", "Timeout edge condition/default flag is ignored", edge.id
                )

        receivers = [n for n in self._of_type(NodeType.RECEIVE_EVENT) if "eventType" in n.config]
        for i, first in enumerate(receivers):
            for second in receivers[i + 1 :]:
                if _json_equal(first.config.get("eventType"), second.config.get("eventType")) and _json_equal(
                    first.config.get("match"), second.config.get("match")
                ):
                    self.warning(
                        "DUPLICATE_EVENT_RECEIVER", "Multiple receive-event nodes match the same events", second.id
                    )

        for node in self._of_type(NodeType.HUMAN_TASK):
            self._human_task(node)

        for node in self._of_type(NodeType.WAIT):
            waitConfig = node.typed_config()
            assert isinstance(waitConfig, WaitConfig)
            duration = waitConfig.duration()
            if duration is None:
                self.warning("MISSING_WAIT_DURATION", "Wait node has no duration configured", node.id)
            else:
                try:
                    Duration.parse(duration)
                except ValueError:
                    self.error(
                        "INVALID_WAIT_DURATION", f"Wait node duration is not valid ISO 8601: {duration}", node.id
                    )

        start = self.index.start
        if start is not None:
            startConfig = start.typed_config()
            assert isinstance(startConfig, StartConfig)
            if startConfig.wire.get("inputs") is None:
                self.warning("MISSING_START_INPUTS", "Start node has no inputs defined", start.id)
            else:
                names: set[str] = set()
                for field in startConfig.inputs():
                    name = field.name()
                    if name is None or name.strip() == "":
                        self.warning("INVALID_INPUT_DEFINITION", "Start node input is missing a name", start.id)
                    elif name in names:
                        self.warning("DUPLICATE_INPUT_NAME", f"Start node has duplicate input name: {name}", start.id)
                    else:
                        names.add(name)

        self._automated_cycles()

    def _receive_event(self, node: WorkflowNode) -> None:
        config = node.typed_config()
        assert isinstance(config, ReceiveEventConfig)
        eventType = config.event_type()
        if eventType is None:
            self.warning("MISSING_EVENT_TYPE", "Receive-event node has no eventType configured", node.id)
        elif eventType.strip() == "":
            self.warning("INVALID_EVENT_TYPE_VALUE", "Receive-event node eventType must be a non-blank string", node.id)
        self._event_output_mappings(config.outputs(), node.id)
        self._receive_event_timeout(node, config)
        lookback = config.lookback()
        if lookback is not None:
            try:
                EventLookback.parse(lookback)
            except ValueError:
                self.error(
                    "INVALID_LOOKBACK",
                    'Receive-event node lookback must be "run-start", "none", or a positive '
                    f"ISO 8601 duration: {lookback}",
                    node.id,
                )
        key = config.correlation_key()
        if key is not None:
            self._correlation_expression(key.subscription_key(), "subscriptionKey", node.id)
            self._correlation_expression(key.event_key(), "eventKey", node.id)

    def _receive_event_timeout(self, node: WorkflowNode, config: ReceiveEventConfig) -> None:
        timeout = config.timeout()
        if timeout is None:
            return
        try:
            parsed = Duration.parse(timeout)
            valid = not parsed.is_negative() and not parsed.is_zero()
        except ValueError:
            valid = False
        if not valid:
            self.error(
                "INVALID_RECEIVE_EVENT_TIMEOUT",
                f"Receive-event timeout must be a positive ISO 8601 duration: {timeout}",
                node.id,
            )
        outgoing = self.index.outgoing(node.id)
        timeoutEdges = sum(1 for e in outgoing if e.is_timeout)
        if timeoutEdges == 0:
            self.error("MISSING_TIMEOUT_EDGE", "Receive-event node with a timeout must have a timeout edge", node.id)
        elif timeoutEdges > 1:
            self.error("MULTIPLE_TIMEOUT_EDGES", "Receive-event node must have exactly one timeout edge", node.id)
        if timeoutEdges > 0 and timeoutEdges == len(outgoing):
            self.error(
                "MISSING_EVENT_EDGE",
                "Receive-event node with a timeout must also have a normal outgoing edge",
                node.id,
            )

    def _correlation_expression(self, expression: str | None, field: str, nodeId: str | None) -> None:
        if expression is None or expression.strip() == "":
            self.error(
                "MISSING_CORRELATION_KEY_EXPRESSION", f"Receive-event correlationKey.{field} is required", nodeId
            )
            return
        self._expression(
            classify_expression(expression),
            _problem(
                _ERROR,
                "INVALID_CORRELATION_KEY_EXPRESSION",
                f"Receive-event correlationKey.{field} is not valid EL: {expression}",
                nodeId,
            ),
            f"Receive-event correlationKey.{field}",
        )

    def _event_output_mappings(self, mappings: list[OutputMapping], nodeId: str | None) -> None:
        contextKeys: set[str] = set()
        for mapping in mappings:
            contextKey = mapping.context_key()
            if contextKey is None or contextKey.strip() == "":
                self.warning("MISSING_OUTPUT_CONTEXT_KEY", "Receive-event output mapping has no contextKey", nodeId)
                continue
            if contextKey in contextKeys:
                self.warning("DUPLICATE_OUTPUT_NAME", f"Duplicate output context key: {contextKey}", nodeId)
            contextKeys.add(contextKey)
            expression = mapping.expression()
            if expression is None or expression.strip() == "":
                self.warning(
                    "MISSING_OUTPUT_EXPRESSION",
                    f'Receive-event output mapping "{contextKey}" has no EL expression',
                    nodeId,
                )
                continue
            self._expression(
                classify_expression(expression),
                _problem(
                    _ERROR,
                    "INVALID_OUTPUT_EXPRESSION",
                    f'Receive-event output mapping "{contextKey}" is not valid EL: {expression}',
                    nodeId,
                ),
                f'Receive-event output mapping "{contextKey}"',
            )

    def _human_task(self, node: WorkflowNode) -> None:
        config = node.typed_config()
        assert isinstance(config, HumanTaskConfig)
        title = config.title()
        if title is not None and title.strip() != "":
            self._expression(
                classify_expression(title),
                _problem(
                    _WARNING, "INVALID_TASK_TITLE_EXPRESSION", f"Human task title is not valid EL: {title}", node.id
                ),
                "Human task title",
            )
        body = config.body()
        if body is not None and body.strip() != "":
            self._expression(
                classify_template(body),
                _problem(
                    _WARNING,
                    "INVALID_TASK_BODY_EXPRESSION",
                    "Human task body contains an invalid or unterminated ${...} expression",
                    node.id,
                ),
                "Human task body",
            )
        if "description" not in node.config:
            self.warning("MISSING_TASK_DESCRIPTION", "Human task node has no description", node.id)
        for name, expr in config.inputs().items():
            if expr is None or (isinstance(expr, str) and expr.strip() == ""):
                self.warning("EMPTY_TASK_INPUT_EXPRESSION", f'Human task input "{name}" has no EL expression', node.id)
        if config.wire.get("outputs") is None:
            self.warning("MISSING_TASK_OUTPUTS", "Human task node has no outputs defined", node.id)
        else:
            outputs = config.outputs()
            self._output_names(outputs, node.id)
            self._output_metadata(outputs, node.id)

    def _output_names(self, outputs: list[Field], nodeId: str | None) -> None:
        contextKeys: set[str | None] = set()
        for field in outputs:
            if field.name() is not None:
                contextKey = field.effective_context_key()
                if contextKey in contextKeys:
                    self.warning("DUPLICATE_OUTPUT_NAME", f"Duplicate output context key: {contextKey}", nodeId)
                contextKeys.add(contextKey)

    def _output_metadata(self, outputs: list[Field], nodeId: str | None) -> None:
        for field in outputs:
            name = field.name() if field.name() is not None else "(unnamed)"
            kind = field.type() if field.type().strip() != "" else "string"
            rawWidget = field.widget()
            widget = rawWidget if rawWidget is not None and rawWidget.strip() != "" else None
            if widget is not None and kind != "string":
                self.warning(
                    "WIDGET_TYPE_MISMATCH",
                    f'Output "{name}" declares widget "{widget}" but its type is "{kind}"; widget applies to '
                    "string outputs",
                    nodeId,
                )
            options = field.options()
            if widget == "select" and not options:
                self.warning(
                    "SELECT_MISSING_OPTIONS", f'Output "{name}" uses widget "select" but declares no options', nodeId
                )
            for option in options:
                value = option.value()
                if value is None or value.strip() == "":
                    self.warning(
                        "MALFORMED_OUTPUT_OPTION", f'Output "{name}" has a select option with no value', nodeId
                    )
            default = field.default_value()
            if default is not None and not _matches_type(default, kind):
                self.warning(
                    "DEFAULT_VALUE_TYPE_MISMATCH",
                    f'Output "{name}" default value does not match declared type "{kind}"',
                    nodeId,
                )

    # -- automated cycles (Tarjan SCC over the action-node subgraph) --------------------------------------

    def _automated_cycles(self) -> None:
        actionIds = {n.id for n in self.nodes if n.type is NodeType.ACTION and n.id is not None}
        index: dict[str, int] = {}
        lowlink: dict[str, int] = {}
        stack: list[str] = []
        onStack: set[str] = set()
        components: list[list[str]] = []

        def strong_connect(root: str) -> None:
            # Iterative form of Java's recursive strongConnect, visiting edges in the same order.
            work: list[tuple[str, int, bool]] = []

            def enter(nodeId: str) -> None:
                index[nodeId] = lowlink[nodeId] = len(index)
                stack.append(nodeId)
                onStack.add(nodeId)
                work.append((nodeId, 0, False))

            enter(root)
            while work:
                nodeId, position, selfLoop = work[-1]
                outgoing = self.index.outgoing(nodeId)
                if position < len(outgoing):
                    work[-1] = (nodeId, position + 1, selfLoop)
                    target = outgoing[position].target
                    if target is None or target not in actionIds:
                        continue
                    if target == nodeId:
                        work[-1] = (nodeId, position + 1, True)
                    if target not in index:
                        enter(target)
                    elif target in onStack:
                        lowlink[nodeId] = min(lowlink[nodeId], index[target])
                    continue
                work.pop()
                if work:
                    parent = work[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[nodeId])
                if lowlink[nodeId] == index[nodeId]:
                    component: list[str] = []
                    while True:
                        member = stack.pop()
                        onStack.discard(member)
                        component.append(member)
                        if member == nodeId:
                            break
                    if len(component) > 1 or selfLoop:
                        components.append(component)

        for node in self.nodes:
            if node.type is NodeType.ACTION and node.id is not None and node.id not in index:
                strong_connect(node.id)
        for component in components:
            members = set(component)
            representative = next((n.id for n in self.nodes if n.id in members), component[0])
            self.warning("AUTOMATED_CYCLE", "Cycle detected containing only action nodes", representative)

    # -- parallel structure -------------------------------------------------------------------------------

    def parallel_structure(self) -> None:
        if any(p.code in _STRUCTURAL_EDGE_CODES for p in self.problems):
            return
        for problem in analyze_parallel_regions(self.workflow).problems:
            self.error(problem.code, _PARALLEL_MESSAGES.get(problem.code, "Invalid parallel structure"), problem.nodeId)


def _matches_type(value: Any, kind: str) -> bool:
    if kind == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "object":
        return isinstance(value, Mapping) or (isinstance(value, Sequence) and not isinstance(value, str))
    return isinstance(value, str)
