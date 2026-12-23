"""Typed, lossless views over authored node configuration.

Views keep the raw wire mapping (including absent keys, explicit nulls, and extension fields) and apply
defaults only in accessors. Wrong types raise :class:`ValueError` instead of being coerced.
Mirrors Java ``NodeConfig``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from .snapshots import OwnedMap, freeze
from .temporal import EventLookback

if TYPE_CHECKING:
    from .model import WorkflowNode


def _snapshot(value: Mapping[str, Any] | None) -> OwnedMap:
    frozen = freeze({} if value is None else value)
    if not isinstance(frozen, OwnedMap):
        raise ValueError("Expected config object")
    return frozen


def _text(wire: Mapping[str, Any], key: str) -> str | None:
    value = wire.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ValueError(f"{key} must be a string")


def _object(value: object) -> OwnedMap:
    if value is None:
        return _snapshot(None)
    if not isinstance(value, Mapping):
        raise ValueError("Expected config object")
    for key in value:
        if not isinstance(key, str):
            raise ValueError("Expected string key")
    return _snapshot(value)


def _list(wire: Mapping[str, Any], key: str) -> list[Any]:
    value = wire.get(key)
    if value is None:
        return []
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise ValueError(f"{key} must be a list")
    return list(value)


def _records[T](wire: Mapping[str, Any], key: str, factory: Callable[[Mapping[str, Any]], T]) -> list[T]:
    result: list[T] = []
    for value in _list(wire, key):
        if value is None:
            raise ValueError(f"{key} entries must be objects")
        result.append(factory(_object(value)))
    return result


class _View:
    """Base for views holding an owned wire mapping."""

    __slots__ = ("wire",)

    wire: OwnedMap

    def __init__(self, wire: Mapping[str, Any] | None) -> None:
        """Snapshot ``wire`` (``None`` becomes an empty mapping)."""
        self.wire = _snapshot(wire)

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and isinstance(other, _View) and self.wire == other.wire

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.wire!r})"


class Option(_View):
    """A selectable option of a field."""

    def label(self) -> str | None:
        """Option label."""
        return _text(self.wire, "label")

    def value(self) -> str | None:
        """Option value."""
        return _text(self.wire, "value")


class Field(_View):
    """An input/output field definition."""

    def name(self) -> str | None:
        """Field name."""
        return _text(self.wire, "name")

    def type(self) -> str:
        """Declared type, defaulting to ``"string"``."""
        value = _text(self.wire, "type")
        return "string" if value is None else value

    def required(self) -> bool:
        """Whether the field is required; only a real boolean is accepted."""
        value = self.wire.get("required")
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        raise ValueError("required must be a boolean")

    def context_key(self) -> str | None:
        """Authored context key, if any."""
        return _text(self.wire, "contextKey")

    def effective_context_key(self) -> str | None:
        """Context key, falling back to the name when absent or blank."""
        key = self.context_key()
        return self.name() if key is None or key.strip() == "" else key

    def label(self) -> str | None:
        """Display label."""
        return _text(self.wire, "label")

    def description(self) -> str | None:
        """Description."""
        return _text(self.wire, "description")

    def widget(self) -> str | None:
        """Widget hint."""
        return _text(self.wire, "widget")

    def default_value(self) -> object:
        """Raw default value (``None`` when absent)."""
        return self.wire.get("defaultValue")

    def options(self) -> list[Option]:
        """Selectable options."""
        return _records(self.wire, "options", Option)


class OutputMapping(_View):
    """A receive-event output mapping."""

    def context_key(self) -> str | None:
        """Target context key."""
        return _text(self.wire, "contextKey")

    def expression(self) -> str | None:
        """Source expression."""
        return _text(self.wire, "expression")


class CorrelationKey(_View):
    """Receive-event correlation key configuration."""

    def subscription_key(self) -> str | None:
        """Subscription-side key expression."""
        return _text(self.wire, "subscriptionKey")

    def event_key(self) -> str | None:
        """Event-side key expression."""
        return _text(self.wire, "eventKey")


class StartConfig(_View):
    """Start node configuration."""

    def inputs(self) -> list[Field]:
        """Declared workflow inputs."""
        return _records(self.wire, "inputs", Field)


class EndConfig(_View):
    """End node configuration."""


class ActionConfig(_View):
    """Action node configuration."""

    def action_type(self) -> str | None:
        """Action type identifier."""
        return _text(self.wire, "actionType")

    def inputs(self) -> OwnedMap:
        """Input expression map."""
        return _object(self.wire.get("inputs"))

    def outputs(self) -> list[Field]:
        """Output definitions."""
        return _records(self.wire, "outputs", Field)


class HumanTaskConfig(_View):
    """Human-task node configuration."""

    def title(self) -> str | None:
        """Title template."""
        return _text(self.wire, "title")

    def description(self) -> str | None:
        """Description."""
        return _text(self.wire, "description")

    def body(self) -> str | None:
        """Body template."""
        return _text(self.wire, "body")

    def assignees(self) -> list[str]:
        """Assignee expressions (a literal is quoted); empty when absent."""
        result: list[str] = []
        for value in _list(self.wire, "assignees"):
            if not isinstance(value, str):
                raise ValueError("config.assignees entries must be strings")
            result.append(value)
        return result

    def timeout(self) -> str | None:
        """Raw timeout duration text."""
        return _text(self.wire, "timeout")

    def inputs(self) -> OwnedMap:
        """Input expression map."""
        return _object(self.wire.get("inputs"))

    def outputs(self) -> list[Field]:
        """Output definitions."""
        return _records(self.wire, "outputs", Field)


class ReceiveEventConfig(_View):
    """Receive-event node configuration."""

    def event_type(self) -> str | None:
        """Event type."""
        return _text(self.wire, "eventType")

    def match(self) -> list[str]:
        """Match expressions."""
        result: list[str] = []
        for value in _list(self.wire, "match"):
            if not isinstance(value, str):
                raise ValueError("config.match entries must be strings")
            result.append(value)
        return result

    def outputs(self) -> list[OutputMapping]:
        """Event output mappings."""
        return _records(self.wire, "outputs", OutputMapping)

    def timeout(self) -> str | None:
        """Raw timeout duration text."""
        return _text(self.wire, "timeout")

    def lookback(self) -> str | None:
        """Raw lookback text."""
        return _text(self.wire, "lookback")

    def parsed_lookback(self) -> EventLookback:
        """Parsed lookback (defaults to run-start)."""
        return EventLookback.parse(self.lookback())

    def correlation_key(self) -> CorrelationKey | None:
        """Correlation key, or ``None`` when absent/null."""
        value = self.wire.get("correlationKey")
        return None if value is None else CorrelationKey(_object(value))


class WaitConfig(_View):
    """Wait node configuration."""

    def duration(self) -> str | None:
        """Raw duration text."""
        return _text(self.wire, "duration")


type NodeConfig = StartConfig | EndConfig | ActionConfig | HumanTaskConfig | ReceiveEventConfig | WaitConfig
"""Any typed node configuration view."""


def config_for(node: WorkflowNode) -> NodeConfig:
    """Return the typed configuration view for ``node`` based on its type.

    Raises:
        ValueError: if the node has no type.
    """
    from .model import NodeType

    views: dict[NodeType, type[NodeConfig]] = {
        NodeType.START: StartConfig,
        NodeType.END: EndConfig,
        NodeType.ACTION: ActionConfig,
        NodeType.HUMAN_TASK: HumanTaskConfig,
        NodeType.RECEIVE_EVENT: ReceiveEventConfig,
        NodeType.WAIT: WaitConfig,
    }
    if node.type is None:
        raise ValueError("node type is required for a typed config")
    return views[node.type](node.config)
