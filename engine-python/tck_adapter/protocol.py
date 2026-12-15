"""JSON Lines protocol loop: one response line per request line.

Expected engine failures are observations; only malformed or unknown requests yield protocol errors.
"""

import json
import os
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any, TextIO

from tck_adapter import document_ops
from tck_adapter.session import Session

PROFILE: str = "python-runtime-v1"


def source_revision(directory: Path | None = None) -> str:
    """Return ``APITOMY_TCK_REVISION`` when set, else the git HEAD of ``directory``, else ``unknown``."""
    override = os.environ.get("APITOMY_TCK_REVISION")
    if override:
        return override
    cwd = directory if directory is not None else Path(__file__).resolve().parent
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True, text=True, check=False)
    except OSError:
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else "unknown"

#: Capabilities implemented by this adapter. ``document-tools-v1`` is claimed only when the optional
#: ``document-tools`` extra is importable.
CAPABILITIES: tuple[str, ...] = (
    "definition-v1",
    "expression-common-v1",
    "expression-subset-v1",
    "template-v1",
    "validation-v1",
    "routing-pending-v1",
    "parallel-v1",
    "runtime-host-v1",
    "runtime-recovery-v1",
    "runtime-events-v1",
    "runtime-wire-v1",
) + (("document-tools-v1",) if document_ops.AVAILABLE else ())

_RUN_FIELDS: frozenset[str] = frozenset({"protocolVersion", "requestId", "operation", "caseId", "program", "host"})
_FIELDS: dict[str, frozenset[str]] = {
    "describe": frozenset({"protocolVersion", "requestId", "operation"}),
    "execute": _RUN_FIELDS,
    "export": _RUN_FIELDS,
    "import": _RUN_FIELDS | {"workflow", "instance"},
}


def serve(lines: Iterable[str], out: TextIO) -> None:
    """Answer every non-blank request line in ``lines`` with exactly one JSON line on ``out``."""
    for line in lines:
        if not line.strip():
            continue
        out.write(json.dumps(handle(line), ensure_ascii=False, separators=(",", ":")))
        out.write("\n")
        out.flush()


def handle(line: str) -> dict[str, Any]:
    """Handle one raw request line and return the response object."""
    try:
        request = json.loads(line)
    except ValueError as error:
        return _protocol_error(None, "malformed-request", f"request is not JSON: {error}")
    if not isinstance(request, dict) or not isinstance(request.get("requestId"), str):
        return _protocol_error(None, "malformed-request", "request must be an object with a string requestId")
    requestId: str = request["requestId"]
    version = request.get("protocolVersion")
    if isinstance(version, bool) or version != 1:
        return _protocol_error(requestId, "unsupported-protocol-version", "only protocol version 1 is supported")
    operation = request.get("operation")
    allowed = _FIELDS.get(operation) if isinstance(operation, str) else None
    if allowed is None:
        return _protocol_error(requestId, "unknown-operation", f"unknown operation '{operation}'")
    for name in request:
        if name not in allowed:
            return _protocol_error(requestId, "invalid-request", f"unknown field '{name}'")
    for name in sorted(allowed):
        if name not in request:
            return _protocol_error(requestId, "invalid-request", f"missing field '{name}'")
    if operation == "describe":
        return {
            "protocolVersion": 1,
            "requestId": requestId,
            "implementation": "apitomy-flow-python",
            "revision": source_revision(),
            "profile": PROFILE,
            "capabilities": list(CAPABILITIES),
        }
    if not isinstance(request["program"], list) or not isinstance(request["host"], dict):
        return _protocol_error(requestId, "invalid-request", "program must be an array and host an object")
    if operation == "import" and not (isinstance(request["workflow"], dict) and isinstance(request["instance"], dict)):
        return _protocol_error(requestId, "invalid-request", "workflow and instance must be objects")
    return Session().run(request)


def _protocol_error(requestId: str | None, code: str, message: str) -> dict[str, Any]:
    return {"protocolVersion": 1, "requestId": requestId, "protocolError": {"code": code, "message": message}}
