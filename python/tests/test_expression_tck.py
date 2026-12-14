"""Data-driven smoke run of the shared TCK expression/template inputs against the Python evaluator.

Reads ``conformance/tck/v1`` directly and applies the ``python-runtime-v1`` expectations (base plus Python
variants) for ``expression`` and ``template`` commands only. This is a local development check with minimal
assertion logic; the independent three-adapter runner (``tools/tck``) remains the authority.
"""

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

from apitomy_flow.expressions import (
    ExpressionError,
    classify_expression,
    classify_template,
    evaluate_condition,
    parse_template,
    render_template,
    resolve_expression,
)

TCK = Path(__file__).resolve().parents[2] / "conformance" / "tck" / "v1"
PROFILE = "python-runtime-v1"
_MISSING = object()


def _applicable_cases() -> list[Any]:
    profiles = json.loads((TCK / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    capabilities = profiles[PROFILE]["capabilities"]
    manifest = json.loads((TCK / "manifest.json").read_text(encoding="utf-8"))
    params = []
    for caseFile in manifest["caseFiles"]:
        for case in json.loads((TCK / caseFile["path"]).read_text(encoding="utf-8"))["cases"]:
            if not all(capabilities.get(cap, {}).get("status") == "required" for cap in case["requires"]):
                continue
            commands = {c["id"]: c for c in case["program"] if c["op"] in ("expression", "template")}
            if commands:
                params.append(pytest.param(case, commands, id=case["id"]))
    return params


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
        observation: dict[str, Any] = {"classification": classify_expression(source)}
        try:
            value = resolve_expression(source, context, command.get("event"))
            observation["value"] = _typed(value)
            observation["condition"] = evaluate_condition(source, context, command.get("event"))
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
        observation["text"] = render_template(source, lambda e: resolve_expression(e, context))
    except ExpressionError as error:
        observation["text"] = None
        observation["error"] = {"category": "expression", "expression": error.expression, "message": str(error)}
    return observation


def _pointer(document: object, path: str) -> object:
    for token in path.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(document, dict) and token in document:
            document = document[token]
        elif isinstance(document, list) and token.isdigit() and int(token) < len(document):
            document = document[int(token)]
        else:
            return _MISSING
    return document


def _same(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def _check(observed: object, assertion: dict[str, Any]) -> None:
    op: str = assertion["op"]
    expected: Any = assertion.get("value")
    where = f"{assertion['at']}{assertion['path']} {op} {expected!r}: observed {observed!r}"
    if op == "absent":
        assert observed is _MISSING, where
    elif op == "present":
        assert observed is not _MISSING, where
    elif op == "equals":
        assert _same(observed, expected), where
    elif op == "containsFields":
        assert isinstance(observed, dict) and all(
            k in observed and _same(observed[k], v) for k, v in expected.items()
        ), where
    elif op == "matchesPattern":
        pattern, flags = (expected[4:], re.IGNORECASE) if expected.startswith("(?i)") else (expected, 0)
        assert isinstance(observed, str) and re.search(pattern, observed, flags), where
    elif op == "length":
        assert isinstance(observed, list | str | dict) and len(observed) == expected, where
    else:
        pytest.fail(f"unsupported assertion op in local smoke test: {op}")


@pytest.mark.parametrize(("case", "commands"), _applicable_cases())
def test_tck_case(case: dict[str, Any], commands: dict[str, dict[str, Any]]) -> None:
    assertions = list(case["assertions"])
    for variant in case.get("variants", []):
        if PROFILE in variant["profiles"]:
            assertions.extend(variant["assertions"])
    observations = {commandId: _observe(command) for commandId, command in commands.items()}
    checked = [a for a in assertions if a["at"] in observations]
    assert checked, "case has expression/template commands but no Python assertions on them"
    for assertion in checked:
        _check(_pointer(observations[assertion["at"]], assertion["path"]), assertion)


def test_corpus_has_expression_cases() -> None:
    cases = _applicable_cases()
    assert len(cases) >= 70
    assert any(str(c.id).startswith("template.") for c in cases)
