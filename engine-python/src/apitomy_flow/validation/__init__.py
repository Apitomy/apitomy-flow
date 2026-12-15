"""Workflow validation compatible with the Java engine's ``WorkflowValidator``.

Entry points:

* :func:`validate_shape` - structural preflight over **raw JSON** (before model construction), so malformed
  input yields diagnostics instead of being hidden or coerced by the codec.
* :func:`validate_workflow` - full validation of a constructed :class:`~apitomy_flow.model.Workflow` in Java
  phase order: shape preflight (stops on any problem), structure, connectivity, edge conditions/expressions,
  typed configuration semantics, and parallel topology.
* :func:`validate_document` - adapter helper: raw shape, then decode, then :func:`validate_workflow`.
  Fields the Java codec would itself reject (for example a non-object ``config`` or non-integer
  ``priority``) are boundary failures and raise :class:`ValueError` rather than becoming problems.

Codes, severities, and node/edge identities equal Java's. Expressions use the Python subset dialect: invalid
syntax reports Java's code and severity, while syntax outside the subset reports the browser-compatible
``UNSUPPORTED_EXPRESSION_DIALECT`` warning. ``field`` is always ``None`` (Java problems carry no field).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from ..serialization import workflow_from_dict


class ValidationSeverity(Enum):
    """Problem severity with its wire value."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class ValidationProblem:
    """A validation finding; identities use the TCK/wire spellings."""

    code: str
    severity: ValidationSeverity
    nodeId: str | None = None
    edgeId: str | None = None
    field: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """Return the protocol form ``{code, severity, nodeId, edgeId, field}`` (message omitted)."""
        return {
            "code": self.code,
            "severity": self.severity.value,
            "nodeId": self.nodeId,
            "edgeId": self.edgeId,
            "field": self.field,
        }


def has_errors(problems: Iterable[ValidationProblem]) -> bool:
    """Whether any problem has error severity."""
    return any(p.severity is ValidationSeverity.ERROR for p in problems)


from .semantic import validate_workflow  # noqa: E402
from .shape import validate_shape  # noqa: E402


def validate_document(data: object) -> tuple[ValidationProblem, ...]:
    """Validate a raw workflow document: shape preflight first, then decode and full validation.

    Raises:
        ValueError: if the document passes preflight but the codec rejects it (a boundary failure).
    """
    problems = validate_shape(data)
    if problems:
        return problems
    assert isinstance(data, Mapping)  # guaranteed by an empty preflight
    return validate_workflow(workflow_from_dict(data))


__all__ = [
    "ValidationProblem",
    "ValidationSeverity",
    "has_errors",
    "validate_document",
    "validate_shape",
    "validate_workflow",
]
