"""Type-aware JSON comparison for TCK observations.

Assertions address a value with an RFC 6901 JSON Pointer and apply one of eight operators: ``equals``,
``containsFields``, ``absent``, ``present``, ``matchesPattern``, ``length``, ``containsElement`` (some
array element equals the operand) and ``noElementMatching`` (no array element is an object containing all of
the operand's fields). Comparison is recursive and
JSON-typed: booleans are never numbers, arrays are ordered, object key order is ignored, finite numbers
compare by value (``1`` equals ``1.0``) and a missing value is distinct from ``null``.
"""

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

OPERATORS: frozenset[str] = frozenset(
    ["equals", "containsFields", "absent", "present", "matchesPattern", "length", "containsElement",
     "noElementMatching"])


class _Missing:
    """Sentinel type for a pointer that does not resolve to a value."""

    _instance: "_Missing | None" = None

    def __new__(cls) -> "_Missing":
        """Return the singleton sentinel."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        """Render as ``<missing>`` in reports."""
        return "<missing>"


MISSING: Any = _Missing()


@dataclass(frozen=True)
class Assertion:
    """One comparator assertion: an RFC 6901 pointer, an operator, and an operand when the operator needs one."""

    path: str
    op: str
    value: object = None


class AssertionMismatch(AssertionError):
    """Raised when an observation does not satisfy an assertion."""

    def __init__(self, pointer: str, op: str, expected: object, actual: object, detail: str) -> None:
        """Record the failing pointer, operator and typed expected/actual values."""
        super().__init__(f"{op} failed at '{pointer}': {detail}; expected {expected!r}, actual {actual!r}")
        self.pointer: str = pointer
        self.op: str = op
        self.expected: object = expected
        self.actual: object = actual
        self.detail: str = detail


def _unescape_token(token: str) -> str:
    """Decode one pointer reference token (``~1`` before ``~0`` per RFC 6901)."""
    return token.replace("~1", "/").replace("~0", "~")


def resolve_pointer(document: object, pointer: str) -> object:
    """Resolve ``pointer`` against ``document``; return ``MISSING`` when it does not resolve.

    Raises ``ValueError`` for a syntactically invalid pointer.
    """
    if pointer == "":
        return document
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise ValueError(f"invalid JSON pointer '{pointer}'")
    current: object = document
    for rawToken in pointer[1:].split("/"):
        token = _unescape_token(rawToken)
        if isinstance(current, dict):
            if token not in current:
                return MISSING
            current = current[token]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", token) or int(token) >= len(current):
                return MISSING
            current = current[int(token)]
        else:
            return MISSING
    return current


def _json_type(value: object) -> str:
    """Classify a parsed JSON value; booleans are checked before numbers because bool subclasses int."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def json_difference(expected: object, actual: object, pointer: str = "") -> str | None:
    """Return a description of the first difference between two JSON values, or ``None`` if they are equal."""
    if actual is MISSING:
        return f"no value at '{pointer}'"
    expectedType = _json_type(expected)
    actualType = _json_type(actual)
    if expectedType == "unknown" or actualType == "unknown":
        return f"non-JSON value at '{pointer}'"
    if expectedType != actualType:
        return f"type {actualType} is not {expectedType} at '{pointer}'"
    if expectedType == "number":
        expectedNumber = float(expected)  # type: ignore[arg-type]
        actualNumber = float(actual)  # type: ignore[arg-type]
        if not (math.isfinite(expectedNumber) and math.isfinite(actualNumber)):
            return f"non-finite number at '{pointer}'"
        same = Fraction(expected) == Fraction(actual)  # type: ignore[call-overload]
        return None if same else f"number differs at '{pointer}'"
    if expectedType == "array":
        expectedItems: list[Any] = expected  # type: ignore[assignment]
        actualItems: list[Any] = actual  # type: ignore[assignment]
        if len(expectedItems) != len(actualItems):
            return f"array length {len(actualItems)} is not {len(expectedItems)} at '{pointer}'"
        for index, (expectedItem, actualItem) in enumerate(zip(expectedItems, actualItems, strict=True)):
            difference = json_difference(expectedItem, actualItem, f"{pointer}/{index}")
            if difference is not None:
                return difference
        return None
    if expectedType == "object":
        expectedFields: dict[str, Any] = expected  # type: ignore[assignment]
        actualFields: dict[str, Any] = actual  # type: ignore[assignment]
        for key in sorted(set(expectedFields) | set(actualFields)):
            child = f"{pointer}/{key.replace('~', '~0').replace('/', '~1')}"
            if key not in actualFields:
                return f"missing field at '{child}'"
            if key not in expectedFields:
                return f"unexpected field at '{child}'"
            difference = json_difference(expectedFields[key], actualFields[key], child)
            if difference is not None:
                return difference
        return None
    return None if expected == actual else f"{expectedType} differs at '{pointer}'"


def _contains_difference(expected: object, actual: object, pointer: str) -> str | None:
    """Like ``json_difference`` but objects in ``expected`` only need their listed fields in ``actual``."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"type {_json_type(actual) if actual is not MISSING else 'missing'} is not object at '{pointer}'"
        for key, expectedValue in expected.items():
            child = f"{pointer}/{key.replace('~', '~0').replace('/', '~1')}"
            if key not in actual:
                return f"missing field at '{child}'"
            difference = _contains_difference(expectedValue, actual[key], child)
            if difference is not None:
                return difference
        return None
    return json_difference(expected, actual, pointer)


def assert_observation(actual: object, assertion: Assertion) -> None:
    """Apply ``assertion`` to the observation ``actual``; raise ``AssertionMismatch`` when it fails.

    Raises ``ValueError`` for an unknown operator or an invalid pointer/operand.
    """
    if assertion.op not in OPERATORS:
        raise ValueError(f"unknown assertion operator '{assertion.op}'")
    value = resolve_pointer(actual, assertion.path)
    detail: str | None
    if assertion.op == "equals":
        detail = json_difference(assertion.value, value, assertion.path)
    elif assertion.op == "containsFields":
        if not isinstance(assertion.value, dict):
            raise ValueError("containsFields needs an object operand")
        detail = _contains_difference(assertion.value, value, assertion.path)
    elif assertion.op == "containsElement":
        if not isinstance(value, list):
            detail = "value is not an array"
        else:
            detail = None if any(json_difference(assertion.value, item) is None for item in value) \
                else "no element equals the operand"
    elif assertion.op == "noElementMatching":
        if not isinstance(assertion.value, dict):
            raise ValueError("noElementMatching needs an object operand")
        if not isinstance(value, list):
            detail = "value is not an array"
        else:
            matching = [index for index, item in enumerate(value) if isinstance(item, dict)
                        and _contains_difference(assertion.value, item, "") is None]
            detail = None if not matching else f"element {matching[0]} matches the operand"
    elif assertion.op == "absent":
        detail = None if value is MISSING else "value is present"
    elif assertion.op == "present":
        detail = "value is absent" if value is MISSING else None
    elif assertion.op == "matchesPattern":
        if not isinstance(assertion.value, str):
            raise ValueError("matchesPattern needs a string operand")
        if not isinstance(value, str):
            detail = "value is not a string"
        else:
            detail = None if re.search(assertion.value, value) else "pattern does not match"
    else:
        expectedLength = assertion.value
        if not isinstance(expectedLength, int) or isinstance(expectedLength, bool) or expectedLength < 0:
            raise ValueError("length needs a non-negative integer operand")
        if not isinstance(value, (list, str, dict)):
            detail = "value has no length"
        else:
            detail = None if len(value) == expectedLength else f"length is {len(value)}"
    if detail is not None:
        raise AssertionMismatch(assertion.path, assertion.op, assertion.value, value, detail)
