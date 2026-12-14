"""Tests for the adapter subprocess boundary: lifecycle, framing, timeouts and output limits."""

import sys
from pathlib import Path
from typing import Any

import pytest

from flow_tck.process import AdapterError, AdapterProcess

TESTS_DIR: Path = Path(__file__).resolve().parent
FAKE: str = str(TESTS_DIR / "fake_adapter.py")


def _request(requestId: str, source: str = "42", host: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"protocolVersion": 1, "requestId": requestId, "operation": "execute", "caseId": requestId,
            "program": [{"id": "e", "op": "expression", "source": source, "context": {}}], "host": host or {}}


def _start(mode: str, timeout: float = 10.0, maxResponseBytes: int = 16 * 1024 * 1024) -> AdapterProcess:
    return AdapterProcess([sys.executable, FAKE, mode], TESTS_DIR, timeout, max_response_bytes=maxResponseBytes)


def test_two_sequential_requests_share_one_isolated_process() -> None:
    with _start("correct") as adapter:
        first = adapter.request(_request("case.one", host={"executors": {"charge": {"responses": []}}}))
        pid = adapter.pid
        second = adapter.request(_request("case.two"))
        assert adapter.pid == pid
    assert first["observations"][0]["executorCalls"] == ["charge"]
    assert second["requestId"] == "case.two"
    assert second["observations"][0]["executorCalls"] == []
    assert second["observations"][0]["value"] == {"kind": "json", "value": 42}


@pytest.mark.parametrize("mode, kind", [
    ("invalid-json", "invalid-json"),
    ("extra-stdout", "invalid-json"),
    ("exit", "exited"),
])
def test_broken_transport_raises(mode: str, kind: str) -> None:
    with _start(mode) as adapter, pytest.raises(AdapterError) as info:
        adapter.request(_request("case.one"))
    assert info.value.kind == kind


def test_exit_reports_stderr() -> None:
    with _start("exit") as adapter, pytest.raises(AdapterError) as info:
        adapter.request(_request("case.one"))
    assert "fake adapter received execute" in info.value.stderr


def test_timeout_kills_process() -> None:
    adapter = _start("timeout", timeout=0.5)
    with adapter, pytest.raises(AdapterError) as info:
        adapter.request(_request("case.slow"))
    assert info.value.kind == "timeout"
    assert "case.slow" in str(info.value)
    assert adapter.returncode is not None


def test_oversized_response_fails_clearly() -> None:
    with _start("oversized", maxResponseBytes=1024) as adapter, pytest.raises(AdapterError) as info:
        adapter.request(_request("case.big"))
    assert info.value.kind == "oversized"


def test_duplicate_response_is_unsolicited_output() -> None:
    with _start("duplicate-response") as adapter:
        adapter.request(_request("case.one"))
        with pytest.raises(AdapterError) as info:
            adapter.request(_request("case.two"))
    assert info.value.kind == "unsolicited-output"


def test_duplicate_response_detected_at_close() -> None:
    adapter = _start("duplicate-response")
    adapter.request(_request("case.one"))
    with pytest.raises(AdapterError) as info:
        adapter.close()
    assert info.value.kind == "unsolicited-output"


def test_cleanup_on_exception() -> None:
    adapter = _start("correct")
    with pytest.raises(RuntimeError), adapter:
        raise RuntimeError("boom")
    assert adapter.returncode is not None


def test_missing_executable_is_adapter_error() -> None:
    with pytest.raises(AdapterError) as info:
        AdapterProcess([str(TESTS_DIR / "does-not-exist")], TESTS_DIR, 1.0)
    assert info.value.kind == "start-failed"


def test_stdout_closed_but_process_running_is_exited_error() -> None:
    adapter = AdapterProcess([sys.executable, FAKE, "close-stdout"], TESTS_DIR, 10.0, close_grace=0.5)
    with adapter, pytest.raises(AdapterError) as info:
        adapter.request(_request("case.one"))
    assert info.value.kind == "exited"
    assert adapter.returncode is not None
