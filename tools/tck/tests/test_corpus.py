"""Contract tests for the versioned conformance corpus loader and schemas."""

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from flow_tck.corpus import Corpus, CorpusError, load_corpus

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
CORPUS_ROOT: Path = REPO_ROOT / "conformance" / "tck" / "v1"

STARTER_CASE: dict[str, Any] = {
    "id": "expression.common.numeric-string-addition",
    "requires": ["expression-common-v1"],
    "program": [{
        "id": "evaluate", "op": "expression",
        "source": "context.amount + 2", "context": {"amount": "40"}
    }],
    "assertions": [
        {"at": "evaluate", "path": "/classification", "op": "equals", "value": "supported"},
        {"at": "evaluate", "path": "/value", "op": "equals",
         "value": {"kind": "json", "value": 42}},
        {"at": "evaluate", "path": "/condition", "op": "equals", "value": False}
    ]
}


def copyCorpus(tmpPath: Path) -> Path:
    """Copy the committed corpus into a scratch directory."""
    target = tmpPath / "v1"
    shutil.copytree(CORPUS_ROOT, target)
    return target


def readJson(path: Path) -> Any:
    """Read a JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def writeJson(path: Path, data: Any) -> None:
    """Write a JSON file."""
    path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")


def withCases(tmpPath: Path, cases: list[dict[str, Any]]) -> Path:
    """Build a scratch corpus whose only case file contains the given cases."""
    root = copyCorpus(tmpPath)
    for path in (root / "cases").glob("*.json"):
        path.unlink()
    writeJson(root / "cases" / "expressions.json", {"schemaVersion": 1, "cases": cases})
    manifest = readJson(root / "manifest.json")
    manifest["caseFiles"] = [{
        "path": "cases/expressions.json", "category": "expressions",
        "caseIds": [case.get("id") for case in cases],
    }]
    writeJson(root / "manifest.json", manifest)
    deviations = readJson(root / "deviations.json")
    caseIds = {case.get("id") for case in cases}
    for deviation in deviations["deviations"]:
        deviation["caseIds"] = [caseId for caseId in deviation["caseIds"] if caseId in caseIds]
    writeJson(root / "deviations.json", deviations)
    return root


def mutatedStarter(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Return a deep copy of the starter case after applying a mutation."""
    case = copy.deepcopy(STARTER_CASE)
    mutate(case)
    return case


def problemsOf(root: Path) -> list[str]:
    """Load a corpus that is expected to be invalid and return its problems."""
    with pytest.raises(CorpusError) as caught:
        load_corpus(root)
    return caught.value.problems


def test_committed_corpus_loads() -> None:
    corpus = load_corpus(CORPUS_ROOT)
    assert isinstance(corpus, Corpus)
    assert {case["id"] for case in corpus.cases} >= {STARTER_CASE["id"]}
    assert set(corpus.profiles["profiles"]) == {
        "java-runtime-v1", "python-runtime-v1", "browser-simulation-v1"}
    assert len(corpus.digest) == 64


def test_starter_case_is_accepted_verbatim(tmp_path: Path) -> None:
    corpus = load_corpus(withCases(tmp_path, [copy.deepcopy(STARTER_CASE)]))
    assert corpus.cases[0] == STARTER_CASE


def test_digest_is_deterministic_and_content_sensitive(tmp_path: Path) -> None:
    first = load_corpus(withCases(tmp_path / "a", [copy.deepcopy(STARTER_CASE)])).digest
    second = load_corpus(withCases(tmp_path / "b", [copy.deepcopy(STARTER_CASE)])).digest
    assert first == second
    changed = mutatedStarter(lambda case: case["assertions"][2].update(value=True))
    assert load_corpus(withCases(tmp_path / "c", [changed])).digest != first


def test_digest_ignores_formatting(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    before = load_corpus(root).digest
    profiles = root / "profiles.json"
    profiles.write_text(json.dumps(readJson(profiles)), encoding="utf-8")
    assert load_corpus(root).digest == before


def test_digest_covers_profiles_deviations_and_schemas(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    before = load_corpus(root).digest
    for name in ("profiles.json", "deviations.json", "case.schema.json", "protocol.schema.json"):
        data = readJson(root / name)
        data["description"] = "changed " + name
        writeJson(root / name, data)
        after = load_corpus(root).digest
        assert after != before, name
        before = after


def test_rejects_duplicate_case_ids(tmp_path: Path) -> None:
    problems = problemsOf(withCases(tmp_path, [copy.deepcopy(STARTER_CASE), copy.deepcopy(STARTER_CASE)]))
    assert any("duplicate case id" in problem for problem in problems)


def test_rejects_duplicate_command_ids(tmp_path: Path) -> None:
    case = mutatedStarter(lambda c: c["program"].append(copy.deepcopy(c["program"][0])))
    problems = problemsOf(withCases(tmp_path, [case]))
    assert any("duplicate command id 'evaluate'" in problem for problem in problems)


def test_rejects_unknown_capability(tmp_path: Path) -> None:
    case = mutatedStarter(lambda c: c.update(requires=["expression-everything-v9"]))
    problems = problemsOf(withCases(tmp_path, [case]))
    assert any("unknown capability 'expression-everything-v9'" in problem for problem in problems)


def test_round_trip_is_a_routing_command(tmp_path: Path) -> None:
    def routed(requires: list[str]) -> dict[str, Any]:
        workflow = {"id": "w", "name": "W", "nodes": [], "edges": []}
        return {"id": f"lifecycle.persist.{requires[0]}", "requires": requires,
                "program": [{"id": "start", "op": "start", "workflow": workflow, "parkActions": True},
                            {"id": "persist", "op": "roundTrip"}],
                "assertions": [{"at": "persist", "path": "/state", "op": "present"}]}
    load_corpus(withCases(tmp_path / "ok", [routed(["routing-pending-v1"])]))
    problems = problemsOf(withCases(tmp_path / "bad", [routed(["parallel-v1"])]))
    assert any("command 'persist' (roundTrip)" in problem for problem in problems)


def test_rejects_unknown_deviation_id(tmp_path: Path) -> None:
    def addVariant(case: dict[str, Any]) -> None:
        case["variants"] = [{
            "profiles": ["browser-simulation-v1"], "deviationId": "no-such-deviation",
            "assertions": [{"at": "evaluate", "path": "/error", "op": "absent"}],
        }]
    problems = problemsOf(withCases(tmp_path, [mutatedStarter(addVariant)]))
    assert any("unknown deviation 'no-such-deviation'" in problem for problem in problems)


def test_rejects_unknown_variant_profile(tmp_path: Path) -> None:
    def addVariant(case: dict[str, Any]) -> None:
        case["variants"] = [{
            "profiles": ["ruby-runtime-v1"], "deviationId": "browser-wait-advances",
            "assertions": [{"at": "evaluate", "path": "/error", "op": "absent"}],
        }]
    problems = problemsOf(withCases(tmp_path, [mutatedStarter(addVariant)]))
    assert any("unknown profile 'ruby-runtime-v1'" in problem for problem in problems)


def test_rejects_missing_expectation_for_applicable_profile(tmp_path: Path) -> None:
    def onlyBrowser(case: dict[str, Any]) -> None:
        case["variants"] = [{
            "profiles": ["browser-simulation-v1"], "deviationId": "browser-wait-advances",
            "assertions": case.pop("assertions"),
        }]
        case["assertions"] = []
    problems = problemsOf(withCases(tmp_path, [mutatedStarter(onlyBrowser)]))
    assert any("no expectations for applicable profile 'java-runtime-v1'" in problem for problem in problems)
    assert any("no expectations for applicable profile 'python-runtime-v1'" in problem for problem in problems)


def test_rejects_variant_for_inapplicable_profile(tmp_path: Path) -> None:
    def javaSubset(case: dict[str, Any]) -> None:
        case["requires"] = ["expression-subset-v1"]
        case["variants"] = [{
            "profiles": ["java-runtime-v1"], "deviationId": "browser-wait-advances",
            "assertions": [{"at": "evaluate", "path": "/error", "op": "absent"}],
        }]
    problems = problemsOf(withCases(tmp_path, [mutatedStarter(javaSubset)]))
    assert any("profile 'java-runtime-v1' is not applicable" in problem for problem in problems)


def test_rejects_unknown_command_op(tmp_path: Path) -> None:
    case = mutatedStarter(lambda c: c["program"][0].update(op="evaluate"))
    assert problemsOf(withCases(tmp_path, [case]))


def test_rejects_assertion_on_unknown_command(tmp_path: Path) -> None:
    case = mutatedStarter(lambda c: c["assertions"][0].update(at="evalute"))
    problems = problemsOf(withCases(tmp_path, [case]))
    assert any("unknown command 'evalute'" in problem for problem in problems)


@pytest.mark.parametrize("mutate", [
    lambda c: c.update(requirez=["expression-common-v1"]),
    lambda c: c["program"][0].update(contxt={}),
    lambda c: c["program"][0].update(nodeId="x"),
    lambda c: c["assertions"][0].update(valu=1),
    lambda c: c["assertions"][0].update(op="approximately"),
    lambda c: c.update(host={"executors": {}, "listenerz": []}),
    lambda c: c.update(variants=[{"profiles": ["browser-simulation-v1"], "deviationId": "x",
                                  "assertions": [], "note": "typo"}]),
], ids=["case", "command", "command-field-for-other-op", "assertion", "assertion-op", "host", "variant"])
def test_schema_rejects_misspelled_or_misplaced_control_fields(tmp_path: Path,
                                                                mutate: Callable[[dict[str, Any]], None]) -> None:
    assert problemsOf(withCases(tmp_path, [mutatedStarter(mutate)]))


def test_open_payloads_accept_host_extensions(tmp_path: Path) -> None:
    def extend(case: dict[str, Any]) -> None:
        case["program"][0]["context"] = {"amount": "40", "x-host": {"anything": [1, None]}}
    load_corpus(withCases(tmp_path, [mutatedStarter(extend)]))


def test_rejects_unlisted_case_file(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    writeJson(root / "cases" / "orphan.json", {"schemaVersion": 1, "cases": []})
    problems = problemsOf(root)
    assert any("cases/orphan.json" in problem and "not listed" in problem for problem in problems)


def test_rejects_missing_listed_case_file(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    (root / "cases" / "expressions.json").unlink()
    assert any("cases/expressions.json" in problem for problem in problemsOf(root))


def test_rejects_manifest_case_id_mismatch(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    manifest = readJson(root / "manifest.json")
    manifest["caseFiles"][0]["caseIds"] = ["expression.common.other"]
    writeJson(root / "manifest.json", manifest)
    problems = problemsOf(root)
    assert any("expression.common.other" in problem for problem in problems)


def test_rejects_conflicting_overlapping_assertions(tmp_path: Path) -> None:
    def conflict(case: dict[str, Any]) -> None:
        case["variants"] = [{
            "profiles": ["browser-simulation-v1"], "deviationId": "browser-wait-advances",
            "assertions": [{"at": "evaluate", "path": "/condition", "op": "equals", "value": True}],
        }]
    problems = problemsOf(withCases(tmp_path, [mutatedStarter(conflict)]))
    assert any("conflicting assertions" in problem for problem in problems)


def test_accepts_identical_overlapping_assertions(tmp_path: Path) -> None:
    def same(case: dict[str, Any]) -> None:
        case["variants"] = [{
            "profiles": ["browser-simulation-v1"], "deviationId": "browser-wait-advances",
            "assertions": [copy.deepcopy(case["assertions"][2])],
        }]
    load_corpus(withCases(tmp_path, [mutatedStarter(same)]))


def test_rejects_conflicts_between_variants_sharing_a_profile(tmp_path: Path) -> None:
    def conflict(case: dict[str, Any]) -> None:
        assertion = {"at": "evaluate", "path": "/error", "op": "absent"}
        case["variants"] = [
            {"profiles": ["browser-simulation-v1"], "deviationId": "browser-wait-advances",
             "assertions": [assertion]},
            {"profiles": ["browser-simulation-v1", "python-runtime-v1"], "deviationId": "browser-wait-advances",
             "assertions": [dict(assertion, op="present")]},
        ]
    assert any("conflicting assertions" in p for p in problemsOf(withCases(tmp_path, [mutatedStarter(conflict)])))


def test_rejects_deviation_referencing_unknown_profile(tmp_path: Path) -> None:
    root = withCases(tmp_path, [copy.deepcopy(STARTER_CASE)])
    deviations = readJson(root / "deviations.json")
    deviations["deviations"][0]["profiles"] = ["cobol-runtime-v1"]
    writeJson(root / "deviations.json", deviations)
    assert any("cobol-runtime-v1" in problem for problem in problemsOf(root))


def test_host_vocabulary_is_closed(tmp_path: Path) -> None:
    def hosted(case: dict[str, Any]) -> None:
        case["requires"] = ["expression-common-v1", "runtime-host-v1", "runtime-recovery-v1"]
        case["host"] = {
            "executors": {"approve": {"responses": [
                {"kind": "result", "status": "completed", "output": {"ok": True}},
                {"kind": "throw", "message": "boom"},
                {"kind": "malformed", "form": "nonStringOutputKey"},
            ], "repeatLast": False, "expectedUnused": 0}},
            "provider": {"approve": {"responses": [{"kind": "executor"}, {"kind": "missing"},
                                                   {"kind": "throw", "message": "lookup"}]}},
            "recovery": {"responses": [
                {"kind": "resolution", "action": "transition", "targetNodeId": "end"},
                {"kind": "throw", "message": "handler"},
                {"kind": "malformed", "form": "startTarget"},
            ]},
            "listeners": [{"name": "audit", "throwOn": "nodeEntered"}],
        }
    load_corpus(withCases(tmp_path, [mutatedStarter(hosted)]))
    bad = mutatedStarter(hosted)
    bad["host"]["executors"]["approve"]["responses"][2]["form"] = "nullOutput"
    assert problemsOf(withCases(tmp_path / "bad", [bad]))


#: The only failureReason text a runtime expectation may pin: budget/limit fragments. Phases, identities and
#: messages must be asserted structurally (recoveryCalls, callbacks[].error, causeMessage).
ALLOWED_FAILURE_REASON_PATTERNS: frozenset[str] = frozenset(["transition limit", "retry limit"])
RUNTIME_PROFILES: frozenset[str] = frozenset(["java-runtime-v1", "python-runtime-v1"])


def failure_reason_violations(cases: list[dict[str, Any]]) -> list[str]:
    """Return failureReason assertions that pin more than an allowed budget fragment for a runtime profile.

    Browser-only variants are exempt: the simulator has no structured error, so its SimError message is the
    only diagnostic (see README "Checkpoint": the browser SimState normalization).
    """
    violations: list[str] = []
    for case in cases:
        groups = [(None, case["assertions"])] + [(set(v["profiles"]), v["assertions"])
                                                  for v in case.get("variants", [])]
        for profiles, assertions in groups:
            if profiles is not None and not profiles & RUNTIME_PROFILES:
                continue
            for assertion in assertions:
                if (assertion["path"].endswith("/failureReason") and assertion["op"] != "absent"
                        and not (assertion["op"] == "equals" and assertion.get("value") is None)
                        and not (assertion["op"] == "matchesPattern"
                                 and assertion["value"] in ALLOWED_FAILURE_REASON_PATTERNS)):
                    violations.append(f"{case['id']}: {assertion['op']} {assertion.get('value')!r}")
    return violations


def test_runtime_failure_reasons_pin_only_budget_fragments() -> None:
    assert failure_reason_violations(load_corpus(CORPUS_ROOT).cases) == []


def test_failure_reason_guard_rejects_phase_and_message_text() -> None:
    def make(value: str, profiles: list[str] | None = None) -> dict[str, Any]:
        assertion = {"at": "s", "path": "/state/failureReason", "op": "matchesPattern", "value": value}
        if profiles is None:
            return {"id": "x.y", "assertions": [assertion]}
        return {"id": "x.y", "assertions": [], "variants": [{"profiles": profiles, "assertions": [assertion]}]}
    assert failure_reason_violations([make("transition limit"), make("retry limit")]) == []
    assert failure_reason_violations([make("UNBALANCED_PARALLEL", ["browser-simulation-v1"])]) == []
    expected = ["x.y: matchesPattern '^EXECUTION node=action'"]
    assert failure_reason_violations([make("^EXECUTION node=action")]) == expected
    assert failure_reason_violations([make("transition limit.*node=a1", ["java-runtime-v1"])]) != []
