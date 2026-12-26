"""Lazy evaluation of a parsed expression over the ``context``/``event`` JSON scope.

Only JSON navigation is available: mappings by string key, sequences by numeric position (plus ``length``).
Reading a property or index of ``null`` yields ``null``.
Host objects are opaque values; their attributes, methods, and items are never accessed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any
from typing import Literal as Only

from apitomy_flow.expressions import coercion as c
from apitomy_flow.expressions.coercion import CoercionError
from apitomy_flow.expressions.lexer import ExpressionError, ExpressionSyntax, SyntaxFailure
from apitomy_flow.expressions.parser import (
    Binary,
    Conditional,
    Identifier,
    Index,
    Literal,
    Node,
    Property,
    Unary,
    parse,
)


class _Unbound(Enum):
    EVENT = "event"


#: Marks a scope without an ``event`` bean: reading it raises, whereas a ``null`` event is read as ``null``.
_NO_EVENT: Only[_Unbound.EVENT] = _Unbound.EVENT
Event = Mapping[str, object] | None | Only[_Unbound.EVENT]


class Scope:
    """The root beans visible to an expression."""

    __slots__ = ("context", "event")

    def __init__(self, context: Mapping[str, object] | None, event: Event) -> None:
        """Bind ``context`` and the optional ``event`` payload."""
        self.context = context
        self.event = event


def evaluate(node: Node, scope: Scope) -> object:
    """Evaluate ``node``; failures raise :class:`CoercionError` with a browser-style message."""
    match node:
        case Literal(value):
            return value
        case Identifier(name):
            if name == "context":
                return scope.context
            if name == "event" and scope.event is not _NO_EVENT:
                return scope.event
            available = "only 'context' is" if scope.event is _NO_EVENT else "only 'context' and 'event' are"
            raise CoercionError(f"Unknown identifier '{name}' ({available} available)")
        case Property(base, name):
            return _property(evaluate(base, scope), name)
        case Index(base, index):
            target = evaluate(base, scope)
            # As in Jakarta EL, the index of a null base is not evaluated
            return None if target is None else _index(target, evaluate(index, scope))
        case Unary("-", Literal(int() as number)) if number >= c.MAX_SAFE_INTEGER:
            return -number  # a large negative literal is exact, unlike arithmetic
        case Unary(op, operand):
            value = evaluate(operand, scope)
            if op == "empty":
                return c.is_empty(value)
            if op == "!":
                return not c.to_boolean(value)
            return c.normalize_number(-c.to_number(value))
        case Conditional(condition, yes, no):
            return evaluate(yes if c.to_boolean(evaluate(condition, scope)) else no, scope)
        case Binary(op, left, right):
            return _binary(op, left, right, scope)
    raise CoercionError(f"Unsupported node {node!r}")


def _property(base: object, name: str) -> object:
    if base is None:
        return None
    if c.is_object(base):
        return _lookup(base, name)  # type: ignore[arg-type]
    if c.is_array(base):
        return _element(base, name)  # type: ignore[arg-type]
    raise CoercionError(f"Cannot read property '{name}' of a {c.type_name(base)}")


def _index(base: object, index: object) -> object:
    if index is None:
        return None
    if c.is_array(base):
        position = c.array_position(index)
        items: Sequence[Any] = base  # type: ignore[assignment]
        return items[position] if position is not None and position < len(items) else None
    if c.is_object(base):
        return _lookup(base, c.index_key(index))  # type: ignore[arg-type]
    raise CoercionError(f"Cannot index a {c.type_name(base)}")


def _lookup(base: Mapping[Any, Any], key: str) -> object:
    return base.get(key)


def _element(base: Sequence[Any], name: str) -> object:
    if name == "length":
        return len(base)
    return None


def _binary(op: str, leftNode: Node, rightNode: Node, scope: Scope) -> object:
    if op == "&&":
        return c.to_boolean(evaluate(leftNode, scope)) and c.to_boolean(evaluate(rightNode, scope))
    if op == "||":
        return c.to_boolean(evaluate(leftNode, scope)) or c.to_boolean(evaluate(rightNode, scope))
    left = evaluate(leftNode, scope)
    right = evaluate(rightNode, scope)
    if op == "==":
        return c.el_equals(left, right)
    if op == "!=":
        return not c.el_equals(left, right)
    if op == "<":
        return c.el_compare(left, right) < 0
    if op == ">":
        return c.el_compare(left, right) > 0
    if op == "<=":
        return left is right if left is None or right is None else c.el_compare(left, right) <= 0
    if op == ">=":
        return left is right if left is None or right is None else c.el_compare(left, right) >= 0
    if op == "+=":
        return c.concat_operand(left) + c.concat_operand(right)
    a, b = c.to_number(left), c.to_number(right)
    if op == "+":
        result = a + b
    elif op == "-":
        result = a - b
    elif op == "*":
        result = a * b
    elif op == "/":
        result = c.divide(a, b)
    elif op == "%":
        result = c.remainder(a, b)
    else:
        raise CoercionError(f"Unsupported operator '{op}'")
    return c.normalize_number(result)


def _parse(source: str) -> Node:
    try:
        return parse(source)
    except SyntaxFailure as failure:
        raise ExpressionError(source, "unsupported" if failure.unsupported else "syntax", str(failure)) from None


def classify_expression(source: str | None) -> ExpressionSyntax:
    """Classify ``source`` without evaluating it; blank or ``None`` is ``supported``."""
    if source is None or source.strip(c.JS_WHITESPACE) == "":
        return "supported"
    try:
        parse(source)
    except SyntaxFailure as failure:
        return "unsupported" if failure.unsupported else "invalid"
    return "supported"


def resolve_expression(source: str | None, context: Mapping[str, object], event: Event = _NO_EVENT) -> object:
    """Resolve ``source`` to its raw value; blank or ``None`` resolves to ``None``.

    The entire expression is parsed first; only the branches selected at run time are evaluated. Without an
    ``event`` argument the expression has no ``event`` root, as in edge conditions, inputs and titles.

    :raises ExpressionError: with category ``syntax``, ``unsupported`` or ``evaluation``
    """
    if source is None or source.strip(c.JS_WHITESPACE) == "":
        return None
    ast = _parse(source)
    try:
        return evaluate(ast, Scope(context, event))
    except CoercionError as error:
        raise ExpressionError(source, "evaluation", str(error)) from None


def evaluate_condition(source: str | None, context: Mapping[str, object], event: Event = _NO_EVENT) -> bool:
    """Evaluate a routing condition: blank is ``True``; otherwise only a genuine boolean ``True`` result is true.

    :raises ExpressionError: when the expression cannot be parsed or evaluated
    """
    if source is None or source.strip(c.JS_WHITESPACE) == "":
        return True
    return resolve_expression(source, context, event) is True
