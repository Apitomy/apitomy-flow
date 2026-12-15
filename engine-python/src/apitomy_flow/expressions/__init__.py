"""Browser-compatible expression (EL subset) evaluation and text templates.

The evaluator implements the browser simulator's dialect and coercion semantics (see
``ui/src/simulation/elEvaluator.ts``); it never uses Python ``eval``/``exec`` or host attribute access.
"""

from apitomy_flow.expressions.evaluator import classify_expression, evaluate_condition, resolve_expression
from apitomy_flow.expressions.lexer import ExpressionError, ExpressionSyntax
from apitomy_flow.expressions.templates import TemplateSegment, classify_template, parse_template, render_template

__all__ = [
    "ExpressionError",
    "ExpressionSyntax",
    "TemplateSegment",
    "classify_expression",
    "classify_template",
    "evaluate_condition",
    "parse_template",
    "render_template",
    "resolve_expression",
]
