"""Receive-event correlation: event-type matching, correlation keys, and match predicates.

Matching is read-only: it never mutates an instance or delivers the event. Expression failures are logged and
reported as a non-match (or a ``None`` key), mirroring Java ``WorkflowEngine``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from .config import ReceiveEventConfig
from .expressions import evaluate_condition, resolve_expression
from .info import key_text
from .model import NodeType, WorkflowNode

log = logging.getLogger(__name__)

_EMPTY: Mapping[str, object] = {}


def receive_event_config(node: WorkflowNode | None) -> ReceiveEventConfig | None:
    """The typed config of a receive-event node, or ``None`` for any other (or missing) node."""
    if node is None or node.type is not NodeType.RECEIVE_EVENT:
        return None
    config = node.typed_config()
    assert isinstance(config, ReceiveEventConfig)
    return config


def event_key(config: ReceiveEventConfig, event: Mapping[str, object] | None) -> str | None:
    """Evaluate the correlation event key against ``event`` with an empty context.

    Returns ``None`` when there is no correlation key or the expression fails or yields ``None``.
    """
    key = config.correlation_key()
    if key is None:
        return None
    try:
        return key_text(resolve_expression(key.event_key(), _EMPTY, event if event is not None else _EMPTY))
    except Exception as error:
        log.warning("Correlation event key expression failed: %s", error, exc_info=True)
        return None


def matches(config: ReceiveEventConfig, context: Mapping[str, object], event: Mapping[str, object]) -> bool:
    """Whether ``event`` matches a parked receive-event node's type, correlation key, and every predicate.

    The event ``type`` must be a string equal to the configured type; a correlation key requires equal
    non-``None`` subscription (context) and event (event-only scope) keys; every match expression must be true.
    """
    expectedType = config.event_type()
    actualType = event.get("type")
    if expectedType is None or not isinstance(actualType, str) or actualType != expectedType:
        return False
    key = config.correlation_key()
    if key is not None:
        try:
            subscriptionKey = key_text(resolve_expression(key.subscription_key(), context))
            eventKey = key_text(resolve_expression(key.event_key(), _EMPTY, event))
        except Exception as error:
            log.warning("Correlation key expression failed: %s", error, exc_info=True)
            return False
        if subscriptionKey is None or subscriptionKey != eventKey:
            return False
    for expression in config.match():
        try:
            if not evaluate_condition(expression, context, event):
                return False
        except Exception as error:
            log.warning("Event match expression failed: %s", error, exc_info=True)
            return False
    return True
