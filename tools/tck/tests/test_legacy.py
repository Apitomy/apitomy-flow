"""Tests for the deterministic legacy-fixture migration (``flow_tck.legacy``) and its comparator regressions."""

import copy
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from flow_tck.corpus import Corpus, load_corpus
from flow_tck.legacy import (
    BROWSER,
    JAVA,
    LEGACY_FORMATS,
    PYTHON,
    BudgetParameters,
    LegacyFormatError,
    check_legacy_cases,
    expand_legacy,
    legacy_format,
    legacy_sources,
    materialize_budget_fixture,
    slug,
    topology_visit_counts,
)
from flow_tck.runner import CaseResult, evaluate_observations

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
CONFORMANCE: Path = REPO_ROOT / "conformance"
CORPUS_ROOT: Path = CONFORMANCE / "tck" / "v1"
REGRESSIONS: Path = CORPUS_ROOT / "harness-cases" / "migrated-regressions.json"


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return load_corpus(CORPUS_ROOT)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _cases_by_id(corpus: Corpus) -> dict[str, dict[str, Any]]:
    return {case["id"]: case for case in corpus.cases}


def test_unknown_legacy_format_fails(tmp_path: Path) -> None:
    source = tmp_path / "mystery.json"
    source.write_text("[]", encoding="utf-8")
    with pytest.raises(LegacyFormatError):
        legacy_format(source)
    with pytest.raises(LegacyFormatError):
        expand_legacy(source)


def test_every_legacy_file_has_a_closed_format() -> None:
    legacyFiles = sorted(path.name for path in CONFORMANCE.glob("*.json") if path.name != "workflow-v1.schema.json")
    assert legacyFiles == sorted(LEGACY_FORMATS)
    assert len({entry[0] for entry in LEGACY_FORMATS.values()}) == len(LEGACY_FORMATS)


def test_expansion_is_deterministic() -> None:
    for source in legacy_sources(CONFORMANCE):
        assert expand_legacy(source) == expand_legacy(source)


def test_committed_cases_equal_a_fresh_expansion() -> None:
    assert check_legacy_cases(CONFORMANCE) == []


def test_drift_is_detected(tmp_path: Path) -> None:
    copyRoot = tmp_path / "conformance"
    for path in CONFORMANCE.rglob("*"):
        if path.is_file():
            target = copyRoot / path.relative_to(CONFORMANCE)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    rows = _read(copyRoot / "budgets.json")
    rows[0]["resumes"] = 104
    (copyRoot / "budgets.json").write_text(json.dumps(rows), encoding="utf-8")
    problems = check_legacy_cases(copyRoot)
    assert problems and "cases/budgets.json" in problems[0]


def _provenance(corpus: Corpus) -> Counter[str]:
    return Counter(entry for case in corpus.cases for entry in case.get("provenance", []))


def test_every_legacy_vector_is_accounted_for(corpus: Corpus) -> None:
    provenance = _provenance(corpus)

    def count(source: str, name: str) -> int:
        return provenance[f"conformance/{source}#{name}"]

    for row in _read(CONFORMANCE / "expressions.json"):
        assert count("expressions.json", row["name"]) == 1, row["name"]
    for row in _read(CONFORMANCE / "validation.json"):
        assert count("validation.json", row["name"]) == 1, row["name"]
    for index, _row in enumerate(_read(CONFORMANCE / "config-invalid-v1.json")):
        assert count("config-invalid-v1.json", str(index)) == 1
    assert count("config-v1.json", "workflow") == 1
    for row in _read(CONFORMANCE / "routing.json"):
        assert count("routing.json", row["name"]) == 2, "definition and lifecycle cases"
    for row in _read(CONFORMANCE / "budgets.json"):
        assert count("budgets.json", row["name"]) == 3, "runtime, simulation run and simulation step"
    for row in _read(CONFORMANCE / "fork-budgets.json"):
        assert count("fork-budgets.json", row["name"]) == 3, "runtime, simulation run and simulation step"
    for row in _read(CONFORMANCE / "parallel-topology.json"):
        expected = 1 + (2 if "problem" in row else 4)
        assert count("parallel-topology.json", row["name"]) == expected, row["name"]
    for row in _read(CONFORMANCE / "content-revision.json"):
        assert count("content-revision.json", row["name"]) == 1
    for row in _read(CONFORMANCE / "changesets.json")["cases"]:
        assert count("changesets.json", row["name"]) == 1


def test_unsupported_expressions_are_java_positive_and_subset_negative(corpus: Corpus) -> None:
    cases = _cases_by_id(corpus)
    unsupported = [row for row in _read(CONFORMANCE / "expressions.json") if row.get("browser") == "unsupported"]
    assert unsupported
    for row in unsupported:
        case = next(c for c in cases.values() if c.get("provenance") == [f"conformance/expressions.json#{row['name']}"])
        assert case["requires"][0] == "expression-common-v1"
        byProfiles = {tuple(v["profiles"]): v["assertions"] for v in case["variants"]}
        java = {(a["path"], a["op"]): a.get("value") for a in byProfiles[(JAVA,)]}
        assert java[("/value", "equals")] == {"kind": "json", "value": row["value"]}
        assert java[("/classification", "equals")] == "supported"
        subset = {(a["path"], a["op"]): a.get("value") for a in byProfiles[(BROWSER, PYTHON)]}
        assert subset[("/classification", "equals")] == "unsupported"
        assert subset[("/error", "containsFields")] == {"category": "expression"}
        assert ("/value", "absent") in subset


def test_concatenation_is_common_supported_syntax(corpus: Corpus) -> None:
    cases = _cases_by_id(corpus)
    concatenations = [row for row in _read(CONFORMANCE / "expressions.json")
                      if "+=" in row["expression"] and not row["expression"].startswith("'[]")]
    assert len(concatenations) == 9
    for row in concatenations:
        case = cases[f"expression.common.{slug(row['name'])}"]
        assert case["requires"][0] == "expression-common-v1"
        assert "variants" not in case


def test_budget_materialization_substitutes_only_automatic_nodes() -> None:
    for parameters in (BudgetParameters(kind="resume", transitionsPerResume=4),
                       BudgetParameters(kind="fork", prefixMoves=3, children=2)):
        runtime = materialize_budget_fixture(parameters, JAVA)
        browser = materialize_budget_fixture(parameters, BROWSER)
        assert runtime == materialize_budget_fixture(parameters, PYTHON)
        assert runtime["edges"] == browser["edges"]
        for runtimeNode, browserNode in zip(runtime["nodes"], browser["nodes"], strict=True):
            if runtimeNode["id"].startswith("auto"):
                assert runtimeNode["type"] == "action" and runtimeNode["config"] == {"actionType": "complete"}
                assert browserNode["type"] == "wait" and browserNode["config"] == {}
            else:
                assert runtimeNode == browserNode
    with pytest.raises(ValueError):
        materialize_budget_fixture(BudgetParameters(kind="resume", transitionsPerResume=2), "unknown-v1")


def test_budget_cases_dispatch_the_materialized_workflows(corpus: Corpus) -> None:
    cases = _cases_by_id(corpus)
    for row in _read(CONFORMANCE / "fork-budgets.json"):
        parameters = BudgetParameters(kind="fork", prefixMoves=row["prefixMoves"], children=row["children"])
        runtime = next(c for c in cases.values() if c["id"].startswith("budget.fork.")
                       and c.get("provenance") == [f"conformance/fork-budgets.json#{row['name']}"]
                       and "simulation-step-v1" not in c["requires"])
        assert runtime["program"][0]["workflow"] == materialize_budget_fixture(parameters, JAVA)
        simulations = [c for c in cases.values() if c.get("provenance") == runtime["provenance"] and c is not runtime]
        assert {c["id"].rsplit(".", 1)[1] for c in simulations} == {"simulation-run", "simulation-step"}
        for simulation in simulations:
            assert simulation["program"][0]["workflow"] == materialize_budget_fixture(parameters, BROWSER)
        failed = row["status"] == "failed"
        for case in [runtime, *simulations]:
            atPersist = {a["path"]: a for a in case["assertions"] if a["at"] == "persist"}
            assert atPersist["/state/status"]["value"] == ("failed" if failed else "waiting")
            assert len(atPersist["/state/activeBranches"]["value"]) == row["arrived"]
            assert atPersist["/state/history"]["value"] == 1 + row["prefixMoves"] + row["arrived"]


def test_pinned_parallel_drivers_agree_with_legacy_visits(corpus: Corpus) -> None:
    characterization = _read(CORPUS_ROOT / "legacy-characterization.json")
    cases = _cases_by_id(corpus)
    for row in _read(CONFORMANCE / "parallel-topology.json"):
        if "problem" in row:
            continue
        name = slug(row["name"])
        for choose in (True, False):
            expected = next((c for c in row.get("cases", []) if c["choose"] == choose), None)
            for order in ("first", "last"):
                key = f"{name}.{'chosen' if choose else 'default'}-{order}"
                history = characterization["parallelDrivers"][key]["history"]
                counts = topology_visit_counts(row, history)
                if expected:
                    assert counts == expected["visits"], key
                    case = cases[f"parallel.topology.{key}"]
                    contexts = [a["value"] for a in case["assertions"] if a["path"] == "/state/context"]
                    assert contexts == [expected["context"]]
                else:
                    for nodeId, visits in row["visits"].items():
                        assert counts[nodeId] == visits, (key, nodeId)


def test_variant_deviations_list_their_cases(corpus: Corpus) -> None:
    listed = {deviation["id"]: set(deviation["caseIds"]) for deviation in corpus.deviations["deviations"]}
    for case in corpus.cases:
        for variant in case.get("variants", []):
            assert case["id"] in listed[variant["deviationId"]], (case["id"], variant["deviationId"])


def _mutate(observations: list[dict[str, Any]], mutation: dict[str, Any]) -> list[dict[str, Any]]:
    mutated = copy.deepcopy(observations)
    target = next(o for o in mutated if o["commandId"] == mutation["commandId"])
    *parents, last = mutation["pointer"].lstrip("/").split("/")
    for token in parents:
        target = target[int(token)] if isinstance(target, list) else target[token]
    if isinstance(target, list):
        index = int(last)
        if mutation["action"] == "remove":
            del target[index]
        elif mutation["action"] == "insert":
            target.insert(index, mutation["value"])
        else:
            target[index] = mutation["value"]
    elif mutation["action"] == "remove":
        del target[last]
    else:
        target[last] = mutation["value"]
    return mutated


def _evaluate_case(case: dict[str, Any], profile: str, observations: list[dict[str, Any]]) -> CaseResult:
    result = CaseResult(caseId=case["id"], category="", status="")
    evaluate_observations(case, profile, {"observations": observations}, result)
    return result


REGRESSION_DATA: dict[str, Any] = json.loads(REGRESSIONS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("recording", REGRESSION_DATA["recordings"], ids=lambda r: r["caseId"])
def test_recorded_observations_pass_the_migrated_case(corpus: Corpus, recording: dict[str, Any]) -> None:
    case = _cases_by_id(corpus)[recording["caseId"]]
    result = _evaluate_case(case, recording["profile"], recording["observations"])
    assert result.status == "passed", result.failures


@pytest.mark.parametrize("recording,mutation", [
    (recording, mutation) for recording in REGRESSION_DATA["recordings"] for mutation in recording["mutations"]],
    ids=lambda value: value.get("id", value.get("caseId")))
def test_regressions_fail_the_migrated_case(corpus: Corpus, recording: dict[str, Any],
                                            mutation: dict[str, Any]) -> None:
    case = _cases_by_id(corpus)[recording["caseId"]]
    result = _evaluate_case(case, recording["profile"], _mutate(recording["observations"], mutation))
    assert result.status == "failed"
    assert {failure["commandId"] for failure in result.failures} == {mutation["commandId"]}
