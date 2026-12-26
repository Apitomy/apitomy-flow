"""Tokens, expression errors, and unsupported-syntax recognition for the browser-compatible EL subset.

Ported from ``ui/src/simulation/elEvaluator.ts``. The lexer is ASCII-only outside string literals; other Jakarta EL
constructs (lambdas, collection/map literals, assignment, sequences, non-ASCII identifiers) are reported as
*unsupported* rather than malformed, so authors see that the syntax itself is outside the subset.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from apitomy_flow.expressions.coercion import number_literal

type ExpressionSyntax = Literal["supported", "invalid", "unsupported"]
"""Parse-only classification; ``unsupported`` is not a claim that the expression is valid Jakarta EL."""

type ErrorCategory = Literal["syntax", "evaluation", "unsupported"]
"""Why an expression failed: malformed subset syntax, a runtime failure, or syntax outside the subset."""


class ExpressionError(Exception):
    """Raised when an expression cannot be parsed or evaluated; carries the offending source."""

    expression: str
    category: ErrorCategory
    detail: str

    def __init__(self, expression: str, category: ErrorCategory, message: str) -> None:
        """Create an error for ``expression`` of the given ``category`` with a human-readable ``message``."""
        super().__init__(f'Failed to evaluate expression "{expression}": {message}')
        self.expression = expression
        self.category = category
        self.detail = message

    def __reduce__(self) -> tuple[Any, ...]:
        """Support pickling and copying, which by default pass only the message to the constructor."""
        return type(self), (self.expression, self.category, self.detail), self.__dict__


UNSUPPORTED_MESSAGE = (
    "Unsupported expression dialect; compute the value in an action or host code and store it in the context"
)


class SyntaxFailure(Exception):
    """Internal parse failure; ``unsupported`` distinguishes syntax outside the subset from malformed syntax."""

    def __init__(self, message: str, unsupported: bool = False) -> None:
        """Create a failure with ``message``; ``unsupported`` marks syntax outside the subset."""
        super().__init__(message)
        self.unsupported = unsupported


def unsupported() -> SyntaxFailure:
    """Build the failure for syntax outside the subset."""
    return SyntaxFailure(UNSUPPORTED_MESSAGE, unsupported=True)


type TokenType = Literal[
    "number", "string", "identifier", "op", "lparen", "rparen", "lbracket", "rbracket", "dot", "eof"
]


@dataclass(frozen=True, slots=True)
class Token:
    """One lexical token; ``literal`` holds the parsed value of number and string tokens."""

    type: TokenType
    value: str
    pos: int
    literal: object = None


_SYMBOL_OPERATORS = ("==", "!=", "<=", ">=", "&&", "||", "+=")
_SINGLE_OPERATORS = frozenset("<>!+-*/%?:")
_KEYWORD_OPERATORS = frozenset({"and", "or", "not", "eq", "ne", "lt", "gt", "le", "ge", "div", "mod", "empty"})
_STRUCTURAL: dict[str, TokenType] = {"(": "lparen", ")": "rparen", "[": "lbracket", "]": "rbracket", ".": "dot"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def _is_digit(ch: str) -> bool:
    return "0" <= ch <= "9"


def _is_ident_start(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ch == "_" or ch == "$"


def _is_ident_part(ch: str) -> bool:
    return _is_ident_start(ch) or _is_digit(ch)


def _char(source: str, index: int) -> str:
    return source[index] if index < len(source) else ""


def tokenize(source: str) -> list[Token]:
    """Split ``source`` into tokens, raising :class:`SyntaxFailure` for malformed or unsupported input."""
    tokens: list[Token] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch in " \t\n\r":
            i += 1
            continue
        if ch in "'\"":
            i = _read_string(source, i, tokens)
            continue
        if _is_digit(ch) or (ch == "." and _is_digit(_char(source, i + 1))):
            i = _read_number(source, i, tokens)
            continue
        if _is_ident_start(ch):
            j = i + 1
            while j < n and _is_ident_part(source[j]):
                j += 1
            word = source[i:j]
            tokens.append(Token("op" if word in _KEYWORD_OPERATORS else "identifier", word, i))
            i = j
            continue
        if ch in _STRUCTURAL:
            tokens.append(Token(_STRUCTURAL[ch], ch, i))
            i += 1
            continue
        two = source[i : i + 2]
        if two == "->" or ch in "{};," or (ch == "=" and two != "=="):
            raise unsupported()
        if two in _SYMBOL_OPERATORS:
            tokens.append(Token("op", two, i))
            i += 2
            continue
        if ch in _SINGLE_OPERATORS:
            tokens.append(Token("op", ch, i))
            i += 1
            continue
        if ord(ch) > 0x7F:
            raise unsupported()
        raise SyntaxFailure(f"Unexpected character '{ch}' at position {i}")
    tokens.append(Token("eof", "", n))
    return tokens


def _read_string(source: str, start: int, tokens: list[Token]) -> int:
    quote = source[start]
    parts: list[str] = []
    j = start + 1
    n = len(source)
    while j < n:
        c = source[j]
        if c == "\\" and j + 1 < n:
            following = source[j + 1]
            parts.append(_ESCAPES.get(following, following))
            j += 2
            continue
        if c == quote:
            text = "".join(parts)
            tokens.append(Token("string", text, start, text))
            return j + 1
        parts.append(c)
        j += 1
    raise SyntaxFailure(f"Unterminated string literal at position {start}")


def _read_number(source: str, start: int, tokens: list[Token]) -> int:
    n = len(source)
    j = start
    while j < n and _is_digit(source[j]):
        j += 1
    if _char(source, j) == ".":
        j += 1
        while j < n and _is_digit(source[j]):
            j += 1
    if _char(source, j) in ("e", "E"):
        j += 1
        if _char(source, j) in ("+", "-"):
            j += 1
        if not _is_digit(_char(source, j)):
            raise SyntaxFailure(f"Expected exponent digits at position {j}")
        while j < n and _is_digit(source[j]):
            j += 1
    raw = source[start:j]
    tokens.append(Token("number", raw, start, number_literal(raw)))
    return j
