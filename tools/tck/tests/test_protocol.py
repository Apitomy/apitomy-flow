"""Tests for protocol request construction and response validation."""

import json
from pathlib import Path
from typing import Any

import pytest

from flow_tck.protocol import ProtocolValidator, ProtocolViolation, describe_request, execute_request

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
CORPUS_ROOT: Path = REPO_ROOT / "conformance" / "tck" / "v1"
VECTORS: Path = CORPUS_ROOT / "harness-cases" / "protocol.json"

CASE: dict[str, Any] = {
    "id": "expression.common.numeric-string-addition",
    "description": "metadata",
    "requires": ["expression-common-v1"],
    "provenance": ["somewhere"],
    "program": [{"id": "e", "op": "expression", "source": "42", "context": {}}],
    "assertions": [{"at": "e", "path": "/value", "op": "equals", "value": 42}],
    "variants": [{"profiles": ["python-runtime-v1"], "deviationId": "d",
                  "assertions": [{"at": "e", "path": "/value", "op": "equals", "value": 41}]}],
}


@pytest.fixture(scope="module")
def validator() -> ProtocolValidator:
    return ProtocolValidator(CORPUS_ROOT)


def test_execute_request_matches_brief_and_strips_expectations(validator: ProtocolValidator) -> None:
    request = execute_request(CASE)
    assert request == {
        "protocolVersion": 1,
        "requestId": "expression.common.numeric-string-addition",
        "operation": "execute",
        "caseId": "expression.common.numeric-string-addition",
        "program": [{"id": "e", "op": "expression", "source": "42", "context": {}}],
        "host": {},
    }
    assert validator.errors(request, "executeRequest") == []
    assert validator.errors(describe_request(), "describeRequest") == []


def _vectors() -> list[dict[str, Any]]:
    return list(json.loads(VECTORS.read_text(encoding="utf-8"))["vectors"])


@pytest.mark.parametrize("vector", _vectors(), ids=lambda vector: vector["id"])
def test_protocol_vector(validator: ProtocolValidator, vector: dict[str, Any]) -> None:
    problems = validator.errors(vector["message"], vector["definition"])
    assert (problems == []) is vector["valid"], problems


def test_check_response_rejects_wrong_request_id(validator: ProtocolValidator) -> None:
    request = execute_request(CASE)
    with pytest.raises(ProtocolViolation) as info:
        validator.check_response(request, {"protocolVersion": 1, "requestId": "other", "observations": []})
    assert info.value.kind == "request-id"


def test_check_response_surfaces_protocol_error(validator: ProtocolValidator) -> None:
    request = execute_request(CASE)
    response = {"protocolVersion": 1, "requestId": request["requestId"],
                "protocolError": {"code": "boom", "message": "bad"}}
    with pytest.raises(ProtocolViolation) as info:
        validator.check_response(request, response)
    assert info.value.kind == "protocol-error"


def test_check_response_rejects_wrong_variant(validator: ProtocolValidator) -> None:
    describe = describe_request()
    with pytest.raises(ProtocolViolation) as info:
        validator.check_response(describe, {"protocolVersion": 1, "requestId": "describe", "observations": []})
    assert info.value.kind == "invalid-response"


def test_check_response_accepts_observations(validator: ProtocolValidator) -> None:
    request = execute_request(CASE)
    response = {"protocolVersion": 1, "requestId": request["requestId"], "observations": [{"commandId": "e"}]}
    assert validator.check_response(request, response) is response


def test_check_response_rejects_non_conforming_observation(validator: ProtocolValidator) -> None:
    request = execute_request(CASE)
    response = {"protocolVersion": 1, "requestId": request["requestId"],
                "observations": [{"commandId": "e", "error": {"category": "exception"}}]}
    with pytest.raises(ProtocolViolation) as info:
        validator.check_response(request, response)
    assert info.value.kind == "invalid-response"
