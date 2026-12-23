"""Data-driven smoke run of the shared TCK expression/template inputs against the Python evaluator.

Reads ``conformance/tck/v1`` directly and applies the ``python-runtime-v1`` expectations (base plus Python
variants) for ``expression`` and ``template`` commands only.
Expressions go through the public API. This is a local development check with minimal
assertion logic; the independent three-adapter runner (``tools/tck``) remains the authority.
"""

import math
from typing import Any

import pytest
from tck_support import applicable_cases, check, pointer, profile_assertions

from apitomy_flow import ExpressionError, evaluate_condition, resolve_expression, validate_expression
from apitomy_flow.expressions import classify_expression, classify_template, parse_template, render_template


def _applicable_cases() -> list[Any]:
    return applicable_cases(("expression", "template"))


def _typed(value: object) -> dict[str, Any]:
    if isinstance(value, float) and not math.isfinite(value):
        return {
            "kind": "nonFinite",
            "value": "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity"),
        }
    return {"kind": "json", "value": value}


def _observe(command: dict[str, Any]) -> dict[str, Any]:
    source: str = command["source"]
    context = command.get("context", {})
    if command["op"] == "expression":
        found = validate_expression(source)
        classification = {"syntax": "invalid"}.get(found[0].category, found[0].category) if found else "supported"
        assert classify_expression(source) == classification  # the workflow validator's classifier must agree
        observation: dict[str, Any] = {"classification": classification}
        try:
            value = resolve_expression(source, context=context, event=command.get("event"))
            observation["value"] = _typed(value)
            observation["condition"] = evaluate_condition(source, context=context, event=command.get("event"))
        except ExpressionError as error:
            observation["error"] = {"category": "expression", "expression": error.expression, "message": str(error)}
        return observation
    observation = {"classification": classify_template(source)}
    try:
        segments = parse_template(source)
    except ValueError as error:
        observation["text"] = None
        observation["error"] = {"category": "template-syntax", "message": str(error)}
        return observation
    observation["segments"] = [{"kind": "expression" if s.expression else "literal", "text": s.text} for s in segments]
    try:
        observation["text"] = render_template(source, lambda e: resolve_expression(e, context=context))
    except ExpressionError as error:
        observation["text"] = None
        observation["error"] = {"category": "expression", "expression": error.expression, "message": str(error)}
    return observation


@pytest.mark.parametrize(("case", "commands"), _applicable_cases())
def test_tck_case(case: dict[str, Any], commands: dict[str, dict[str, Any]]) -> None:
    assertions = profile_assertions(case)
    observations = {commandId: _observe(command) for commandId, command in commands.items()}
    checked = [a for a in assertions if a["at"] in observations]
    assert checked, "case has expression/template commands but no Python assertions on them"
    for assertion in checked:
        check(pointer(observations[assertion["at"]], assertion["path"]), assertion)


def test_corpus_has_expression_cases() -> None:
    cases = _applicable_cases()
    assert len(cases) >= 70
    assert any(str(c.id).startswith("template.") for c in cases)
