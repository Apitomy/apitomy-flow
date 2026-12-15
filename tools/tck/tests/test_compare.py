"""The report comparator: corpus identity, completeness and base-assertion equivalence across reports."""

import copy
from typing import Any

import pytest
from test_corpus import STARTER_CASE, withCases

from flow_tck.corpus import Corpus, load_corpus
from flow_tck.report import compare_reports

CASE_ID: str = STARTER_CASE["id"]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Corpus:
    return load_corpus(withCases(tmp_path_factory.mktemp("compare"), [STARTER_CASE]))


def _report(corpus: Corpus, adapter: str, value: Any = 42, status: str = "passed") -> dict[str, Any]:
    observations = [{"commandId": "evaluate", "classification": "supported", "condition": False,
                     "value": {"kind": "json", "value": value}}]
    return {"adapter": adapter, "profile": "java-runtime-v1", "corpusDigest": corpus.digest, "errors": [],
            "results": [{"caseId": CASE_ID, "status": status, "reason": "",
                         "observations": None if status == "error" else observations}]}


def test_equal_reports_have_no_differences(corpus: Corpus) -> None:
    assert compare_reports([_report(corpus, "a"), _report(corpus, "b")], corpus) == []


def test_different_corpus_digest_is_reported(corpus: Corpus) -> None:
    other = _report(corpus, "b")
    other["corpusDigest"] = "0" * 64
    problems = compare_reports([_report(corpus, "a"), other], corpus)
    assert any("corpus digest" in problem for problem in problems)


def test_report_digest_must_match_the_compared_corpus(corpus: Corpus) -> None:
    first = _report(corpus, "a")
    second = _report(corpus, "b")
    first["corpusDigest"] = second["corpusDigest"] = "f" * 64
    assert any("corpus digest" in problem for problem in compare_reports([first, second], corpus))


@pytest.mark.parametrize("status", ["error", "failed"])
def test_errored_or_failed_case_is_not_silently_skipped(corpus: Corpus, status: str) -> None:
    problems = compare_reports([_report(corpus, "a"), _report(corpus, "b", status=status)], corpus)
    assert any(CASE_ID in problem and status in problem for problem in problems)


def test_missing_applicable_case_is_reported(corpus: Corpus) -> None:
    incomplete = _report(corpus, "b")
    incomplete["results"] = []
    problems = compare_reports([_report(corpus, "a"), incomplete], corpus)
    assert any(CASE_ID in problem and "missing" in problem for problem in problems)


def test_not_applicable_for_a_profile_that_requires_it_is_reported(corpus: Corpus) -> None:
    skipped = _report(corpus, "b")
    skipped["results"][0].update(status="notApplicable", observations=None)
    problems = compare_reports([_report(corpus, "a"), skipped], corpus)
    assert any(CASE_ID in problem and "notApplicable" in problem for problem in problems)


def test_adapter_level_errors_are_reported(corpus: Corpus) -> None:
    broken = _report(corpus, "b")
    broken["errors"] = ["adapter exited"]
    assert any("adapter exited" in problem for problem in compare_reports([_report(corpus, "a"), broken], corpus))


def test_base_assertion_observation_difference_is_reported(corpus: Corpus) -> None:
    # A tampered report whose status still claims "passed" must not compare equal.
    problems = compare_reports([_report(corpus, "a"), _report(corpus, "b", value=43)], corpus)
    assert any(CASE_ID in problem and "/value" in problem for problem in problems)


def test_bool_versus_number_is_a_difference(corpus: Corpus) -> None:
    first = _report(corpus, "a", value=1)
    second = _report(corpus, "b", value=True)
    assert compare_reports([first, second], corpus)


def test_unasserted_observation_fields_are_not_compared(corpus: Corpus) -> None:
    second = _report(corpus, "b")
    extra = copy.deepcopy(second["results"][0]["observations"][0])
    extra["diagnostic"] = "implementation-specific"
    second["results"][0]["observations"] = [extra]
    assert compare_reports([_report(corpus, "a"), second], corpus) == []


def test_unknown_case_in_report_is_reported(corpus: Corpus) -> None:
    second = _report(corpus, "b")
    second["results"].append({"caseId": "ghost.case", "status": "passed", "reason": "", "observations": []})
    assert any("ghost.case" in problem for problem in compare_reports([_report(corpus, "a"), second], corpus))


def _interchange(corpus: Corpus, digest: str | None = None, passed: bool = True) -> dict[str, Any]:
    return {"from": "java", "to": "python", "corpusDigest": digest or corpus.digest, "passed": passed,
            "errors": [], "results": [{"caseId": "interchange.x", "status": "passed" if passed else "failed"}]}


def test_interchange_report_with_matching_digest_is_accepted(corpus: Corpus) -> None:
    assert compare_reports([_report(corpus, "a"), _interchange(corpus)], corpus) == []


def test_interchange_report_with_foreign_digest_is_reported(corpus: Corpus) -> None:
    problems = compare_reports([_report(corpus, "a"), _interchange(corpus, "0" * 64)], corpus)
    assert problems == [f"interchange java->python: corpus digest {'0' * 64} is not {corpus.digest}"]


def test_failed_interchange_report_is_reported(corpus: Corpus) -> None:
    problems = compare_reports([_interchange(corpus, passed=False)], corpus)
    assert problems == ["interchange java->python: report did not pass"]
