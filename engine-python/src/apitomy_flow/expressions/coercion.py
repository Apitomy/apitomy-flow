"""Explicit browser-compatible scalar operations.

The evaluator deliberately reproduces the browser simulator's JavaScript semantics rather than Python's:
booleans are never numbers, arithmetic is binary64, ``%`` takes the dividend's sign, division by zero yields
non-finite values, numeric strings follow ``Number(string)``, numbers print like ``String(number)``, and
strings order by UTF-16 code units. Integers above 2^53, which JavaScript cannot hold, are compared and printed
exactly, as in the Java engine, so that different IDs stay different. JSON containers are any
:class:`Mapping` (objects) or non-string :class:`Sequence` (arrays); every other non-scalar is an opaque host object
that is never traversed.
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Mapping, Sequence

MAX_SAFE_INTEGER = 2**53
_MAX_DIGITS = sys.int_info.str_digits_check_threshold
"""Longest decimal text converted to or from ``int``: Python may be configured to reject any longer text."""
_OUT_OF_RANGE = 10**_MAX_DIGITS

# ECMAScript WhiteSpace and LineTerminator code points (StrWhiteSpaceChar), unlike Python's str.strip().
JS_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_INTEGER = re.compile(r"[+-]?[0-9]+")
_RADIX = re.compile(r"0(?:([xX])([0-9a-fA-F]+)|([oO])([0-7]+)|([bB])([01]+))")
_INFINITY = re.compile(r"([+-]?)Infinity")
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*")


class CoercionError(Exception):
    """An operand cannot be coerced or operated on; reported as an expression evaluation error."""


def is_array(value: object) -> bool:
    """Whether ``value`` is a JSON array (a non-string, non-bytes sequence)."""
    return isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray)


def is_object(value: object) -> bool:
    """Whether ``value`` is a JSON object."""
    return isinstance(value, Mapping)


def is_number(value: object) -> bool:
    """Whether ``value`` is a number (``bool`` is excluded, unlike Python's ``int`` hierarchy)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def type_name(value: object) -> str:
    """The JavaScript ``typeof``-style name used in diagnostics."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if is_number(value):
        return "number"
    if isinstance(value, str):
        return "string"
    if is_array(value) or is_object(value):
        return "object"
    return "host object"


def normalize_number(value: float) -> int | float:
    """Return safe integral finite results as ``int``; negative zero stays a float so its sign survives.

    A result of 2^53 or more may be rounded, so it stays a float and is not compared exactly.
    """
    if math.isfinite(value) and value.is_integer() and abs(value) < MAX_SAFE_INTEGER and math.copysign(1.0, value) > 0:
        return int(value)
    return value


def to_float(value: int | float) -> float:
    """Convert a number to binary64 (large integers round as JavaScript's JSON parsing would)."""
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def _radix_integer(trimmed: str) -> int | None:
    """Value of hexadecimal, octal or binary text, or ``None`` for other text."""
    radix = _RADIX.fullmatch(trimmed)
    if radix is None:
        return None
    digits = radix.group(2) or radix.group(4) or radix.group(6)
    return int(digits, 16 if radix.group(1) else 8 if radix.group(3) else 2)


def string_to_integer(text: str) -> int | None:
    """Exact value of whole-number text (no fraction or exponent), or ``None`` for other text.

    Decimal text that is too long to convert yields ``_OUT_OF_RANGE`` with the sign of the text.
    """
    trimmed = text.strip(JS_WHITESPACE)
    if not _INTEGER.fullmatch(trimmed):
        return _radix_integer(trimmed)
    digits = trimmed.lstrip("+-").lstrip("0") or "0"
    number = int(digits) if len(digits) <= _MAX_DIGITS else _OUT_OF_RANGE
    return -number if trimmed.startswith("-") else number


def number_literal(text: str) -> int | float:
    """Value of a number literal: exact for a whole number, else binary64."""
    whole = string_to_integer(text)
    return whole if whole is not None and whole < _OUT_OF_RANGE else normalize_number(float(text))


def string_to_number(text: str) -> float:
    """``Number(string)``: JS whitespace trimmed, blank is 0, NaN when not a StringNumericLiteral."""
    trimmed = text.strip(JS_WHITESPACE)
    if trimmed == "":
        return 0.0
    if _DECIMAL.fullmatch(trimmed):
        return float(trimmed)
    whole = _radix_integer(trimmed)
    if whole is not None:
        return to_float(whole)
    infinity = _INFINITY.fullmatch(trimmed)
    if infinity:
        return -math.inf if infinity.group(1) == "-" else math.inf
    return math.nan


def to_number(value: object) -> float:
    """EL numeric coercion: null→0, number→itself, numeric string→number; anything else fails."""
    if value is None:
        return 0.0
    if is_number(value):
        return to_float(value)  # type: ignore[arg-type]
    if isinstance(value, str):
        number = string_to_number(value)
        if math.isnan(number):
            raise CoercionError(f'Cannot coerce string "{value}" to number')
        return number
    raise CoercionError(f"Cannot coerce {type_name(value)} to number")


def _comparable(a: object, b: object) -> tuple[int, int] | tuple[float, float]:
    """Operands of a numeric comparison: exact for an integer and an integer or whole-number text, else binary64.

    This is Java's rule, except that Java reads text above 64 bits as a double next to a ``Long``.
    """
    left = string_to_integer(a) if isinstance(a, str) else a
    right = string_to_integer(b) if isinstance(b, str) else b
    if not (is_number(left) and is_number(right) and isinstance(left, int) and isinstance(right, int)):
        return to_number(a), to_number(b)
    if (isinstance(a, str) or isinstance(b, str)) and min(abs(left), abs(right)) >= _OUT_OF_RANGE:
        raise _out_of_range()
    return left, right


def _out_of_range() -> CoercionError:
    return CoercionError(f"Number is out of range: more than {_MAX_DIGITS} digits")


def to_boolean(value: object) -> bool:
    """EL boolean coercion: null/''→false, boolean→itself, string→case-insensitive 'true'; else fails."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() == "true"
    raise CoercionError(f"Cannot coerce {type_name(value)} to boolean")


def number_to_string(value: int | float) -> str:
    """Every digit of an integer, or JavaScript ``Number.prototype.toString()`` for a binary64 value."""
    if isinstance(value, int):
        if abs(value) >= _OUT_OF_RANGE:
            raise _out_of_range()
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    return sign + _format_shortest(repr(abs(value)))


def _format_shortest(text: str) -> str:
    """Re-layout Python's shortest round-trip digits using ECMAScript Number::toString rules."""
    mantissa, _, exponentPart = text.partition("e")
    exponent = int(exponentPart) if exponentPart else 0
    whole, _, fraction = mantissa.partition(".")
    digits = (whole + fraction).lstrip("0")
    leadingZeros = len(whole + fraction) - len((whole + fraction).lstrip("0"))
    point = len(whole) + exponent - leadingZeros  # position of the decimal point relative to digits
    digits = digits.rstrip("0")
    k = len(digits)
    n = point
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    exponentText = f"+{n - 1}" if n - 1 >= 0 else str(n - 1)
    head = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{head}e{exponentText}"


def js_string(value: object) -> str:
    """JavaScript ``String(value)`` for JSON values (containers use array join / ``[object Object]``)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if is_number(value):
        return number_to_string(value)  # type: ignore[arg-type]
    if isinstance(value, str):
        return value
    if is_array(value):
        return ",".join("" if item is None else js_string(item) for item in value)  # type: ignore[attr-defined]
    if is_object(value):
        return "[object Object]"
    raise CoercionError(f"Cannot coerce {type_name(value)} to string")


def concat_operand(value: object) -> str:
    """Operand coercion for ``+=``: null and containers fail, as in the engine's EL implementation."""
    if value is None:
        raise CoercionError("Cannot concatenate a null value")
    if is_array(value) or is_object(value) or type_name(value) == "host object":
        raise CoercionError("Cannot coerce an object or array to a string")
    return js_string(value)


def el_equals(a: object, b: object) -> bool:
    """Jakarta EL ``==`` as implemented by the browser subset."""
    if a is None or b is None:
        return a is None and b is None
    if is_number(a) or is_number(b):
        left, right = _comparable(a, b)
        return left == right
    if isinstance(a, bool) or isinstance(b, bool):
        return to_boolean(a) == to_boolean(b)
    if isinstance(a, str) or isinstance(b, str):
        return js_string(a) == js_string(b)
    return a is b


def _utf16(text: str) -> bytes:
    return text.encode("utf-16-be", "surrogatepass")


def el_compare(a: object, b: object) -> float:
    """Relational comparison returning negative/zero/positive; NaN when either side is null."""
    if a is None or b is None:
        return math.nan
    if is_number(a) or is_number(b):
        left, right = _comparable(a, b)
        return -1 if left < right else 1 if left > right else 0
    if isinstance(a, str) or isinstance(b, str):
        left16, right16 = _utf16(js_string(a)), _utf16(js_string(b))
        return -1 if left16 < right16 else 1 if left16 > right16 else 0
    raise CoercionError(f"Cannot compare {type_name(a)} with {type_name(b)}")


def remainder(a: float, b: float) -> float:
    """JavaScript ``%``: the result takes the dividend's sign; zero divisor or infinite dividend is NaN."""
    if math.isnan(a) or math.isnan(b) or math.isinf(a) or b == 0:
        return math.nan
    if math.isinf(b):
        return a
    return math.fmod(a, b)


def divide(a: float, b: float) -> float:
    """IEEE 754 division, yielding infinities or NaN for a zero divisor instead of raising."""
    if b == 0:
        if a == 0 or math.isnan(a):
            return math.nan
        negative = (a < 0) != (math.copysign(1.0, b) < 0)
        return -math.inf if negative else math.inf
    return a / b


def is_empty(value: object) -> bool:
    """EL ``empty``: null, '', and empty arrays/objects are empty."""
    if value is None or (isinstance(value, str) and value == ""):
        return True
    if is_array(value) or is_object(value):
        return len(value) == 0  # type: ignore[arg-type]
    return False


def index_key(index: object) -> str:
    """Property key for bracket access on an object (``String(index)``)."""
    return js_string(index)


def array_position(index: object) -> int | None:
    """Array element position for ``Number(index)``, or ``None`` when no element can match."""
    if isinstance(index, bool):
        number = 1.0 if index else 0.0
    elif index is None:
        number = 0.0
    elif is_number(index):
        number = to_float(index)  # type: ignore[arg-type]
    else:
        try:
            number = string_to_number(js_string(index))
        except CoercionError:
            return None
    if not math.isfinite(number) or not number.is_integer() or number < 0:
        return None
    return int(number)


def is_array_index_key(key: str) -> bool:
    """Whether ``key`` is a canonical array-index string (ordered first in JavaScript objects)."""
    return _ARRAY_INDEX.fullmatch(key) is not None and int(key) < 2**32 - 1
