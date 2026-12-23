"""Text template parsing, classification and rendering (ported from ``ui/src/simulation/textTemplate.test.ts``)."""

import math

import pytest

from apitomy_flow.expressions import (
    ExpressionError,
    TemplateSegment,
    classify_template,
    parse_template,
    render_template,
    resolve_expression,
)


def test_parse_splits_literals_and_expressions() -> None:
    assert parse_template("A ${context.x} B ${'}'} \\${lit} {x}") == (
        TemplateSegment("A ", False),
        TemplateSegment("context.x", True),
        TemplateSegment(" B ", False),
        TemplateSegment("'}'", True),
        TemplateSegment(" ${lit} {x}", False),
    )


def test_parse_nested_braces_and_escaped_quotes() -> None:
    assert parse_template("${ {'a': '\\'}'} }!") == (
        TemplateSegment("{'a': '\\'}'}", True),
        TemplateSegment("!", False),
    )
    assert parse_template("") == ()
    assert parse_template("$ {x} $") == (TemplateSegment("$ {x} $", False),)


@pytest.mark.parametrize("source", ["Hi ${context.x", "Hi ${ }", "${}", "${'}"])
def test_parse_rejects_unterminated_or_empty(source: str) -> None:
    with pytest.raises(ValueError):
        parse_template(source)


def test_classify() -> None:
    assert classify_template("# Title\n\n${context.a} and {braces}") == "supported"
    assert classify_template("Hi ${context.x") == "invalid"
    assert classify_template("Hi ${'a' +=}") == "invalid"
    assert classify_template("Hi ${context.items.stream().count()}") == "unsupported"
    assert classify_template("${context.a.b()} ${'a' +=}") == "invalid"


def test_render_scalars_and_null() -> None:
    values: dict[str, object] = {"a": 42, "b": None, "t": True, "f": False, "x": 2.5, "big": 1e21}
    assert render_template("${a}|${b}|${t}|${f}|${x}|${big}", lambda e: values[e]) == "42||true|false|2.5|1e+21"
    assert render_template("${n}${i}", lambda e: math.nan if e == "n" else -math.inf) == "NaN-Infinity"


def test_render_containers_as_compact_json() -> None:
    value = {"b": [1, 2.0, None, True, "é\n"], "a": {"x": math.inf}, "2": 0, "10": 1}
    rendered = render_template("${v}", lambda e: value)
    assert rendered == '{"2":0,"10":1,"b":[1,2,null,true,"é\\n"],"a":{"x":null}}'


def test_render_with_expression_evaluator() -> None:
    context = {"id": "X", "sev": "high", "tags": ["a"]}
    text = render_template(
        "## ${context.id}\n**${context.sev}** ${context.tags}", lambda e: resolve_expression(e, context)
    )
    assert text == '## X\n**high** ["a"]'


def test_render_propagates_evaluator_errors() -> None:
    with pytest.raises(ExpressionError):
        render_template("A ${context.s.deep}", lambda e: resolve_expression(e, {"s": "x"}))
