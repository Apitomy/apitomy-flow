"""End-to-end runner tests against deliberately correct and broken fake adapters."""

import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

import pytest
from test_corpus import STARTER_CASE, withCases

from flow_tck.__main__ import main
from flow_tck.corpus import Corpus, CorpusError, load_corpus
from flow_tck.runner import AdapterConfig, ConfigError, load_adapter_configs, run_cases

TESTS_DIR: Path = Path(__file__).resolve().parent
REPO_ROOT: Path = TESTS_DIR.parents[2]
FAKE: str = str(TESTS_DIR / "fake_adapter.py")


def _adapter(mode: str, profile: str = "java-runtime-v1", adapterId: str = "fake") -> AdapterConfig:
    return AdapterConfig(id=adapterId, profile=profile, command=(sys.executable, FAKE, mode, profile), cwd=TESTS_DIR)


@pytest.fixture(scope="module")
def starterRoot(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The committed contract files with only the starter case, so runner behavior is tested in isolation."""
    return withCases(tmp_path_factory.mktemp("starter"), [STARTER_CASE])


@pytest.fixture(scope="module")
def corpus(starterRoot: Path) -> Corpus:
    return load_corpus(starterRoot)


def _statuses(report: Any) -> dict[str, str]:
    return {result.caseId: result.status for result in report.adapters[0].results}


def test_correct_adapter_passes(corpus: Corpus) -> None:
    report = run_cases(corpus, [_adapter("correct")], None)
    assert _statuses(report) == {"expression.common.numeric-string-addition": "passed"}
    adapterReport = report.adapters[0]
    assert adapterReport.implementation == "fake-adapter"
    assert adapterReport.revision == "fake-revision"
    assert adapterReport.corpusDigest == corpus.digest
    assert report.passed


@pytest.mark.parametrize("mode", ["wrong-result", "invalid-json", "extra-stdout", "wrong-request-id",
                                  "exit", "unknown-observation", "missing-observation", "oversized"])
def test_broken_adapter_never_passes(corpus: Corpus, mode: str) -> None:
    report = run_cases(corpus, [_adapter(mode)], None, timeout=10.0, max_response_bytes=2048)
    assert set(_statuses(report).values()) <= {"failed", "error"}
    assert not report.passed


def test_wrong_result_reports_pointer_and_values(corpus: Corpus) -> None:
    result = run_cases(corpus, [_adapter("wrong-result")], None).adapters[0].results[0]
    assert result.status == "failed"
    failure = result.failures[0]
    assert failure["commandId"] == "evaluate"
    assert failure["pointer"] == "/value"
    assert failure["expected"] == {"kind": "json", "value": 42}
    assert failure["actual"] == {"kind": "json", "value": "wrong"}


def test_timeout_is_an_error(corpus: Corpus) -> None:
    report = run_cases(corpus, [_adapter("timeout")], None, timeout=0.5)
    assert _statuses(report) == {"expression.common.numeric-string-addition": "error"}


def test_missing_capability_fails_every_case(corpus: Corpus) -> None:
    report = run_cases(corpus, [_adapter("missing-capability")], None)
    assert set(_statuses(report).values()) == {"error"}
    assert "capabilit" in report.adapters[0].results[0].reason


def test_profile_mismatch_is_an_error(corpus: Corpus) -> None:
    config = AdapterConfig(id="fake", profile="python-runtime-v1",
                           command=(sys.executable, FAKE, "correct", "java-runtime-v1"), cwd=TESTS_DIR)
    assert set(_statuses(run_cases(corpus, [config], None)).values()) == {"error"}


def test_zero_applicable_cases_is_not_green(corpus: Corpus) -> None:
    report = run_cases(corpus, [_adapter("correct")], "no.such.case.*")
    assert report.adapters[0].results == []
    assert not report.passed


def _scratch_corpus(tmpPath: Path, extraCases: list[dict[str, Any]]) -> Path:
    return withCases(tmpPath, [STARTER_CASE, *extraCases])


def test_not_applicable_is_explicit_and_unsupported_negative_cases_run(tmp_path: Path) -> None:
    subsetOnly = {"id": "expression.subset.literal", "requires": ["expression-subset-v1"],
                  "program": [{"id": "e", "op": "expression", "source": "7"}],
                  "assertions": [{"at": "e", "path": "/value/value", "op": "equals", "value": 7}]}
    unsupported = {"id": "expression.common.unsupported-call", "requires": ["expression-common-v1"],
                   "program": [{"id": "e", "op": "expression", "source": "foo()"}],
                   "assertions": [{"at": "e", "path": "/classification", "op": "equals", "value": "unsupported"}]}
    corpus = load_corpus(_scratch_corpus(tmp_path, [subsetOnly, unsupported]))
    report = run_cases(corpus, [_adapter("correct", "java-runtime-v1")], None)
    results = {result.caseId: result for result in report.adapters[0].results}
    assert results["expression.subset.literal"].status == "notApplicable"
    assert "expression-subset-v1" in results["expression.subset.literal"].reason
    assert results["expression.common.unsupported-call"].status == "passed"
    assert report.passed


def test_case_filter_is_a_glob(tmp_path: Path) -> None:
    extra = {"id": "expression.common.literal", "requires": ["expression-common-v1"],
             "program": [{"id": "e", "op": "expression", "source": "true"}],
             "assertions": [{"at": "e", "path": "/condition", "op": "equals", "value": True}]}
    corpus = load_corpus(_scratch_corpus(tmp_path, [extra]))
    report = run_cases(corpus, [_adapter("correct")], "*.literal")
    assert _statuses(report) == {"expression.common.literal": "passed"}


def test_command_must_match_required_capability(tmp_path: Path) -> None:
    bad = {"id": "expression.common.steps", "requires": ["expression-common-v1"],
           "program": [{"id": "s", "op": "step"}],
           "assertions": [{"at": "s", "path": "", "op": "present"}]}
    with pytest.raises(CorpusError) as info:
        load_corpus(_scratch_corpus(tmp_path, [bad]))
    assert any("command 's'" in problem and "step" in problem for problem in info.value.problems)


def test_adapter_config_resolves_cwd_against_repo_root(tmp_path: Path) -> None:
    configPath = tmp_path / "adapters.json"
    configPath.write_text(json.dumps({"adapters": [
        {"id": "java", "profile": "java-runtime-v1", "command": ["java", "-jar", "a.jar"], "cwd": "engine-java"}]}))
    configs = load_adapter_configs(configPath, REPO_ROOT)
    assert configs == [AdapterConfig("java", "java-runtime-v1", ("java", "-jar", "a.jar"), REPO_ROOT / "engine-java")]
    with pytest.raises(ConfigError):
        load_adapter_configs(tmp_path / "missing.json", REPO_ROOT)
    configPath.write_text(json.dumps({"adapters": [{"id": "java", "profile": "p", "command": "java -jar"}]}))
    with pytest.raises(ConfigError):
        load_adapter_configs(configPath, REPO_ROOT)


def _write_config(tmpPath: Path, mode: str) -> Path:
    configPath = tmpPath / "adapters.json"
    configPath.write_text(json.dumps({"adapters": [
        {"id": "fake", "profile": "java-runtime-v1", "command": [sys.executable, FAKE, mode, "java-runtime-v1"],
         "cwd": str(TESTS_DIR)}]}), encoding="utf-8")
    return configPath


def test_cli_run_writes_reports_and_exit_codes(tmp_path: Path, starterRoot: Path,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    reportDir = tmp_path / "reports"
    assert main(["run", "--root", str(starterRoot), "--adapter-config", str(_write_config(tmp_path, "correct")),
                 "--report-dir", str(reportDir)]) == 0
    data = json.loads((reportDir / "fake.json").read_text(encoding="utf-8"))
    assert data["corpusDigest"] and data["profile"] == "java-runtime-v1" and data["revision"] == "fake-revision"
    assert data["totals"]["passed"] == 1
    assert data["results"][0]["observations"][0]["commandId"] == "evaluate"
    suite = ElementTree.parse(reportDir / "fake.xml").getroot()
    assert suite.get("tests") == "1" and suite.get("failures") == "0"

    assert main(["run", "--root", str(starterRoot), "--adapter-config",
                 str(_write_config(tmp_path, "wrong-result")), "--report-dir", str(reportDir)]) == 1
    suite = ElementTree.parse(reportDir / "fake.xml").getroot()
    assert suite.get("failures") == "1"
    assert "/value" in capsys.readouterr().out


def test_cli_compare_reports_observation_differences(tmp_path: Path, starterRoot: Path,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good"
    bad = tmp_path / "bad"
    root = ["--root", str(starterRoot)]
    main(["run", *root, "--adapter-config", str(_write_config(tmp_path, "correct")), "--report-dir", str(good)])
    main(["run", *root, "--adapter-config", str(_write_config(tmp_path, "wrong-result")), "--report-dir", str(bad)])
    capsys.readouterr()
    assert main(["compare", *root, str(good / "fake.json"), str(good / "fake.json")]) == 0
    assert main(["compare", *root, str(good / "fake.json"), str(bad / "fake.json")]) == 1
    assert "expression.common.numeric-string-addition" in capsys.readouterr().out


def test_cli_missing_config_is_clear_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--adapter-config", str(tmp_path / "nope.json")]) == 2
    assert "adapter config" in capsys.readouterr().err


def test_cli_unknown_adapter_selection_is_error(tmp_path: Path) -> None:
    assert main(["run", "--adapter-config", str(_write_config(tmp_path, "correct")), "--adapter", "ghost"]) == 2


def test_cli_validate_default_root_ignores_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["validate"]) == 0
    assert main(["validate", "--root", str(tmp_path)]) == 1


def test_cli_strict_rejects_pending_inventory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _scratch_corpus(tmp_path, [])
    mapPath = root / "migration-map.json"
    migration = json.loads(mapPath.read_text())
    first = migration["records"][0]
    first.update(disposition="pending", caseIds=[], behaviorIds=[])
    first.pop("reason", None)
    mapPath.write_text(json.dumps(migration))
    assert main(["run", "--root", str(root), "--adapter-config", str(_write_config(tmp_path, "correct")),
                 "--report-dir", str(tmp_path / "r"), "--strict"]) == 1
    assert "pending" in capsys.readouterr().out


@pytest.mark.parametrize("restartMode", ["crash-then-wrong-profile", "crash-then-missing-capability"])
def test_restarted_adapter_is_re_described(tmp_path: Path, restartMode: str) -> None:
    extra = {"id": "expression.common.literal", "requires": ["expression-common-v1"],
             "program": [{"id": "e", "op": "expression", "source": "true"}],
             "assertions": [{"at": "e", "path": "/condition", "op": "equals", "value": True}]}
    corpus = load_corpus(_scratch_corpus(tmp_path, [extra]))
    config = AdapterConfig(id="fake", profile="java-runtime-v1",
                           command=(sys.executable, FAKE, restartMode, "java-runtime-v1", str(tmp_path / "marker")),
                           cwd=TESTS_DIR)
    report = run_cases(corpus, [config], None)
    results = report.adapters[0].results
    assert [result.status for result in results] == ["error", "error"]
    assert "exited" in results[0].reason
    assert "describe" in results[1].reason
    assert not report.passed


def test_cli_strict_rejects_deviations_without_cases(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _scratch_corpus(tmp_path, [])
    assert main(["run", "--root", str(root), "--adapter-config", str(_write_config(tmp_path, "correct")),
                 "--report-dir", str(tmp_path / "r"), "--strict"]) == 1
    assert "names no cases" in capsys.readouterr().out
