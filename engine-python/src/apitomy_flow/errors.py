"""Engine error types."""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum
from typing import TYPE_CHECKING, Any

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

    def __reduce__(self) -> tuple[Any, ...]:
        """Support pickling and copying, which by default pass only the message to the constructor."""
        return type(self), (self.problems,), self.__dict__


class WorkflowStateError(Exception):
    """Raised when a lifecycle call is not allowed in the instance's current state (Java ``IllegalStateException``).

    Examples: completing a node of a non-WAITING instance, completing a node with no parked branch, or using
    the sole-node completion while several branches wait.
    """


class WorkflowErrorPhase(Enum):
    """The engine phase in which a structured runtime failure occurred.

    Values are the lowercase-hyphenated observation names used by the TCK observation contract.
    """

    INPUT_RESOLUTION = "input-resolution"
    EXECUTOR_LOOKUP = "executor-lookup"
    EXECUTION = "execution"
    RESULT_VALIDATION = "result-validation"
    OUTPUT_VALIDATION = "output-validation"
    OUTPUT_MAPPING = "output-mapping"
    EDGE_CONDITION = "edge-condition"
    EDGE_SELECTION = "edge-selection"
    ERROR_HANDLER = "error-handler"

    @property
    def observation_name(self) -> str:
        """Return the lowercase-hyphenated wire/observation name of this phase."""
        return self.value


class WorkflowError(Exception):
    """Structured runtime failure carrying the phase and the offending node, edge, expression, and field.

    ``cause`` is chained as ``__cause__``. ``original`` holds the failure that was being recovered when an
    error handler itself failed (Java records it as a suppressed exception); it is also linked as
    ``__context__`` and summarized in an exception note.
    """

    Phase = WorkflowErrorPhase

    phase: WorkflowErrorPhase
    nodeId: str | None
    edgeId: str | None
    expression: str | None
    field: str | None
    message: str
    cause: BaseException | None
    original: WorkflowError | None

    def __init__(
        self,
        phase: WorkflowErrorPhase,
        nodeId: str | None,
        edgeId: str | None,
        expression: str | None,
        field: str | None,
        message: str,
        cause: BaseException | None = None,
        original: WorkflowError | None = None,
    ) -> None:
        """Create a structured error; ``phase`` and ``message`` are required."""
        if not isinstance(phase, WorkflowErrorPhase):
            raise TypeError("phase must be a WorkflowErrorPhase")
        if message is None:
            raise TypeError("message must not be None")
        super().__init__(message)
        self.phase = phase
        self.nodeId = nodeId
        self.edgeId = edgeId
        self.expression = expression
        self.field = field
        self.message = message
        self.cause = cause
        self.original = original
        self.__cause__ = cause
        if original is not None:
            # Java records the original as a suppressed exception; Python links it as the implicit context
            # (shown by traceback via the note, since an explicit __cause__ suppresses context display).
            self.__context__ = original
            self.add_note("original: " + original.diagnostic())

    def __reduce__(self) -> tuple[Any, ...]:
        """Support pickling and copying, which by default pass only the message to the constructor."""
        arguments = (
            self.phase,
            self.nodeId,
            self.edgeId,
            self.expression,
            self.field,
            self.message,
            self.cause,
            self.original,
        )
        return type(self), arguments, self.__dict__

    def diagnostic(self) -> str:
        """Return a one-line diagnostic with identity fields and the full cause chain."""
        text = (
            self.phase.name
            + ("" if self.nodeId is None else f" node={self.nodeId}")
            + ("" if self.edgeId is None else f" edge={self.edgeId}")
            + ("" if self.field is None else f" field={self.field}")
            + ("" if self.expression is None else f" expression={self.expression}")
            + f": {self.message}"
        )
        visited: set[int] = {id(self)}
        cause = self.__cause__
        while cause is not None and id(cause) not in visited:
            visited.add(id(cause))
            text += f"; cause: {describe_exception(cause)}"
            cause = cause.__cause__
        return text


def describe_exception(error: BaseException) -> str:
    """Render an exception as ``TypeName: message`` (or just ``TypeName`` without a message)."""
    message = str(error)
    return type(error).__name__ if message == "" else f"{type(error).__name__}: {message}"
