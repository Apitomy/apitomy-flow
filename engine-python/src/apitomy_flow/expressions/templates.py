"""Text templates mixing literal text with ``${...}`` expressions (human-task bodies).

Parsing mirrors the engine's ``TextTemplate`` and the browser's ``parseTextTemplate``: quotes and nested
braces inside an expression are skipped when finding its closing brace, and ``\\${`` yields a literal ``${``.
Rendering follows the browser: null renders empty, booleans lowercase, numbers as JavaScript ``String``, and
JSON containers as compact ``JSON.stringify`` text.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from apitomy_flow.expressions import coercion as c
from apitomy_flow.expressions.evaluator import classify_expression
from apitomy_flow.expressions.lexer import ExpressionSyntax


@dataclass(frozen=True, slots=True)
class TemplateSegment:
    """Literal text, or (when ``expression``) an expression source without its ``${}`` delimiters."""

    text: str
    expression: bool


def parse_template(source: str) -> tuple[TemplateSegment, ...]:
    """Split ``source`` into ordered segments; raises :class:`ValueError` for unterminated/empty expressions."""
    segments: list[TemplateSegment] = []
    literal: list[str] = []
    i = 0
    while i < len(source):
        ch = source[i]
        if ch == "\\" and source.startswith("${", i + 1):
            literal.append("${")
            i += 3
        elif ch == "$" and source.startswith("{", i + 1):
            end = _expression_end(source, i + 2)
            expression = source[i + 2 : end].strip(c.JS_WHITESPACE)  # browser String.trim(); Java trims <= U+0020
            if expression == "":
                raise ValueError(f"Empty expression at offset {i}")
            if literal:
                segments.append(TemplateSegment("".join(literal), False))
                literal = []
            segments.append(TemplateSegment(expression, True))
            i = end + 1
        else:
            literal.append(ch)
            i += 1
    if literal:
        segments.append(TemplateSegment("".join(literal), False))
    return tuple(segments)


def _expression_end(source: str, start: int) -> int:
    depth = 0
    quote = ""
    i = start
    while i < len(source):
        ch = source[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            if depth == 0:
                return i
            depth -= 1
        i += 1
    raise ValueError(f"Unterminated expression starting at offset {start - 2}")


def classify_template(source: str) -> ExpressionSyntax:
    """``invalid`` if unparseable or any expression is invalid, else ``unsupported`` if any is, else supported."""
    try:
        segments = parse_template(source)
    except ValueError:
        return "invalid"
    classes = {classify_expression(s.text) for s in segments if s.expression}
    if "invalid" in classes:
        return "invalid"
    return "unsupported" if "unsupported" in classes else "supported"


def render_template(source: str, evaluator: Callable[[str], object]) -> str:
    """Render ``source``, replacing each expression with the text of ``evaluator(expression)``.

    Evaluator exceptions propagate; callers apply their own fallback policy.
    """
    parts: list[str] = []
    for segment in parse_template(source):
        if segment.expression:
            parts.append(render_value(evaluator(segment.text)))
        else:
            parts.append(segment.text)
    return "".join(parts)


def render_value(value: object) -> str:
    """Browser text for one value: null→'', containers→compact JSON, scalars→JavaScript ``String``."""
    if value is None:
        return ""
    if c.is_array(value) or c.is_object(value):
        return _json(value)
    if isinstance(value, bool | str) or c.is_number(value):
        return c.js_string(value)
    raise TypeError(f"Cannot render a {c.type_name(value)} as template text")


def _json(value: object) -> str:
    """``JSON.stringify`` for JSON values: compact, non-finite→null, integer-like keys ordered first."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if c.is_number(value):
        if isinstance(value, float) and not math.isfinite(value):
            return "null"
        return c.number_to_string(value)  # type: ignore[arg-type]
    if isinstance(value, str):
        return _quote(value)
    if c.is_array(value):
        return "[" + ",".join(_json(item) for item in value) + "]"  # type: ignore[attr-defined]
    if c.is_object(value):
        keys = [str(key) for key in value]  # type: ignore[attr-defined]
        indexKeys = sorted((k for k in keys if c.is_array_index_key(k)), key=int)
        ordered = indexKeys + [k for k in keys if not c.is_array_index_key(k)]
        return "{" + ",".join(_quote(k) + ":" + _json(value[k]) for k in ordered) + "}"  # type: ignore[index]
    raise TypeError(f"Cannot render a {c.type_name(value)} as JSON")


_SHORT_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _quote(text: str) -> str:
    out = ['"']
    for ch in text:
        if ch in _SHORT_ESCAPES:
            out.append(_SHORT_ESCAPES[ch])
        elif ch < " " or "\ud800" <= ch <= "\udfff":
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)
