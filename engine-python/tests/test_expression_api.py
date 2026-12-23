"""The public expression API: boundary behavior around the engine's own evaluator.

Evaluation semantics are covered by the shared TCK corpus, which ``test_expression_tck.py`` and the TCK adapter
run through these same functions; this module covers only what is specific to the Python API.
"""

import copy
import json
import math
from typing import Any

import pytest

import apitomy_flow
from apitomy_flow import (
    ExpressionError,
    ExpressionProblem,
    WorkflowEngine,
    evaluate_condition,
    freeze,
    resolve_expression,
    validate_expression,
    workflow_from_dict,
)
from apitomy_flow import expressions as internal
from apitomy_flow.validation import validate_workflow


def test_exported_from_the_package_root() -> None:
    names = {"ExpressionError", "ExpressionProblem", "evaluate_condition", "resolve_expression", "validate_expression"}
    assert names <= set(apitomy_flow.__all__)
    assert ExpressionError is internal.ExpressionError


@pytest.mark.parametrize("blank", [None, "", "  \t\n"])
def test_blank_expressions(blank: str | None) -> None:
    assert evaluate_condition(blank) is True
    assert resolve_expression(blank) is None
    assert validate_expression(blank) == ()


def test_event_filter() -> None:
    expression = "event.type == 'x' && event.payload.value < context.limit"
    event = {"type": "x", "payload": {"value": 99}}
    assert evaluate_condition(expression, context={"limit": 100}, event=event) is True
    assert evaluate_condition(expression, context={"limit": 99}, event=event) is False


@pytest.mark.parametrize("expression", ["1", "'true'", "null"])
def test_condition_is_true_only_for_a_boolean_true(expression: str) -> None:
    assert evaluate_condition(expression) is False


def test_omitted_context_is_empty_and_omitted_event_is_null() -> None:
    assert resolve_expression("context.missing") is None
    assert resolve_expression("event == null") is True
    assert resolve_expression("event.type") is None
    assert evaluate_condition("event.type == 'x'") is False
    assert evaluate_condition("event.type != 'x'") is True


@pytest.mark.parametrize(
    ("expression", "category"),
    [("context.a ==", "syntax"), ("[1, 2]", "unsupported"), ("x -> x", "unsupported"), ("'a'.b", "evaluation")],
)
def test_both_functions_raise_the_categorized_error(expression: str, category: str) -> None:
    for call in (evaluate_condition, resolve_expression):
        with pytest.raises(ExpressionError) as info:
            call(expression)
        assert (info.value.category, info.value.expression) == (category, expression)


def test_result_is_detached_and_inputs_are_not_mutated() -> None:
    context: dict[str, Any] = {"order": {"lines": [{"sku": "a"}]}}
    event: dict[str, Any] = {"tags": ["t"]}
    before = copy.deepcopy((context, event))
    order: Any = resolve_expression("context.order", context=context)
    tags: Any = resolve_expression("event.tags", event=event)
    order["lines"][0]["sku"] = "changed"
    tags.append("changed")
    assert (context, event) == before


def test_containers_from_engine_snapshots_are_plain_json() -> None:
    context: Any = freeze({"order": {"lines": [1, {"a": None}]}})
    value = resolve_expression("context.order", context=context)
    assert type(value) is dict
    assert json.dumps(value) == '{"lines": [1, {"a": null}]}'


def test_non_finite_and_opaque_values_pass_through() -> None:
    host = object()
    assert resolve_expression("1 / 0") == math.inf
    assert resolve_expression("context.host", context={"host": host}) is host
    nested: Any = resolve_expression("context.map", context={"map": {"host": host}})
    assert nested["host"] is host


def _cyclic() -> list[Any]:
    value: list[Any] = []
    value.append(value)
    return value


def _deep() -> list[Any]:
    value: list[Any] = []
    for _ in range(100_000):
        value = [value]
    return value


@pytest.mark.parametrize("value", [_cyclic(), _deep()], ids=["cyclic", "deep"])
def test_cyclic_or_too_deep_values_raise_the_categorized_error(value: list[Any]) -> None:
    context = {"value": value}
    calls = [(resolve_expression, "context.value"), (resolve_expression, "context.value == 'a'")]
    for call, expression in [*calls, (evaluate_condition, "context.value == 'a'")]:
        with pytest.raises(ExpressionError) as info:
            call(expression, context=context)
        assert (info.value.category, info.value.expression) == ("evaluation", expression)
    assert resolve_expression("context.value.length", context=context) == 1


def test_validation_distinguishes_malformed_from_unsupported() -> None:
    (malformed,) = validate_expression("context.a ==")
    assert isinstance(malformed, ExpressionProblem)
    assert (malformed.code, malformed.category) == ("INVALID_EXPRESSION", "syntax")
    assert malformed.expression == "context.a ==" and malformed.message
    (unsupported,) = validate_expression("x -> x")
    assert (unsupported.code, unsupported.category) == ("UNSUPPORTED_EXPRESSION_DIALECT", "unsupported")


def test_validation_only_parses() -> None:
    assert validate_expression("context.a < 1 && event.b") == ()
    assert validate_expression("null.a") == ()
    assert validate_expression("other.name") == ()  # unknown root: found by evaluation, as in the workflow validator


@pytest.mark.parametrize("expression", ["context.a == 1", "context.a ==", "x -> x", "context.f()", "1 @ 2", "é"])
def test_validation_agrees_with_the_workflow_validator(expression: str) -> None:
    workflow = workflow_from_dict(
        {
            "id": "w",
            "name": "W",
            "nodes": [
                {"id": "s", "type": "start", "name": "S", "config": {}},
                {"id": "e", "type": "end", "name": "E", "config": {}},
            ],
            "edges": [{"id": "x", "source": "s", "target": "e", "condition": expression}],
        }
    )
    expected = {"INVALID_CONDITION": "INVALID_EXPRESSION"}
    relevant = {"INVALID_CONDITION", "UNSUPPORTED_EXPRESSION_DIALECT"}
    reported = [expected.get(p.code, p.code) for p in validate_workflow(workflow) if p.code in relevant]
    assert [p.code for p in validate_expression(expression)] == reported


def test_engine_method_and_public_function_agree() -> None:
    context = {"a": "40"}
    assert WorkflowEngine().resolve_expression("context.a + 2", context) == 42
    assert resolve_expression("context.a + 2", context=context) == 42
