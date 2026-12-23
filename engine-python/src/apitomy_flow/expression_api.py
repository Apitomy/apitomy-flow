"""Public expression API: evaluate, resolve, and validate workflow expressions outside a workflow run.

A thin boundary over :mod:`apitomy_flow.expressions`, the evaluator the engine itself uses, so a host's event
filter or preview behaves exactly like the same text in a workflow definition.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

from . import expressions
from .expressions import ExpressionError
from .expressions.coercion import JS_WHITESPACE, is_array, is_object
from .expressions.lexer import SyntaxFailure
from .expressions.parser import parse
from .snapshots import JsonValue


@dataclass(frozen=True, slots=True)
class ExpressionProblem:
    """Why an expression cannot be used, as found by parsing it.

    ``category`` is the :class:`ExpressionError` category that evaluating the expression would raise.
    """

    code: Literal["INVALID_EXPRESSION", "UNSUPPORTED_EXPRESSION_DIALECT"]
    category: Literal["syntax", "unsupported"]
    expression: str
    message: str


def evaluate_condition(
    expression: str | None,
    *,
    context: Mapping[str, object] | None = None,
    event: Mapping[str, object] | None = None,
) -> bool:
    """Evaluate a condition with the semantics of edge conditions and receive-event ``match`` expressions.

    A blank or ``None`` expression is ``True`` (no condition). Otherwise only a boolean ``true`` result is
    ``True``; other values, such as ``1`` or ``'true'``, are not coerced. An omitted ``context`` is empty and an
    omitted ``event`` is ``null``. Reading a property or index of ``null`` yields ``null``.

    Raises:
        ExpressionError: with category ``syntax``, ``unsupported`` or ``evaluation``.
    """
    try:
        return expressions.evaluate_condition(expression, {} if context is None else context, event)
    except RecursionError:
        raise _too_deep(expression) from None


def resolve_expression(
    expression: str | None,
    *,
    context: Mapping[str, object] | None = None,
    event: Mapping[str, object] | None = None,
) -> JsonValue:
    """Resolve an expression to its value; a blank or ``None`` expression resolves to ``None``.

    Objects and arrays are returned as new ``dict`` and ``list`` values, detached from the inputs. The result is
    JSON when the inputs are, except that arithmetic such as division by zero can yield a non-finite float.
    Opaque host objects found in the inputs are returned by reference. ``context`` and ``event`` default as in
    :func:`evaluate_condition`.

    Raises:
        ExpressionError: with category ``syntax``, ``unsupported`` or ``evaluation``; a cyclic value, which cannot
            be copied, is an ``evaluation`` failure.
    """
    try:
        value = expressions.resolve_expression(expression, {} if context is None else context, event)
        return cast(JsonValue, _detach(value))
    except RecursionError:
        raise _too_deep(expression) from None


def validate_expression(expression: str | None) -> tuple[ExpressionProblem, ...]:
    """Parse an expression without evaluating it; an empty result means it is usable (blank and ``None`` are).

    ``INVALID_EXPRESSION`` marks malformed text; the workflow validator reports the same finding under a code
    naming the location, such as ``INVALID_CONDITION``. ``UNSUPPORTED_EXPRESSION_DIALECT`` marks syntax outside
    the subset, which only the Java engine can judge. Failures that depend on evaluation, including root names
    other than ``context`` and ``event``, are not reported.
    """
    if expression is None or expression.strip(JS_WHITESPACE) == "":
        return ()
    try:
        parse(expression)
    except SyntaxFailure as failure:
        if failure.unsupported:
            return (ExpressionProblem("UNSUPPORTED_EXPRESSION_DIALECT", "unsupported", expression, str(failure)),)
        return (ExpressionProblem("INVALID_EXPRESSION", "syntax", expression, str(failure)),)
    return ()


def _too_deep(expression: str | None) -> ExpressionError:
    return ExpressionError(expression or "", "evaluation", "Recursion limit exceeded: a value is cyclic or too deep")


def _detach(value: Any) -> Any:
    """Copy containers into plain ones, keeping every other value (unlike ``thaw``, which rejects non-JSON)."""
    if is_object(value):
        return {key: _detach(element) for key, element in value.items()}
    if is_array(value):
        return [_detach(element) for element in value]
    return value
