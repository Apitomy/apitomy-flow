"""``revision`` and ``applyChanges`` commands, available only when the ``document-tools`` extra is installed."""

from typing import Any

try:
    from apitomy_flow.document_tools import apply_changeset, content_revision

    AVAILABLE: bool = True
except ImportError:
    AVAILABLE = False

OPS: frozenset[str] = frozenset({"revision", "applyChanges"})


def run(command: dict[str, Any], observation: dict[str, Any]) -> None:
    """Execute one document-tool command into ``observation`` (callers check :data:`AVAILABLE` first)."""
    document = command["document"]
    if command["op"] == "revision":
        observation["revision"] = content_revision(document)
        return
    result = apply_changeset(document, command["changeSet"])
    if result.error is None:
        observation["document"] = result.document
        return
    error: dict[str, Any] = {"category": "change-set", "code": result.error.code, "message": result.error.reason}
    if result.error.opIndex is not None:
        error["field"] = f"ops/{result.error.opIndex}"
    observation["document"] = document
    observation["error"] = error
