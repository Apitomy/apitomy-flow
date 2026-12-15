"""Immutable AST and full-input recursive-descent parser with Jakarta EL precedence.

The whole input is parsed before evaluation, so malformed text in a branch that would never be evaluated is
still rejected. Precedence (loosest first): conditional, ``||``, ``&&``, equality, relational, ``+=``,
additive, multiplicative, unary, postfix.
"""

from __future__ import annotations

from dataclasses import dataclass

from apitomy_flow.expressions.coercion import normalize_number
from apitomy_flow.expressions.lexer import SyntaxFailure, Token, tokenize, unsupported


@dataclass(frozen=True, slots=True)
class Literal:
    """A string, number, boolean, or null literal."""

    value: object


@dataclass(frozen=True, slots=True)
class Identifier:
    """A root bean reference (``context`` or ``event``)."""

    name: str


@dataclass(frozen=True, slots=True)
class Property:
    """Dot member access ``object.name``."""

    object: Node
    name: str


@dataclass(frozen=True, slots=True)
class Index:
    """Bracket access ``object[index]``."""

    object: Node
    index: Node


@dataclass(frozen=True, slots=True)
class Unary:
    """A prefix operator: ``!``, ``-`` or ``empty``."""

    op: str
    operand: Node


@dataclass(frozen=True, slots=True)
class Binary:
    """A binary operator with canonical symbolic spelling."""

    op: str
    left: Node
    right: Node


@dataclass(frozen=True, slots=True)
class Conditional:
    """A lazy ``condition ? yes : no`` expression."""

    condition: Node
    yes: Node
    no: Node


type Node = Literal | Identifier | Property | Index | Unary | Binary | Conditional

_ALIASES = {
    "or": "||",
    "and": "&&",
    "eq": "==",
    "ne": "!=",
    "lt": "<",
    "gt": ">",
    "le": "<=",
    "ge": ">=",
    "div": "/",
    "mod": "%",
    "not": "!",
}
_KEYWORD_LITERALS: dict[str, object] = {"true": True, "false": False, "null": None}


MAX_DEPTH = 50
"""Maximum parenthesis/conditional/unary nesting; deeper input is malformed rather than exhausting the stack."""

MAX_TREE_DEPTH = 200
"""Maximum depth of the parsed tree (long operator chains nest left-deep), bounding evaluator recursion."""


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self._tokens = tokens
        self._pos = 0
        self._depth = 0

    def parse(self) -> Node:
        node = self._conditional()
        token = self._peek()
        if token.type != "eof":
            if token.value == ":":
                raise unsupported()
            raise SyntaxFailure(f"Unexpected token '{token.value}' at position {token.pos}")
        return node

    def _peek(self) -> Token:
        return self._tokens[self._pos]

    def _next(self) -> Token:
        token = self._tokens[self._pos]
        if token.type != "eof":
            self._pos += 1
        return token

    def _match(self, *ops: str) -> str | None:
        token = self._peek()
        if token.type == "op" and token.value in ops:
            self._pos += 1
            return _ALIASES.get(token.value, token.value)
        return None

    def _conditional(self) -> Node:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise SyntaxFailure(f"Expression nesting exceeds {MAX_DEPTH} levels")
        try:
            return self._conditional_body()
        finally:
            self._depth -= 1

    def _conditional_body(self) -> Node:
        condition = self._binary_level(0)
        if self._match("?") is None:
            return condition
        yes = self._conditional()
        if self._match(":") is None:
            raise SyntaxFailure(f"Expected ':' at position {self._peek().pos}")
        no = self._conditional()
        return Conditional(condition, yes, no)

    _LEVELS: tuple[tuple[str, ...], ...] = (
        ("||", "or"),
        ("&&", "and"),
        ("==", "!=", "eq", "ne"),
        ("<", ">", "<=", ">=", "lt", "gt", "le", "ge"),
        ("+=",),
        ("+", "-"),
        ("*", "/", "div", "%", "mod"),
    )

    def _binary_level(self, level: int) -> Node:
        if level == len(self._LEVELS):
            return self._unary()
        left = self._binary_level(level + 1)
        while (op := self._match(*self._LEVELS[level])) is not None:
            left = Binary(op, left, self._binary_level(level + 1))
        return left

    def _unary(self) -> Node:
        ops: list[str] = []
        while (op := self._match("!", "not", "-", "empty")) is not None:
            ops.append(op)
            if len(ops) > MAX_DEPTH:
                raise SyntaxFailure(f"Expression nesting exceeds {MAX_DEPTH} levels")
        node = self._postfix()
        for op in reversed(ops):
            node = Unary(op, node)
        return node

    def _postfix(self) -> Node:
        node = self._primary()
        while True:
            token = self._peek()
            if token.type == "dot":
                self._next()
                name = self._next()
                if name.type != "identifier":
                    raise SyntaxFailure(f"Expected property name after '.' at position {name.pos}")
                node = Property(node, name.value)
            elif token.type == "lbracket":
                self._next()
                index = self._conditional()
                close = self._next()
                if close.type != "rbracket":
                    raise SyntaxFailure(f"Expected ']' at position {close.pos}")
                node = Index(node, index)
            elif token.type == "lparen":
                raise unsupported()
            else:
                return node

    def _primary(self) -> Node:
        token = self._next()
        if token.type == "number":
            assert isinstance(token.literal, float)
            return Literal(normalize_number(token.literal))
        if token.type == "string":
            return Literal(token.literal)
        if token.type == "identifier":
            if token.value in _KEYWORD_LITERALS:
                return Literal(_KEYWORD_LITERALS[token.value])
            return Identifier(token.value)
        if token.type == "lparen":
            node = self._conditional()
            close = self._next()
            if close.type != "rparen":
                raise SyntaxFailure(f"Expected ')' at position {close.pos}")
            return node
        if token.type == "lbracket":
            raise unsupported()
        raise SyntaxFailure(f"Unexpected token '{token.value}' at position {token.pos}")


def _children(node: Node) -> tuple[Node, ...]:
    match node:
        case Property(base, _):
            return (base,)
        case Index(base, index):
            return (base, index)
        case Unary(_, operand):
            return (operand,)
        case Binary(_, left, right):
            return (left, right)
        case Conditional(condition, yes, no):
            return (condition, yes, no)
    return ()


def _check_tree_depth(root: Node) -> None:
    pending: list[tuple[Node, int]] = [(root, 1)]
    while pending:
        node, depth = pending.pop()
        if depth > MAX_TREE_DEPTH:
            raise SyntaxFailure(f"Expression nesting exceeds {MAX_TREE_DEPTH} levels")
        pending.extend((child, depth + 1) for child in _children(node))


def parse(source: str) -> Node:
    """Tokenize and parse the entire ``source``, raising :class:`SyntaxFailure` on any problem."""
    root = _Parser(tokenize(source)).parse()
    _check_tree_depth(root)
    return root
