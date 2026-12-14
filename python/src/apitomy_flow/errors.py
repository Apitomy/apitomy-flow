"""Engine error types."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .validation import ValidationProblem


class WorkflowValidationError(Exception):
    """Raised by workflow start when validation reports error-severity problems.

    Pure validation never raises this; it returns problems. ``problems`` holds every problem reported
    (errors and warnings) in validator order.
    """

    problems: tuple[ValidationProblem, ...]

    def __init__(self, problems: Iterable[ValidationProblem]) -> None:
        """Create the error from the validator's problems."""
        self.problems = tuple(problems)
        summary = ", ".join(
            f"{p.code}" + (f"@{p.nodeId or p.edgeId}" if p.nodeId or p.edgeId else "")
            for p in self.problems
            if p.severity.value == "error"
        )
        super().__init__(f"Workflow validation failed: {summary}")
