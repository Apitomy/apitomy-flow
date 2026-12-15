"""Coverage accounting (migration matrix section 1) on small scratch corpora."""

import json
from pathlib import Path
from typing import Any

from test_corpus import STARTER_CASE, readJson, withCases, writeJson

from flow_tck.__main__ import main
from flow_tck.corpus import load_corpus
from flow_tck.coverage import coverage_metrics, metric_problems, record_behaviors

RUNTIME_CASE: dict[str, Any] = {
    "id": "lifecycle.fake.runtime-only",
    "requires": ["runtime-host-v1"],
    "program": [{"id": "start", "op": "start", "workflow": {"id": "w", "name": "W", "nodes": [], "edges": []}}],
    "assertions": [{"at": "start", "path": "/state/status", "op": "equals", "value": "completed"}],
}


def _record(sourceId: str, disposition: str, caseIds: list[str], **extra: Any) -> dict[str, Any]:
    return {"sourceId": sourceId, "sourceFile": sourceId.split("#")[0], "sourceSymbol": sourceId.split("#")[1],
            "category": "test", "behaviorIds": [], "caseIds": caseIds, "disposition": disposition, **extra}


def _corpus(tmp_path: Path, records: list[dict[str, Any]]) -> Path:
    root = withCases(tmp_path, [STARTER_CASE, RUNTIME_CASE])
    data = readJson(root / "migration-map.json")
    data["records"] = records
    writeJson(root / "migration-map.json", data)
    return root


def test_record_behaviors_use_case_stems_and_fall_back_to_the_source() -> None:
    record = _record("a.java#A.t", "shared", ["history.x", "history.x.info", "history.y"])
    assert record_behaviors(record) == ["history.x", "history.y"]
    assert record_behaviors(_record("a.java#A.n", "native", [], reason="r")) == ["a.java#A.n"]
    assert record_behaviors(dict(record, behaviorIds=["named"])) == ["named"]


def test_metrics_separate_shared_breadth_native_and_eligible_remainders(tmp_path: Path) -> None:
    root = _corpus(tmp_path, [
        _record("a.java#A.common", "shared", [STARTER_CASE["id"]]),
        _record("a.java#A.runtime", "shared", [RUNTIME_CASE["id"]]),
        _record("a.java#A.split", "native", [STARTER_CASE["id"]], reason="identity residual"),
        _record("a.java#A.api", "native", [], reason="Java API"),
        _record("a.java#A.todo", "native", [], reason="not yet", jsonObservable=True),
    ])
    metrics = coverage_metrics(load_corpus(root))
    assert metrics["behaviors"] == 4
    assert metrics["eligibleBehaviors"] == 3
    assert metrics["sharedEligibleBehaviors"] == 2
    assert metrics["sharedBehaviorBreadth"] == {"allThree": 1, "javaPythonOnly": 1, "other": 0}
    assert metrics["nativeOnlyBehaviors"] == 1 and metrics["nativeOnlyByReason"] == {"Java API": 1}
    assert metrics["eligibleUnsharedBehaviors"] == ["a.java#A.todo"]
    assert metrics["notApplicableCases"]["browser-simulation-v1"] == 1
    problems = metric_problems(metrics)
    assert any("below 90%" in problem for problem in problems)
    assert any("required capability without cases" in problem for problem in problems)


def test_pending_records_fail_the_gate(tmp_path: Path) -> None:
    root = _corpus(tmp_path, [_record("a.java#A.p", "pending", [])])
    assert any("pending" in problem for problem in metric_problems(coverage_metrics(load_corpus(root))))


def test_committed_corpus_meets_the_gate() -> None:
    metrics = coverage_metrics(load_corpus(Path(__file__).resolve().parents[3] / "conformance" / "tck" / "v1"))
    assert metric_problems(metrics) == []
    assert metrics["sharedEligibleShare"] >= 0.9


def test_inventory_cli_writes_metrics_json(tmp_path: Path) -> None:
    target = tmp_path / "coverage.json"
    main(["inventory", "--json", str(target)])
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["pendingBehaviors"] == 0 and written["corpusDigest"]
