"""Adapter protocol v1: request construction (with expectations stripped) and response validation."""

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from flow_tck.corpus import CASE_SCHEMA_FILE, PROTOCOL_SCHEMA_FILE

PROTOCOL_VERSION: int = 1
DESCRIBE_REQUEST_ID: str = "describe"

#: Allowed response definitions per request operation; ``protocolErrorResponse`` is always allowed.
RESPONSE_DEFINITIONS: dict[str, str] = {
    "describe": "describeResponse",
    "execute": "observationResponse",
    "import": "exportResponse",
    "export": "exportResponse",
}


class ProtocolViolation(Exception):
    """An adapter response that breaks the protocol contract."""

    def __init__(self, kind: str, message: str) -> None:
        """Create the violation with a stable ``kind`` and a human-readable message."""
        super().__init__(f"{kind}: {message}")
        self.kind: str = kind


def describe_request() -> dict[str, Any]:
    """Return the ``describe`` request."""
    return {"protocolVersion": PROTOCOL_VERSION, "requestId": DESCRIBE_REQUEST_ID, "operation": "describe"}


def execute_request(case: dict[str, Any]) -> dict[str, Any]:
    """Return the ``execute`` request for ``case``.

    Only inputs are copied (case ID, program and host scripts); assertions, variants, capabilities,
    provenance and any other metadata never reach the adapter.
    """
    return {"protocolVersion": PROTOCOL_VERSION, "requestId": case["id"], "operation": "execute",
            "caseId": case["id"], "program": case["program"], "host": case.get("host", {})}


def case_request(case: dict[str, Any], operation: str = "execute", requestId: str | None = None) -> dict[str, Any]:
    """Return the request that runs ``case``'s own program.

    A case whose interchange declares a fixed ``seed`` wire has no start: its program runs as an ``import``
    continuation of the seed. Otherwise the program is sent with ``operation`` (``execute`` or ``export``).
    """
    request = dict(execute_request(case), operation=operation, requestId=requestId or case["id"])
    seed = case.get("interchange", {}).get("seed")
    if seed is not None:
        request.update(operation="import", workflow=seed["workflow"], instance=seed["instance"])
    return request


class ProtocolValidator:
    """Validates protocol messages against ``protocol.schema.json`` definitions."""

    def __init__(self, corpusRoot: Path) -> None:
        """Load the protocol and case schemas from the corpus root."""
        caseSchema = json.loads((corpusRoot / CASE_SCHEMA_FILE).read_text(encoding="utf-8"))
        protocolSchema = json.loads((corpusRoot / PROTOCOL_SCHEMA_FILE).read_text(encoding="utf-8"))
        self._protocolId: str = protocolSchema["$id"]
        self._registry: Registry = Registry().with_resources([
            (caseSchema["$id"], Resource.from_contents(caseSchema)),
            (protocolSchema["$id"], Resource.from_contents(protocolSchema)),
        ])
        self._validators: dict[str, Draft202012Validator] = {}

    def errors(self, message: object, definition: str) -> list[str]:
        """Return schema errors for ``message`` against the named ``$defs`` entry."""
        validator = self._validators.get(definition)
        if validator is None:
            validator = Draft202012Validator({"$ref": f"{self._protocolId}#/$defs/{definition}"},
                                             registry=self._registry)
            self._validators[definition] = validator
        return [f"/{'/'.join(str(part) for part in error.absolute_path)}: {error.message}"
                for error in validator.iter_errors(message)]

    def check_response(self, request: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
        """Validate ``response`` as the reply to ``request`` and return it.

        Raises ``ProtocolViolation`` for a wrong request ID, an adapter-reported protocol error, or a response
        that matches neither the operation's success variant nor the protocol-error variant.
        """
        if response.get("requestId") != request["requestId"]:
            raise ProtocolViolation("request-id", f"response requestId {response.get('requestId')!r} "
                                                  f"does not match {request['requestId']!r}")
        if "protocolError" in response:
            problems = self.errors(response, "protocolErrorResponse")
            if problems:
                raise ProtocolViolation("invalid-response", "; ".join(problems))
            error = response["protocolError"]
            raise ProtocolViolation("protocol-error", f"{error['code']}: {error['message']}")
        definition = RESPONSE_DEFINITIONS[request["operation"]]
        problems = self.errors(response, definition)
        if problems:
            raise ProtocolViolation("invalid-response", f"not a valid {definition}: " + "; ".join(problems))
        return response
