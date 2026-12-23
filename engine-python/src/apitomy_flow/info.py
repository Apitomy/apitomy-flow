"""Parked-node introspection records and human-task presentation (titles, bodies, correlation key text).

Ports Java ``ActionInfo``, ``HumanTaskInfo``, ``ReceiveEventInfo``, ``WaitInfo``, ``OutputDefinition``,
``OutputOption`` and ``EventOutputMapping`` plus ``WorkflowEngine.taskTitle``/``taskBody``. Records are frozen;
their ``to_dict`` methods produce the camelCase observation shapes of the conformance protocol. Template and
scalar text uses browser rendering (containers as compact JSON; Java's container text is a recorded deviation).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .config import ActionConfig, Field, HumanTaskConfig, ReceiveEventConfig, WaitConfig
from .expressions import parse_template, resolve_expression
from .expressions.coercion import is_array
from .expressions.templates import render_value
from .model import WorkflowNode
from .snapshots import OwnedMap, freeze, freeze_map, thaw
from .temporal import Duration, EventLookback

log = logging.getLogger("apitomy_flow.engine")


def _blank(value: str | None) -> bool:
    return value is None or value.strip() == ""


def _duration_text(duration: Duration | None) -> str | None:
    return None if duration is None else str(duration)


@dataclass(frozen=True, slots=True)
class OutputOption:
    """A selectable option of a human-task output."""

    label: str | None
    value: str | None

    def to_dict(self) -> dict[str, Any]:
        """Wire/observation shape."""
        return {"label": self.label, "value": self.value}


@dataclass(frozen=True, slots=True)
class OutputDefinition:
    """Metadata describing an output a host is expected to produce."""

    name: str | None
    type: str | None
    required: bool
    label: str | None = None
    description: str | None = None
    widget: str | None = None
    default_value: object = None
    options: tuple[OutputOption, ...] | None = None
    context_key: str | None = None

    def effective_context_key(self) -> str | None:
        """The context key, falling back to the name when absent or blank."""
        return self.name if _blank(self.context_key) else self.context_key

    def to_dict(self) -> dict[str, Any]:
        """Wire/observation shape."""
        return {
            "name": self.name,
            "type": self.type,
            "required": self.required,
            "label": self.label,
            "description": self.description,
            "widget": self.widget,
            "defaultValue": thaw(self.default_value),
            "options": None if self.options is None else [o.to_dict() for o in self.options],
            "contextKey": self.context_key,
        }


@dataclass(frozen=True, slots=True)
class EventOutputMapping:
    """A receive-event output mapping (context key and expression)."""

    context_key: str | None
    expression: str | None

    def to_dict(self) -> dict[str, Any]:
        """Wire/observation shape."""
        return {"contextKey": self.context_key, "expression": self.expression}


@dataclass(frozen=True, slots=True)
class ActionInfo:
    """A parked (PENDING) action: resolved inputs and declared outputs."""

    node_id: str | None
    node_name: str | None
    action_type: str | None
    resolved_inputs: Mapping[str, object]
    expected_outputs: tuple[OutputDefinition, ...]

    def to_dict(self) -> dict[str, Any]:
        """Observation shape."""
        return {
            "nodeId": self.node_id,
            "nodeName": self.node_name,
            "actionType": self.action_type,
            "resolvedInputs": thaw(self.resolved_inputs),
            "expectedOutputs": [o.to_dict() for o in self.expected_outputs],
        }


@dataclass(frozen=True, slots=True)
class HumanTaskInfo:
    """A parked human task: inputs, effective output metadata, resolved title/body/assignees, and timeout.

    Empty ``assignees`` means the host default; the engine does not interpret the values.
    """

    node_id: str | None
    node_name: str | None
    description: str | None
    inputs: Mapping[str, object]
    outputs: tuple[OutputDefinition, ...]
    title: str | None
    body: str | None
    assignees: tuple[str, ...] = ()
    timeout: Duration | None = None

    def to_dict(self) -> dict[str, Any]:
        """Observation shape."""
        return {
            "nodeId": self.node_id,
            "nodeName": self.node_name,
            "description": self.description,
            "inputs": thaw(self.inputs),
            "outputs": [o.to_dict() for o in self.outputs],
            "title": self.title,
            "body": self.body,
            "assignees": list(self.assignees),
            "timeout": _duration_text(self.timeout),
        }


@dataclass(frozen=True, slots=True)
class ReceiveEventInfo:
    """A parked receive-event node: matching metadata, lookback, subscription key, and timeout."""

    node_id: str | None
    node_name: str | None
    event_type: str | None
    match_expressions: tuple[str, ...]
    output_mappings: tuple[EventOutputMapping, ...] = ()
    lookback: EventLookback = field(default=EventLookback.RUN_START)
    subscription_key: str | None = None
    timeout: Duration | None = None

    def to_dict(self) -> dict[str, Any]:
        """Observation shape (durations in ``java.time.Duration`` canonical text)."""
        return {
            "nodeId": self.node_id,
            "nodeName": self.node_name,
            "eventType": self.event_type,
            "matchExpressions": list(self.match_expressions),
            "outputMappings": [m.to_dict() for m in self.output_mappings],
            "lookback": {"mode": self.lookback.mode.value, "duration": _duration_text(self.lookback.duration)},
            "subscriptionKey": self.subscription_key,
            "timeout": _duration_text(self.timeout),
        }


@dataclass(frozen=True, slots=True)
class WaitInfo:
    """A parked wait node and its parsed duration (``None`` when absent or invalid)."""

    node_id: str | None
    node_name: str | None
    duration: Duration | None

    def to_dict(self) -> dict[str, Any]:
        """Observation shape."""
        return {"nodeId": self.node_id, "nodeName": self.node_name, "duration": _duration_text(self.duration)}


type NodeInfo = ActionInfo | HumanTaskInfo | ReceiveEventInfo | WaitInfo


# ---------------------------------------------------------------------------------------------- presentation


def key_text(value: object) -> str | None:
    """Correlation-key text: ``None`` stays ``None``; other values use browser scalar rendering."""
    return None if value is None else render_value(value)


def task_title(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> str | None:
    """Resolve a human-task title expression; blank, failing, or null titles fall back to the node name."""
    expression = config.title()
    if _blank(expression):
        return node.name
    try:
        value = resolve_expression(expression, context)
        return node.name if value is None else render_value(value)
    except Exception as error:
        log.warning("Title expression failed for human task %s; using the node name: %s", node.id, error)
        return node.name


def task_body(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> str | None:
    """Render a human-task body template as raw Markdown.

    Missing/blank bodies and unparsable templates fall back to the description; each failing or null
    expression renders as an empty string.
    """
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


def history_body(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> str | None:
    """Body captured in history at entry: only configured (non-blank) bodies are recorded."""
    return None if _blank(config.body()) else task_body(node, config, context)


def task_assignees(node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]) -> tuple[str, ...]:
    """Resolve assignee expressions to text, in authored order.

    An entry that fails or yields ``None``, an object or an array is dropped and logged.
    """
    resolved: list[str] = []
    for expression in config.assignees():
        try:
            value = resolve_expression(expression, context)
            if value is None or isinstance(value, Mapping) or is_array(value):
                log.warning(
                    "Assignee expression for human task %s yielded no scalar value; dropping it: %s",
                    node.id,
                    expression,
                )
                continue
            resolved.append(render_value(value))
        except Exception as error:
            log.warning("Assignee expression failed for human task %s; dropping it: %s", node.id, error)
    return tuple(resolved)


def history_assignees(
    node: WorkflowNode, config: HumanTaskConfig, context: Mapping[str, object]
) -> tuple[str, ...] | None:
    """Assignees captured in history at entry: only configured (non-empty) lists are recorded."""
    return task_assignees(node, config, context) if config.assignees() else None


# --------------------------------------------------------------------------------------------- info builders


def human_task_output(output: Field) -> OutputDefinition:
    """Effective human-task output metadata: label and widget defaults applied, blank context key dropped."""
    name = output.name()
    kind = output.type()
    label = output.label()
    widget = output.widget()
    if _blank(widget):
        widget = {"number": "number", "boolean": "checkbox", "object": "textarea"}.get(kind, "text")
    contextKey = output.context_key()
    options = None
    if output.wire.get("options") is not None:
        options = tuple(OutputOption(o.label(), o.value()) for o in output.options())
    return OutputDefinition(
        name,
        kind,
        output.required(),
        name if _blank(label) else label,
        output.description(),
        widget,
        freeze(output.default_value()),
        options,
        None if _blank(contextKey) else contextKey,
    )


def action_info(node: WorkflowNode, config: ActionConfig, inputs: Mapping[str, object]) -> ActionInfo:
    """Action info with declared outputs (name, type, required, non-blank context key only)."""
    outputs = tuple(
        OutputDefinition(
            o.name(), o.type(), o.required(), context_key=None if _blank(o.context_key()) else o.context_key()
        )
        for o in config.outputs()
    )
    return ActionInfo(node.id, node.name, config.action_type(), _owned(inputs), outputs)


def human_task_info(
    node: WorkflowNode, config: HumanTaskConfig, inputs: Mapping[str, object], context: Mapping[str, object]
) -> HumanTaskInfo:
    """Human-task info resolved against the current context."""
    return HumanTaskInfo(
        node.id,
        node.name,
        config.description(),
        _owned(inputs),
        tuple(human_task_output(o) for o in config.outputs()),
        task_title(node, config, context),
        task_body(node, config, context),
        task_assignees(node, config, context),
        positive_duration(config.timeout(), "human-task"),
    )


def receive_event_info(
    node: WorkflowNode, config: ReceiveEventConfig, context: Mapping[str, object]
) -> ReceiveEventInfo:
    """Receive-event info; a failing subscription-key expression yields a ``None`` key."""
    subscriptionKey = None
    key = config.correlation_key()
    if key is not None:
        try:
            subscriptionKey = key_text(resolve_expression(key.subscription_key(), context))
        except Exception as error:
            log.warning("Correlation subscription key expression failed: %s", error)
    return ReceiveEventInfo(
        node.id,
        node.name,
        config.event_type(),
        tuple(config.match()),
        tuple(EventOutputMapping(o.context_key(), o.expression()) for o in config.outputs()),
        config.parsed_lookback(),
        subscriptionKey,
        positive_duration(config.timeout()),
    )


def wait_info(node: WorkflowNode, config: WaitConfig) -> WaitInfo:
    """Wait info; an invalid duration is logged and reported as ``None``."""
    duration = None
    text = config.duration()
    if text is not None:
        try:
            duration = Duration.parse(text)
        except Exception as error:
            log.warning("Invalid wait duration '%s': %s", text, error)
    return WaitInfo(node.id, node.name, duration)


def positive_duration(text: str | None, kindName: str = "receive-event") -> Duration | None:
    """Parse a node timeout; absent, invalid, zero, or negative durations yield ``None``."""
    if text is None:
        return None
    try:
        duration = Duration.parse(text)
    except Exception as error:
        log.warning("Invalid %s timeout '%s': %s", kindName, text, error)
        return None
    return None if duration.is_zero() or duration.is_negative() else duration


def _owned(values: Mapping[str, object]) -> OwnedMap:
    owned = freeze_map(values)
    assert owned is not None
    return owned
