"""Browser-compatible expression semantics (ported from ``ui/src/simulation/elEvaluator.test.ts``)."""

import math
import time
from typing import Any

import pytest

from apitomy_flow.expressions import (
    ExpressionError,
    classify_expression,
    evaluate_condition,
    resolve_expression,
)
from apitomy_flow.snapshots import freeze


def cond(source: str | None, context: dict[str, Any] | None = None, event: dict[str, Any] | None = None) -> bool:
    """Evaluate a condition against plain dictionaries."""
    return evaluate_condition(source, context or {}, event)


def res(source: str | None, context: dict[str, Any] | None = None, event: dict[str, Any] | None = None) -> object:
    """Resolve an expression against plain dictionaries."""
    return resolve_expression(source, context or {}, event)


# --- parity with ConditionEvaluatorTest / elEvaluator.test.ts ------------------------------------------------


@pytest.mark.parametrize("source", [None, "", "   "])
def test_blank_condition_is_true_and_resolves_null(source: str | None) -> None:
    assert cond(source) is True
    assert res(source) is None


def test_equality_nested_and_numeric() -> None:
    assert cond("context.status == 'active'", {"status": "active"}) is True
    assert cond("context.status == 'inactive'", {"status": "active"}) is False
    assert cond("context.result.status == 'affected'", {"result": {"status": "affected"}}) is True
    assert cond("context.score > 80", {"score": 85}) is True
    assert cond("context.score > 90", {"score": 85}) is False


def test_boolean_logic_and_keywords() -> None:
    ctx = {"a": True, "b": False, "score": 85}
    assert cond("context.a && !context.b", ctx) is True
    assert cond("context.a && context.b", ctx) is False
    assert cond("context.a and not context.b", ctx) is True
    assert cond("context.a or context.b", ctx) is True
    assert cond("context.score gt 80", ctx) is True
    assert cond("context.score lt 80", ctx) is False
    assert cond("context.score eq 85", ctx) is True
    assert cond("context.score ne 85", ctx) is False
    assert cond("context.score ge 85 and context.score le 85", ctx) is True


def test_missing_key_is_null() -> None:
    assert cond("context.missing != null", {"key": "value"}) is False
    assert res("context.missing") is None


@pytest.mark.parametrize("source", ["this is not valid EL !!!", "this is not valid !!!"])
def test_invalid_expression_raises_syntax_error(source: str) -> None:
    with pytest.raises(ExpressionError) as info:
        cond(source)
    assert info.value.category == "syntax"
    assert info.value.expression == source


def test_context_and_event_scope() -> None:
    ctx = {"repository": "apitomy/axiom", "prNumber": 42}
    event = {"repository": "apitomy/axiom", "action": "merged", "pull_request": {"number": 42}}
    assert cond("event.repository == context.repository", ctx, event) is True
    assert cond("event.action == 'merged'", ctx, event) is True
    assert cond("event.action == 'closed'", ctx, event) is False
    assert cond("event.pull_request.number == context.prNumber", ctx, event) is True
    assert res("event") is None


def test_parsed_json_navigation() -> None:
    payload = {
        "repository": "apitomy/flow",
        "pull_request": {"number": 42, "author": {"login": "alice"}, "merged": True},
        "labels": ["bug", "urgent"],
    }
    ctx = {"eventPayload": payload}
    assert cond("context.eventPayload.pull_request.author.login == 'alice'", ctx) is True
    assert cond("context.eventPayload.pull_request.merged", ctx) is True
    assert cond("context.eventPayload.labels[0] == 'bug'", ctx) is True
    assert cond("context.eventPayload.labels[1] == 'urgent'", ctx) is True
    with pytest.raises(ExpressionError):
        cond("context.eventPayload.labels.0 == 'bug'", ctx)


def test_owned_snapshots_are_navigable() -> None:
    ctx = freeze({"list": [{"k": "v"}], "map": {"a": 1}})
    assert isinstance(ctx, dict) is False
    assert resolve_expression("context.list[0].k", ctx) == "v"  # type: ignore[arg-type]
    assert resolve_expression("empty context.map", ctx) is False  # type: ignore[arg-type]


def test_resolve_returns_raw_values() -> None:
    assert res("context.name", {"name": "Alice"}) == "Alice"
    assert res("context.loan.amount", {"loan": {"amount": 50000}}) == 50000
    obj = {"a": [1]}
    assert res("context.o", {"o": obj}) is obj


# --- Python traps -------------------------------------------------------------------------------------------


def test_routing_requires_boolean_true() -> None:
    assert evaluate_condition("1", {}) is False
    assert evaluate_condition("'true'", {}) is False
    assert evaluate_condition("true", {}) is True
    assert cond("context.name", {"name": "Alice"}) is False


def test_remainder_uses_browser_sign_rule() -> None:
    assert resolve_expression("-5 % 2", {}) == -1
    assert res("5 mod -2") == 1
    assert res("10 mod 3") == 1


def test_numeric_boolean_coercion_is_rejected() -> None:
    with pytest.raises(ExpressionError):
        resolve_expression("1 ? 'yes' : 'no'", {})
    for source in ["1 == true", "-true", "!1", "true + 1", "1 && true", "true < false"]:
        with pytest.raises(ExpressionError) as info:
            res(source)
        assert info.value.category == "evaluation"


def test_booleans_from_context_are_not_numbers() -> None:
    with pytest.raises(ExpressionError):
        res("context.flag + 1", {"flag": True})
    assert res("context.flag == 'TRUE'", {"flag": True}) is True


# --- arithmetic and numeric boundary ------------------------------------------------------------------------


def test_arithmetic() -> None:
    assert res("context.a + context.b", {"a": 2, "b": 3}) == 5
    assert res("context.a * 2", {"a": 4}) == 8
    assert res("10 div 4") == 2.5
    assert res("10 / 5") == 2
    assert type(res("10 / 5")) is int
    assert res("0.1 + 0.2") == 0.30000000000000004
    assert res("-null") == 0
    assert res("null + null") == 0
    assert res("'40' + 2") == 42


def test_zero_division_and_non_finite() -> None:
    assert res("1 / 0") == math.inf
    assert res("-1 / 0") == -math.inf
    assert math.isnan(res("0 / 0"))  # type: ignore[arg-type]
    assert math.isnan(res("5 % 0"))  # type: ignore[arg-type]
    assert res("5 % (1/0)") == 5
    assert res("1e400") == math.inf
    assert res("(0/0) == (0/0)") is False
    assert res("(0/0) <= 1") is True  # browser comparator quirk: NaN orders as equal
    assert res("(0/0) < 1") is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("'0x10'", 16),
        ("'0X1f'", 31),
        ("'0b101'", 5),
        ("'0o17'", 15),
        ("' 12 '", 12),
        ("'\\t12\\n'", 12),
        ("'1e3'", 1000),
        ("'-1.5'", -1.5),
        ("'+.5'", 0.5),
        ("'5.'", 5),
        ("''", 0),
        ("'   '", 0),
        ("'Infinity'", math.inf),
        ("'-Infinity'", -math.inf),
    ],
)
def test_numeric_string_coercion(text: str, expected: float) -> None:
    assert res(f"{text} + 0") == expected


@pytest.mark.parametrize("text", ["'1_0'", "'-0x10'", "'inf'", "'nan'", "'0x'", "'.'", "'1e'", "'abc'", "'\\u0085'"])
def test_numeric_string_rejection(text: str) -> None:
    with pytest.raises(ExpressionError):
        res(f"{text} + 0")


@pytest.mark.parametrize("source", ["context.s + 0", "context.s > 1", "context.items[context.s]"])
def test_long_non_numeric_string_is_coerced_in_linear_time(source: str) -> None:
    ctx = {"s": "1" * 20_000 + "x", "items": [1]}
    started = time.perf_counter()
    if source.startswith("context.items"):
        assert res(source, ctx) is None  # an unmatched array index resolves to null
    else:
        with pytest.raises(ExpressionError) as caught:
            res(source, ctx)
        assert caught.value.category == "evaluation"
    # Takes about a millisecond when linear; quadratic backtracking takes several seconds.
    assert time.perf_counter() - started < 1


def test_non_breaking_space_is_js_whitespace() -> None:
    assert res("context.s + 0", {"s": "\u00a012\u3000"}) == 12
    with pytest.raises(ExpressionError):
        res("context.s + 0", {"s": "\x1c12"})


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("1e21 += ''", "1e+21"),
        ("1e20 += ''", "100000000000000000000"),
        ("1e-7 += ''", "1e-7"),
        ("0.000001 += ''", "0.000001"),
        ("(0.1 + 0.2) += ''", "0.30000000000000004"),
        ("1.5e300 += ''", "1.5e+300"),
        ("-0 += ''", "0"),
        ("(0/0) += ''", "NaN"),
        ("(-1/0) += ''", "-Infinity"),
        ("2.50 += ''", "2.5"),
        ("true += 1", "true1"),
        ("'a' += 'b' += 'c'", "abc"),
        ("1 + 2 += 3", "33"),
    ],
)
def test_concatenation_uses_browser_number_text(source: str, expected: str) -> None:
    assert res(source) == expected


def test_concatenation_rejects_null_and_containers() -> None:
    with pytest.raises(ExpressionError):
        res("'a' += null")
    with pytest.raises(ExpressionError):
        res("'a' += context.l", {"l": [1]})


def test_arithmetic_on_large_integers_uses_binary64() -> None:
    big = 2**53 + 1
    assert res("context.n", {"n": big}) == big
    assert res("context.n + 0", {"n": big}) == 2**53
    assert res("-context.n", {"n": big}) == -(2**53)


# --- large integers -----------------------------------------------------------------------------------------

ID = 1234567890123456789


@pytest.mark.parametrize(
    ("left", "right", "order"),
    [
        (ID, ID, 0),
        (ID, ID + 1, -1),
        (-ID, -ID - 1, 1),
        (2**53, 2**53 + 1, -1),
        pytest.param(10**400, 10**400 + 1, -1, id="400-digits"),
        pytest.param(10**5000, 10**5000 + 1, -1, id="5000-digits"),
        # Text of a whole number is compared exactly too, on either side
        (ID, str(ID), 0),
        (ID, str(ID + 1), -1),
        (2**63 - 1, str(2**63), -1),
        (2**64, f" +00{2**64} ", 0),
        (-ID, str(-ID - 1), 1),
        (ID, hex(ID), 0),
        (ID, hex(ID + 1), -1),
        pytest.param(1, "1" * 20_000, -1, id="long-text"),
        pytest.param(-1, "-" + "1" * 20_000, 1, id="long-negative-text"),
        pytest.param(ID, "0" * 20_000 + str(ID), 0, id="leading-zeros"),
        # Other numbers are binary64, as in Java
        (ID, float(ID), 0),
        (ID + 1, float(ID), 0),
        (ID + 1, f"{ID}.0", 0),
        pytest.param(10**400, 1e308, 1, id="above-binary64"),
    ],
)
def test_large_integers_compare_exactly(left: object, right: object, order: int) -> None:
    for a, b, expected in [(left, right, order), (right, left, -order)]:
        ctx = {"a": a, "b": b}
        assert res("context.a == context.b", ctx) is (expected == 0)
        assert res("context.a != context.b", ctx) is (expected != 0)
        assert res("context.a < context.b", ctx) is (expected < 0)
        assert res("context.a > context.b", ctx) is (expected > 0)
        assert res("context.a <= context.b", ctx) is (expected <= 0)
        assert res("context.a >= context.b", ctx) is (expected >= 0)


def test_large_integer_literals_are_exact() -> None:
    ctx = {"n": ID, "m": -ID}
    assert res(f"context.n == {ID}", ctx) is True
    assert res(f"context.n == {ID + 1}", ctx) is False
    assert res(f"context.m == -{ID}", ctx) is True
    assert res(f"context.m == -{ID + 1}", ctx) is False
    assert res("context.n == 9007199254740992", {"n": 2**53 + 1}) is False
    assert res("context.n == -9007199254740992", {"n": str(-(2**53) - 1)}) is False
    # A rounded number is not compared exactly
    assert res("context.n + 0 == context.n", {"n": 2**53 + 1}) is True
    assert res("context.n == 9007199254740993.0", {"n": 2**53 + 1}) is True
    assert res(f"{ID} += ''") == str(ID)
    assert res("1" * 5000 + " > 1") is True
    assert res("1.0 += ''") == "1"
    with pytest.raises(ExpressionError):
        res("-true")


def test_large_integers_render_exactly() -> None:
    ctx = {"n": ID, "m": -ID, "u": 2**64, "o": {str(ID): "x"}}
    assert res("'#' += context.n += context.m += context.u", ctx) == f"#{ID}-{ID}{2**64}"
    assert res("context.o[context.n]", ctx) == "x"


@pytest.mark.parametrize(
    "source",
    [
        "context.n += ''",
        "context.o[context.n]",
        "context.n == context.s",
        "context.n < context.s",
        "context.s > context.n",
    ],
)
def test_enormous_integers_fail_as_expression_errors(source: str) -> None:
    ctx = {"n": 10**100_000, "s": "1" * 100_000, "o": {}}
    started = time.perf_counter()
    with pytest.raises(ExpressionError, match="out of range") as caught:
        res(source, ctx)
    assert caught.value.category == "evaluation"
    assert time.perf_counter() - started < 1


# --- equality, comparison, empty ----------------------------------------------------------------------------


def test_equality_coercion() -> None:
    assert cond("context.score == '85'", {"score": 85}) is True
    assert cond("context.score == '86'", {"score": 85}) is False
    assert res("null == null") is True
    assert res("null == 0") is False
    assert res("'true' == true") is True
    assert res("'yes' == false") is True
    assert res("context.l == '1,2'", {"l": [1, 2]}) is True
    assert res("context.o == '[object Object]'", {"o": {"a": 1}}) is True
    ctx = {"l": [1], "m": [1]}
    assert res("context.l == context.l", ctx) is True
    assert res("context.l == context.m", ctx) is False


def test_relational_comparison() -> None:
    assert cond("context.n >= 10", {"n": 10}) is True
    assert cond("context.n <= 9", {"n": 10}) is False
    for op in ["<", ">", "<=", ">="]:
        assert cond(f"context.missing {op} 5") is False
    assert res("'abc' < 'abd'") is True
    assert res("'10' < 9") is False
    assert res("'B' < 'a'") is True
    # UTF-16 code unit ordering: U+FFFF sorts after the surrogate pair for U+1F600.
    assert res("'\uffff' < '\U0001f600'") is False
    with pytest.raises(ExpressionError):
        res("'a' < 1")
    with pytest.raises(ExpressionError):
        res("context.a < context.b", {"a": {}, "b": {}})


def test_empty_operator() -> None:
    assert cond("empty context.missing") is True
    assert cond("empty context.list", {"list": []}) is True
    assert cond("empty context.list", {"list": [1]}) is False
    assert cond("empty context.str", {"str": ""}) is True
    assert cond("empty context.str", {"str": "x"}) is False
    assert cond("empty context.m", {"m": {}}) is True
    assert res("empty 0") is False
    assert res("empty false") is False


# --- precedence and laziness --------------------------------------------------------------------------------


def test_precedence() -> None:
    ctx = {"a": 1, "b": 2, "c": 3}
    assert cond("(context.a + context.b) == context.c", ctx) is True
    assert cond("context.a + context.b == context.c", ctx) is True
    assert cond("context.a == 1 || context.b == 99 && context.c == 99", ctx) is True
    assert res("2 + 3 * 4") == 14
    assert res("10 - 2 - 3") == 5
    assert res("-2 * -3") == 6
    assert res("not empty context.x") is False
    assert res("'a' += 'b' == 'ab'") is True
    assert res("true ? false ? 1 : 2 : 3") == 2
    assert res("false ? 1 : true ? 2 : 3") == 2
    assert res("true || false ? 'y' : 'n'") == "y"


def test_lazy_evaluation() -> None:
    assert res("true ? 1 : context.s.deep", {"s": "x"}) == 1
    assert res("false && context.s.deep", {"s": "x"}) is False
    assert res("true || context.s.deep", {"s": "x"}) is True
    with pytest.raises(ExpressionError):
        res("false ? 1 : context.s.deep", {"s": "x"})


@pytest.mark.parametrize("source", ["true ? 1 : (", "false && (1 +", "true || ]", "true ? 1 : 'open"])
def test_malformed_lazy_arms_are_invalid(source: str) -> None:
    assert classify_expression(source) == "invalid"
    with pytest.raises(ExpressionError) as info:
        res(source)
    assert info.value.category == "syntax"


# --- property and index access ------------------------------------------------------------------------------


def test_index_coercion() -> None:
    ctx = {"l": [10, 20], "o": {"1": "one", "true": "t", "null": "n"}, "s": "abc"}
    assert res("context.l['1']", ctx) == 20
    assert res("context.l[true]", ctx) == 20
    assert res("context.l[null]", ctx) is None
    assert res("context.l[1.5]", ctx) is None
    assert res("context.l[-1]", ctx) is None
    assert res("context.l[5]", ctx) is None
    assert res("context.l['x']", ctx) is None
    assert res("context.l.length", ctx) == 2
    assert res("context.o[1]", ctx) == "one"
    assert res("context.o[1.0]", ctx) == "one"
    assert res("context.o[true]", ctx) == "t"
    assert res("context.o[null]", ctx) is None
    assert res("context.s[null]", ctx) is None
    assert res("context.map['a-b']", {"map": {"a-b": "hit"}}) == "hit"
    for source in ["context.s[0]", "context.s.length", "context.n.x", "context.n[0]"]:
        with pytest.raises(ExpressionError) as info:
            res(source, {**ctx, "n": 1})
        assert info.value.category == "evaluation"


def test_reading_from_null_yields_null() -> None:
    ctx = {"none": None, "l": [1]}
    deep = ["context.missing.a", "context.missing.a.b", "context.missing[0]", "context.missing['k']"]
    for source in [*deep, "context.none.a", "context.l[9].x", "null.a", "event.type", "event['type']"]:
        assert res(source, ctx) is None, source
    assert res("context.missing[1 == true]", ctx) is None  # the index of a null base is not evaluated
    assert cond("context.missing.a == true", ctx) is False
    assert cond("context.missing.a != true", ctx) is True
    with pytest.raises(ExpressionError):
        res("'a' += context.missing.a", ctx)


def test_event_is_unknown_without_an_event_argument() -> None:
    for source in ["event", "event.type", "event.type != 'x'"]:
        with pytest.raises(ExpressionError) as info:
            resolve_expression(source, {})
        assert info.value.category == "evaluation"
    assert resolve_expression("event == null", {}, None) is True


def test_unicode_bracket_keys_and_strings() -> None:
    assert res("context['café']", {"café": 42}) == 42
    assert res("event['变量']", {}, {"变量": 7}) == 7
    assert res("'naïve'") == "naïve"


def test_prototype_members_are_not_exposed() -> None:
    assert res("context.o.toString", {"o": {}}) is None
    assert res("context.o['__class__']", {"o": {}}) is None
    assert res("context.o.keys", {"o": {}}) is None


def test_opaque_host_objects_are_not_traversable() -> None:
    class Bean:
        name = "secret"

    bean = Bean()
    assert res("context.b", {"b": bean}) is bean
    with pytest.raises(ExpressionError):
        res("context.b.name", {"b": bean})
    with pytest.raises(ExpressionError):
        res("context.b['name']", {"b": bean})
    assert res("empty context.b", {"b": bean}) is False


def test_unknown_identifier_is_an_evaluation_error() -> None:
    assert classify_expression("foo.bar") == "supported"
    with pytest.raises(ExpressionError) as info:
        res("foo.bar")
    assert info.value.category == "evaluation"


def test_string_escapes() -> None:
    assert res("'a\\nb'") == "a\nb"
    assert res('"it\\\'s"') == "it's"
    assert res("'x\\qy'") == "xqy"


# --- classification -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [None, "", "context.status == 'active'", "context.a && context.b", "foo", "'{}' += 'x->y'", "$x", "_a1"],
)
def test_supported(source: str | None) -> None:
    assert classify_expression(source) == "supported"


@pytest.mark.parametrize(
    "source",
    [
        "this is not valid !!!",
        "context.status == 'unterminated",
        "context.(bad)",
        "context.a &&",
        "'a' +=",
        "1e",
        "1e+",
        "context.l[0",
        "true ? 1",
        "a | b",
        "a & b",
        "#{x}",
        "1abc",
        "context.5",
    ],
)
def test_invalid(source: str) -> None:
    assert classify_expression(source) == "invalid"


@pytest.mark.parametrize(
    "source",
    [
        "context.items.size()",
        "Math:max(1, 2)",
        "[1, 2]",
        "{1, 2}",
        "{'a': 1}",
        "x -> x + 1",
        "x = 1",
        "x = 1; x",
        "context.café",
        "context.变量",
        "true ? 1 : context.café",
        "a ? b : c : d",
    ],
)
def test_unsupported(source: str) -> None:
    assert classify_expression(source) == "unsupported"
    with pytest.raises(ExpressionError) as info:
        res(source)
    assert info.value.category == "unsupported"
    assert info.value.expression == source


def test_error_message_names_expression() -> None:
    with pytest.raises(ExpressionError) as info:
        res("context.n.x", {"n": 1})
    assert str(info.value).startswith('Failed to evaluate expression "context.n.x": ')


# --- review fixes: negative zero, overflow, nesting depth ---------------------------------------------------


def test_negative_zero_keeps_its_sign() -> None:
    assert res("1 / -0") == -math.inf
    assert res("1 / (0 * -1)") == -math.inf
    negativeZero = res("-null")
    assert isinstance(negativeZero, float) and negativeZero == 0 and math.copysign(1.0, negativeZero) < 0
    assert res("-0 += ''") == "0"
    assert type(res("0 * 1")) is int


def test_float_overflow_is_infinite() -> None:
    assert res("1e308 * 10") == math.inf
    assert res("-1e308 * 10") == -math.inf


@pytest.mark.parametrize(
    "source",
    ["(" * 5000 + "1" + ")" * 5000, "-" * 5000 + "1", "1" + " + 1" * 5000, "true ? " * 3000 + "1" + " : 2" * 3000],
)
def test_deep_nesting_is_invalid_not_a_crash(source: str) -> None:
    assert classify_expression(source) == "invalid"
    with pytest.raises(ExpressionError) as info:
        res(source)
    assert info.value.category == "syntax"


def test_reasonable_nesting_is_supported() -> None:
    assert res("(" * 40 + "1" + ")" * 40) == 1
    assert res("1" + " + 1" * 150) == 151
