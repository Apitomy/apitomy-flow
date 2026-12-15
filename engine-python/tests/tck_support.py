"""Minimal local reader/comparator for the shared ``conformance/tck/v1`` corpus.

This is a development smoke check for the ``python-runtime-v1`` profile, independent of ``tools/tck``
(which remains the authority). It loads applicable cases, merges profile variants, and evaluates the
documented assertion operators against locally produced observations.
"""

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

TCK = Path(__file__).resolve().parents[2] / "conformance" / "tck" / "v1"
PROFILE = "python-runtime-v1"
MISSING = object()


def applicable_cases(ops: Iterable[str]) -> list[Any]:
    """Return ``pytest.param(case, commands)`` for required cases having any command whose op is in ``ops``."""
    wanted = set(ops)
    profiles = json.loads((TCK / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    capabilities = profiles[PROFILE]["capabilities"]
    manifest = json.loads((TCK / "manifest.json").read_text(encoding="utf-8"))
    params = []
    for caseFile in manifest["caseFiles"]:
        for case in json.loads((TCK / caseFile["path"]).read_text(encoding="utf-8"))["cases"]:
            if not all(capabilities.get(cap, {}).get("status") == "required" for cap in case["requires"]):
                continue
            commands = {c["id"]: c for c in case["program"] if c["op"] in wanted}
            if commands:
                params.append(pytest.param(case, commands, id=case["id"]))
    return params


def profile_assertions(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the base assertions plus those of every variant naming the Python profile."""
    assertions = list(case["assertions"])
    for variant in case.get("variants", []):
        if PROFILE in variant["profiles"]:
            assertions.extend(variant["assertions"])
    return assertions


def pointer(document: object, path: str) -> object:
    """Resolve a JSON pointer, returning :data:`MISSING` when any token is absent."""
    for token in path.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(document, dict) and token in document:
            document = document[token]
        elif isinstance(document, list) and token.isdigit() and int(token) < len(document):
            document = document[int(token)]
        else:
            return MISSING
    return document


def same(a: object, b: object) -> bool:
    """Type-aware JSON equality (booleans never equal numbers)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def _contains_fields(observed: object, expected: dict[str, Any]) -> bool:
    return isinstance(observed, dict) and all(k in observed and same(observed[k], v) for k, v in expected.items())


def check(observed: object, assertion: dict[str, Any]) -> None:
    """Assert one corpus assertion against an observed value."""
    op: str = assertion["op"]
    expected: Any = assertion.get("value")
    where = f"{assertion['at']}{assertion['path']} {op} {expected!r}: observed {observed!r}"
    if op == "absent":
        assert observed is MISSING, where
    elif op == "present":
        assert observed is not MISSING, where
    elif op == "equals":
        assert same(observed, expected), where
    elif op == "containsFields":
        assert _contains_fields(observed, expected), where
    elif op == "matchesPattern":
        pattern, flags = (expected[4:], re.IGNORECASE) if expected.startswith("(?i)") else (expected, 0)
        assert isinstance(observed, str) and re.search(pattern, observed, flags), where
    elif op == "length":
        assert isinstance(observed, list | str | dict) and len(observed) == expected, where
    elif op == "containsElement":
        assert isinstance(observed, list) and any(same(item, expected) for item in observed), where
    elif op == "noElementMatching":
        assert isinstance(observed, list) and not any(_contains_fields(item, expected) for item in observed), where
    else:
        pytest.fail(f"unsupported assertion op in local smoke test: {op}")
