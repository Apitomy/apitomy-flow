"""Interchange coordinator tests against fake producer/consumer adapters, before any real engine is involved."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_corpus import STARTER_CASE, withCases

from flow_tck.__main__ import main
from flow_tck.corpus import CorpusError, load_corpus
from flow_tck.interchange import InterchangeReport, run_interchange, wire_problems
from flow_tck.runner import AdapterConfig, ConfigError

TESTS_DIR: Path = Path(__file__).resolve().parent
FAKE: str = str(TESTS_DIR / "fake_wire_adapter.py")
WORKFLOW: dict[str, Any] = {"id": "w", "name": "W", "nodes": [], "edges": []}

INTERCHANGE_CASE: dict[str, Any] = {
    "id": "interchange.fake.linear-pending",
    "requires": ["routing-pending-v1", "runtime-wire-v1"],
    "program": [{"id": "start", "op": "start", "workflow": WORKFLOW, "context": {"n": 1}, "parkActions": True}],
    "assertions": [{"at": "start", "path": "/state/status", "op": "equals", "value": "waiting"}],
    "interchange": {
        "program": [{"id": "finish", "op": "complete", "result": {"status": "completed"}}],
        "assertions": [{"at": "finish", "path": "/state/status", "op": "equals", "value": "completed"},
                       {"at": "finish", "path": "/state/context", "op": "equals", "value": {"n": 1}}],
    },
}


def _adapter(mode: str, adapterId: str, profile: str = "java-runtime-v1", record: Path | None = None) -> AdapterConfig:
    command = (sys.executable, FAKE, mode, profile) + ((str(record),) if record is not None else ())
    return AdapterConfig(id=adapterId, profile=profile, command=command, cwd=TESTS_DIR)


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return withCases(tmp_path_factory.mktemp("interchange"), [STARTER_CASE, INTERCHANGE_CASE])


def _run(root: Path, sourceMode: str, targetMode: str, record: Path | None = None) -> InterchangeReport:
    return run_interchange(load_corpus(root), _adapter(sourceMode, "java"),
                           _adapter(targetMode, "python", "python-runtime-v1", record), None, timeout=10.0)


def test_correct_pair_passes_and_forwards_the_raw_wire(root: Path, tmp_path: Path) -> None:
    record = tmp_path / "received.json"
    report = _run(root, "correct", "correct", record)
    assert [(result.caseId, result.status) for result in report.results] == [
        ("interchange.fake.linear-pending", "passed")]
    assert report.passed
    exported = report.results[0].exportedInstance
    assert exported is not None and exported["hostExtra"] == {"keep": [1, None]}
    assert json.loads(record.read_text(encoding="utf-8")) == exported
    assert report.sourceImplementation == "fake-wire" and report.targetImplementation == "fake-wire"


@pytest.mark.parametrize(("sourceMode", "targetMode", "status", "fragment"), [
    ("export-protocol-error", "correct", "error", "export"),
    ("export-exit", "correct", "error", "export"),
    ("correct", "import-protocol-error", "error", "import"),
    ("correct", "import-exit", "error", "import"),
    ("correct", "import-harness-error", "failed", "scripted"),
    ("correct", "wrong-final", "failed", "/state/status"),
    ("correct", "lose-nanos", "failed", "/history/0/enteredOn"),
    ("correct", "rewrite-branch", "failed", "/history/1/branchId"),
    ("correct", "bad-new-timestamp", "failed", "/history/2/enteredOn"),
    ("correct", "drop-instance", "failed", "no instance wire"),
])
def test_producer_and_consumer_faults_never_pass(root: Path, sourceMode: str, targetMode: str, status: str,
                                                 fragment: str) -> None:
    report = _run(root, sourceMode, targetMode)
    [result] = report.results
    assert result.status == status
    assert fragment in result.reason + json.dumps(result.failures)
    assert not report.passed


def test_wire_problems_accept_new_instants_and_reject_changed_identity() -> None:
    exported = {"id": "i", "workflowId": "w", "createdOn": "2026-01-01T00:00:00.000000001Z",
                "updatedOn": "2026-01-01T00:00:00Z", "history": []}
    resumed = dict(exported, updatedOn="2026-12-14T10:00:00.123Z")
    assert wire_problems(exported, resumed) == []
    assert wire_problems(exported, dict(resumed, id="other")) == ["/id: 'other' != exported 'i'"]
    assert wire_problems(exported, dict(resumed, updatedOn=None)) == ["/updatedOn: missing or invalid instant None"]


def test_browser_profile_is_never_a_runtime_wire_endpoint(root: Path) -> None:
    browser = _adapter("correct", "browser", "browser-simulation-v1")
    with pytest.raises(ConfigError, match="runtime-wire-v1"):
        run_interchange(load_corpus(root), browser, _adapter("correct", "python", "python-runtime-v1"), None)


def test_no_selected_interchange_cases_is_not_green(root: Path) -> None:
    report = run_interchange(load_corpus(root), _adapter("correct", "java"),
                             _adapter("correct", "python", "python-runtime-v1"), "expression.*")
    assert report.results == []
    assert not report.passed


def test_interchange_case_rules_are_enforced(tmp_path: Path) -> None:
    case = json.loads(json.dumps(INTERCHANGE_CASE))
    case["requires"] = ["routing-pending-v1"]
    case["interchange"]["assertions"][0]["at"] = "ghost"
    with pytest.raises(CorpusError) as raised:
        load_corpus(withCases(tmp_path, [case]))
    message = str(raised.value)
    assert "interchange needs runtime-wire-v1" in message
    assert "interchange assertion targets unknown command 'ghost'" in message


def test_cli_runs_one_direction_and_writes_a_report(root: Path, tmp_path: Path) -> None:
    config = tmp_path / "adapters.json"
    config.write_text(json.dumps({"adapters": [
        {"id": "java", "profile": "java-runtime-v1", "command": [sys.executable, FAKE, "correct", "java-runtime-v1"],
         "cwd": str(TESTS_DIR)},
        {"id": "python", "profile": "python-runtime-v1",
         "command": [sys.executable, FAKE, "correct", "python-runtime-v1"], "cwd": str(TESTS_DIR)},
    ]}), encoding="utf-8")
    reports = tmp_path / "reports"
    arguments = ["--root", str(root), "--adapter-config", str(config), "--report-dir", str(reports)]
    assert main(["interchange", "--from", "python", "--to", "java", *arguments]) == 0
    written = json.loads((reports / "interchange-python-java.json").read_text(encoding="utf-8"))
    assert written["from"] == "python" and written["to"] == "java" and written["passed"] is True
    assert written["results"][0]["status"] == "passed"
    assert main(["interchange", "--from", "python", "--to", "nope", *arguments]) == 2


@pytest.mark.parametrize("targetMode", ["wrong-final", "import-exit"])
def test_cli_exits_nonzero_when_any_case_fails_or_errors(root: Path, tmp_path: Path, targetMode: str) -> None:
    config = tmp_path / "adapters.json"
    config.write_text(json.dumps({"adapters": [
        {"id": "java", "profile": "java-runtime-v1", "command": [sys.executable, FAKE, "correct", "java-runtime-v1"],
         "cwd": str(TESTS_DIR)},
        {"id": "python", "profile": "python-runtime-v1",
         "command": [sys.executable, FAKE, targetMode, "python-runtime-v1"], "cwd": str(TESTS_DIR)},
    ]}), encoding="utf-8")
    arguments = ["--root", str(root), "--adapter-config", str(config), "--report-dir", str(tmp_path / "reports")]
    assert main(["interchange", "--from", "java", "--to", "python", *arguments]) == 1


SEED_INSTANCE: dict[str, Any] = {
    "id": "seed-1", "workflowId": "w", "currentNodeId": "act", "status": "waiting", "context": {"n": 1},
    "history": [
        {"nodeId": "start", "branchId": "root", "edgeId": None, "enteredOn": "2026-01-01T00:00:00.123456789Z",
         "completedOn": "2026-01-01T00:00:00.123456789Z", "output": {}},
        {"nodeId": "act", "branchId": "root", "edgeId": "e1", "enteredOn": "2026-01-01T00:00:00.223456789Z",
         "completedOn": None, "output": None}],
    "activeBranches": [{"branchId": "root", "nodeId": "act"}], "joinArrivals": {}, "failureReason": None,
    "createdOn": "2026-01-01T00:00:00.123456789Z", "updatedOn": "2026-01-01T00:00:00.323456789Z",
}
SEEDED_CASE: dict[str, Any] = {
    "id": "interchange.fake.seeded",
    "requires": ["routing-pending-v1", "runtime-wire-v1"],
    "program": [{"id": "finish", "op": "complete", "result": {"status": "completed"}}],
    "assertions": [{"at": "finish", "path": "/state/status", "op": "equals", "value": "completed"}],
    "interchange": {
        "seed": {"workflow": WORKFLOW, "instance": SEED_INSTANCE},
        "program": [{"id": "again", "op": "complete", "result": {"status": "completed"}}],
        "assertions": [{"at": "again", "path": "/state/status", "op": "equals", "value": "completed"}],
    },
}


@pytest.fixture(scope="module")
def seededRoot(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return withCases(tmp_path_factory.mktemp("seeded"), [STARTER_CASE, SEEDED_CASE])


def test_seeded_case_imports_the_fixed_wire_on_both_sides(seededRoot: Path, tmp_path: Path) -> None:
    record = tmp_path / "received.json"
    report = _run(seededRoot, "correct", "correct", record)
    [result] = report.results
    assert result.status == "passed", result.reason
    assert result.exportedInstance is not None
    assert result.exportedInstance["history"][0]["enteredOn"] == "2026-01-01T00:00:00.123456789Z"
    assert json.loads(record.read_text(encoding="utf-8")) == result.exportedInstance


@pytest.mark.parametrize(("sourceMode", "targetMode"), [("lose-nanos", "correct"), ("correct", "lose-nanos")])
def test_seeded_case_fails_when_either_side_loses_seed_precision(seededRoot: Path, sourceMode: str,
                                                                 targetMode: str) -> None:
    [result] = _run(seededRoot, sourceMode, targetMode).results
    assert result.status == "failed"
    assert "/history/0/enteredOn" in result.reason


def test_seeded_case_runs_as_an_import_in_a_plain_run(seededRoot: Path, tmp_path: Path) -> None:
    from flow_tck.runner import run_cases
    record = tmp_path / "received.json"
    config = _adapter("correct", "java", record=record)
    report = run_cases(load_corpus(seededRoot), [config], "interchange.fake.seeded", timeout=10.0)
    assert [result.status for result in report.adapters[0].results] == ["passed"]
    assert json.loads(record.read_text(encoding="utf-8")) == SEED_INSTANCE
