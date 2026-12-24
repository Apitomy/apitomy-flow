"""Node value resolution: inputs, recorded history inputs, result/output validation, and output mapping."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from .config import ActionConfig, Field, HumanTaskConfig, ReceiveEventConfig, StartConfig
from .errors import WorkflowError, WorkflowErrorPhase
from .expressions import resolve_expression
from .model import NodeType, WorkflowInstance, WorkflowNode
from .snapshots import require_finite, thaw
from .spi import NodeResult, NodeResultStatus

log = logging.getLogger(__name__)

_INPUT_TYPES = (NodeType.ACTION, NodeType.HUMAN_TASK)


def _blank(value: str | None) -> bool:
    return value is None or value.strip() == ""


def _authored_inputs(node: WorkflowNode) -> Mapping[str, Any]:
    if node.type not in _INPUT_TYPES:
        return {}
    config = node.typed_config()
    assert isinstance(config, ActionConfig | HumanTaskConfig)
    return config.inputs()


def _output_fields(node: WorkflowNode) -> list[Field]:
    if node.type not in _INPUT_TYPES:
        return []
    config = node.typed_config()
    assert isinstance(config, ActionConfig | HumanTaskConfig)
    return config.outputs()


def resolve_inputs(node: WorkflowNode, context: Mapping[str, object]) -> dict[str, object]:
    """Resolve ACTION/HUMAN_TASK inputs: strings are expressions, other values are literals.

    Blank expressions resolve to ``None``. Other node types resolve to an empty mapping.

    Raises:
        WorkflowError: phase ``INPUT_RESOLUTION`` with the failing ``field`` and ``expression``; a non-finite
            number at any depth is a failure.
    """
    resolved: dict[str, object] = {}
    for key, value in _authored_inputs(node).items():
        try:
            resolved[key] = resolve_expression(value, context) if isinstance(value, str) else value
            require_finite(resolved[key], key)
        except Exception as error:
            raise WorkflowError(
                WorkflowErrorPhase.INPUT_RESOLUTION,
                node.id,
                None,
                value if isinstance(value, str) else None,
                key,
                str(error),
                error,
            ) from error
    return resolved


def recorded_inputs(node: WorkflowNode, context: Mapping[str, object]) -> dict[str, object] | None:
    """Return the inputs recorded in history for ``node``, or ``None`` when nothing is recorded.

    START records its declared inputs present in ``context``. ACTION/HUMAN_TASK resolve their inputs
    quietly: a resolution failure records ``None`` here and is reported only by execution resolution.
    """
    if node.type == NodeType.START:
        config = node.typed_config()
        assert isinstance(config, StartConfig)
        fields = config.inputs()
        if not fields:
            return None
        values: dict[str, object] = {}
        for field in fields:
            name = field.name()
            if name is not None and name in context:
                values[name] = context[name]
        return values
    if node.type in _INPUT_TYPES:
        if not _authored_inputs(node):
            return None
        try:
            return resolve_inputs(node, context)
        except WorkflowError:
            return None
    return None


def _render_output(output: Mapping[Any, Any]) -> str:
    try:
        return str(thaw(output))
    except Exception:
        log.debug("Rendering node output for a diagnostic failed", exc_info=True)
        return "<output unavailable>"


def validate_result(node: WorkflowNode, result: NodeResult | None) -> WorkflowError | None:
    """Diagnose a malformed or FAILED result; return ``None`` when the result is acceptable.

    Event data may hold non-finite numbers, because only its mapped values are stored: :func:`merge_output`
    checks those.
    """
    if result is None or not isinstance(result.status, NodeResultStatus):
        return WorkflowError(
            WorkflowErrorPhase.RESULT_VALIDATION,
            node.id,
            None,
            None,
            "result" if result is None else "status",
            "Node result and status must not be null",
        )
    output = result.output
    if output is not None and (not isinstance(output, Mapping) or any(not isinstance(k, str) for k in output)):
        return WorkflowError(
            WorkflowErrorPhase.RESULT_VALIDATION,
            node.id,
            None,
            None,
            "output",
            "Node result output keys must be non-null strings",
        )
    if result.status is NodeResultStatus.FAILED:
        detail = "" if output is None else ": " + _render_output(output)
        return WorkflowError(WorkflowErrorPhase.EXECUTION, node.id, None, None, None, "Node returned FAILED" + detail)
    if node.type is not NodeType.RECEIVE_EVENT:
        try:
            require_finite(output, "output")
        except ValueError as error:
            return WorkflowError(WorkflowErrorPhase.RESULT_VALIDATION, node.id, None, None, "output", str(error))
    return None


def validate_outputs(node: WorkflowNode, output: Mapping[str, object] | None) -> WorkflowError | None:
    """Check required declared outputs (by original name, before renaming); explicit ``None`` is missing."""
    for field in _output_fields(node):
        name = field.name()
        if field.required() and (output is None or output.get(name) is None):  # type: ignore[arg-type]
            return WorkflowError(
                WorkflowErrorPhase.OUTPUT_VALIDATION, node.id, None, None, name, f"Missing required output: {name}"
            )
    return None


def merge_output(
    instance: WorkflowInstance, node: WorkflowNode, output: Mapping[str, object] | None
) -> Mapping[str, object] | None:
    """Return the values ``node``'s ``output`` contributes to the workflow context.

    RECEIVE_EVENT evaluates every mapping against the same pre-merge context with ``output`` as the event
    and returns the mapped values only if all succeed (no mappings yield an empty result). Other nodes
    rename declared outputs to their effective context keys, preserving undeclared outputs and ``None``.

    Raises:
        WorkflowError: phase ``OUTPUT_MAPPING`` with the failing ``field`` (context key) and ``expression``;
            a non-finite number at any depth is a failure.
    """
    if node.type == NodeType.RECEIVE_EVENT:
        config = node.typed_config()
        assert isinstance(config, ReceiveEventConfig)
        context: Mapping[str, object] = instance.context if instance.context is not None else {}
        event: Mapping[str, object] = output if output is not None else {}
        mapped: dict[str, object] = {}
        for mapping in config.outputs():
            key = mapping.context_key()
            expression = mapping.expression()
            if key is None or expression is None or _blank(key) or _blank(expression):
                continue
            try:
                mapped[key] = resolve_expression(expression, context, event)
                require_finite(mapped[key], key)
            except Exception as error:
                raise WorkflowError(
                    WorkflowErrorPhase.OUTPUT_MAPPING, node.id, None, expression, key, str(error), error
                ) from error
        return mapped
    return context_keys(node, output)


def context_keys(node: WorkflowNode, output: Mapping[str, object] | None) -> Mapping[str, object] | None:
    """Rename declared outputs to their effective context keys; later output keys win on collision."""
    if not output:
        return output
    renames: dict[str, str | None] = {}
    for field in _output_fields(node):
        name = field.name()
        if name is not None and name != field.effective_context_key():
            renames[name] = field.effective_context_key()
    if not renames:
        return output
    return {renames.get(key, key): value for key, value in output.items()}  # type: ignore[misc]
