"""Process smoke tests for the Python TCK adapter (``python -m tck_adapter``)."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from apitomy_flow import Instant
from tck_adapter.protocol import CAPABILITIES, PROFILE, source_revision
from tck_adapter.session import Session

PYTHON_DIR = Path(__file__).resolve().parents[1]

LINEAR = {
    "id": "linear",
    "name": "Linear",
    "nodes": [
        {"id": "start", "type": "start", "name": "Start"},
        {"id": "act", "type": "action", "name": "Act", "config": {"actionType": "work"}},
        {"id": "end", "type": "end", "name": "End"},
    ],
    "edges": [
        {"id": "e1", "source": "start", "target": "act"},
        {"id": "e2", "source": "act", "target": "end"},
    ],
}


def _adapter(*requests: object) -> list[dict[str, Any]]:
    """Send raw request lines to a fresh adapter process and return the parsed response lines."""
    lines = "".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in requests)
    completed = subprocess.run(
        [sys.executable, "-m", "tck_adapter"],
        cwd=PYTHON_DIR,
        input=lines,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return [json.loads(line) for line in completed.stdout.splitlines()]


def _request(
    requestId: str,
    program: list[dict[str, Any]],
    host: dict[str, Any] | None = None,
    operation: str = "execute",
    **extra: object,
) -> dict[str, Any]:
    return {
        "protocolVersion": 1,
        "requestId": requestId,
        "operation": operation,
        "caseId": "smoke.case",
        "program": program,
        "host": host or {},
        **extra,
    }


def _start(instanceId: str = "i-1") -> dict[str, Any]:
    return {"id": "start", "op": "start", "workflow": LINEAR, "instanceId": instanceId}


def test_describe_claims_profile_capabilities_with_document_tools_extra() -> None:
    [response] = _adapter({"protocolVersion": 1, "requestId": "d", "operation": "describe"})
    assert response["profile"] == PROFILE == "python-runtime-v1"
    assert response["capabilities"] == list(CAPABILITIES)
    assert "document-tools-v1" in response["capabilities"]
    assert "expression-jakarta-v1" not in response["capabilities"]


def test_describe_reports_the_git_revision_unless_overridden(monkeypatch: Any) -> None:
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.delenv("APITOMY_TCK_REVISION", raising=False)
    assert source_revision() == head
    monkeypatch.setenv("APITOMY_TCK_REVISION", "override")
    assert source_revision() == "override"


def test_revision_falls_back_to_unknown_outside_a_checkout(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.delenv("APITOMY_TCK_REVISION", raising=False)
    assert source_revision(tmp_path) == "unknown"


def test_two_consecutive_runs_are_independent() -> None:
    host = {"executors": {"work": {"responses": [{"kind": "result", "status": "completed", "output": {"n": 1}}]}}}
    first, second = _adapter(_request("r1", [_start()], host), _request("r2", [_start()], host))
    for response in (first, second):
        assert "harnessErrors" not in response
        [observation] = response["observations"]
        assert observation["state"]["status"] == "completed"
        assert [call["nodeId"] for call in observation["executorCalls"]] == ["act"]


def test_protocol_errors_do_not_stop_the_loop() -> None:
    responses = _adapter(
        "not json",
        {"protocolVersion": 2, "requestId": "v", "operation": "describe"},
        {"protocolVersion": 1, "requestId": "u", "operation": "nope"},
        {"protocolVersion": 1, "requestId": "f", "operation": "describe", "extra": 1},
        {"protocolVersion": 1, "requestId": "ok", "operation": "describe"},
    )
    codes = [response.get("protocolError", {}).get("code") for response in responses]
    assert codes == ["malformed-request", "unsupported-protocol-version", "unknown-operation", "invalid-request", None]
    assert responses[0]["requestId"] is None


def test_malformed_host_result_is_observed_and_invalid_script_is_a_harness_error() -> None:
    host = {"executors": {"work": {"responses": [{"kind": "malformed", "form": "nullStatus"}]}}}
    [response] = _adapter(_request("m", [_start()], host))
    observation = response["observations"][0]
    assert observation["executorCalls"][0]["response"] == "nullStatus"
    assert observation["state"]["status"] == "failed"
    assert "harnessErrors" not in response
    bad = {"executors": {"work": {"responses": [{"kind": "mystery"}]}}}
    [response] = _adapter(_request("b", [_start()], bad))
    assert response["observations"][0]["executorCalls"][0]["response"] == "invalid"
    assert [error["kind"] for error in response["harnessErrors"]] == ["invalidScript"]


def test_exhausted_script_is_a_harness_error_even_when_the_engine_catches_it() -> None:
    [response] = _adapter(_request("x", [_start()], {"executors": {"work": {"responses": []}}}))
    observation = response["observations"][0]
    assert observation["executorCalls"][0]["response"] == "exhausted"
    assert observation["state"]["status"] == "failed"
    assert [(e["kind"], e["commandId"]) for e in response["harnessErrors"]] == [("scriptExhausted", "start")]


def test_unsupported_expression_and_commands() -> None:
    program: list[dict[str, Any]] = [
        {"id": "jakarta", "op": "expression", "source": "context.items.stream().count()", "context": {"items": []}},
        {"id": "step", "op": "step"},
        {"id": "revision", "op": "revision", "document": {"nodes": [{"position": {}}]}},
    ]
    [response] = _adapter(_request("e", program))
    jakarta = response["observations"][0]
    assert jakarta["classification"] == "unsupported"
    assert jakarta["error"]["category"] == "expression"
    assert "value" not in jakarta
    assert [(e["kind"], e["commandId"]) for e in response["harnessErrors"]] == [
        ("unsupportedCommand", "step"),
    ]
    assert response["observations"][2]["revision"].startswith("sha256:")


def test_export_then_import_resumes_from_real_wire() -> None:
    program = [{"id": "start", "op": "start", "workflow": LINEAR, "instanceId": "i-9", "parkActions": True}]
    [exported] = _adapter(_request("x", program, operation="export"))
    assert exported["instance"]["id"] == "i-9" and exported["instance"]["status"] == "waiting"
    assert exported["workflow"]["id"] == "linear"
    resume = [{"id": "done", "op": "complete", "result": {"status": "completed", "output": {"ok": True}}}]
    [imported] = _adapter(
        _request("i", resume, operation="import", workflow=exported["workflow"], instance=exported["instance"])
    )
    state = imported["observations"][0]["state"]
    assert "harnessErrors" not in imported
    assert state["instanceId"] == "i-9" and state["status"] == "completed"
    assert [visit["nodeId"] for visit in state["history"]] == ["start", "act", "end"]
    assert imported["workflow"] == exported["workflow"]
    assert imported["instance"]["status"] == "completed"
    assert imported["instance"]["createdOn"] == exported["instance"]["createdOn"]


def test_export_without_instance_is_a_harness_error() -> None:
    [response] = _adapter(_request("n", [{"id": "v", "op": "validate", "workflow": LINEAR}], operation="export"))
    assert response["instance"] == {}
    assert [error["kind"] for error in response["harnessErrors"]] == ["adapterFailure"]


def test_export_preserves_nanosecond_instants() -> None:
    clock = Instant.of_epoch_nanos(1_765_000_000_123_456_789)
    program = [{"id": "start", "op": "start", "workflow": LINEAR, "instanceId": "i-n", "parkActions": True}]
    response = Session(clock=lambda: clock).run(_request("n", program, operation="export"))
    assert response["instance"]["createdOn"] == "2025-12-06T05:46:40.123456789Z"
    assert response["instance"]["createdOn"] == str(clock)


def test_validate_reports_codec_boundary_failure_as_definition_error() -> None:
    workflow = json.loads(json.dumps(LINEAR))
    workflow["edges"][0]["priority"] = "1"
    [response] = _adapter(_request("v", [{"id": "validate", "op": "validate", "workflow": workflow}]))
    observation = response["observations"][0]
    assert "harnessErrors" not in response
    assert observation["error"]["category"] == "definition"
    assert "problems" not in observation
