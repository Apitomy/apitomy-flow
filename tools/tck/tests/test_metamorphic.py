"""Metamorphic invariants that the committed corpus must keep encoding (task 19).

These check the corpus contract, not an implementation: the relations are executed on every profile by the
cases they name.
"""

from pathlib import Path
from typing import Any

import pytest

from flow_tck.assertions import json_difference
from flow_tck.corpus import Corpus, load_corpus

CORPUS_ROOT: Path = Path(__file__).resolve().parents[3] / "conformance" / "tck" / "v1"


@pytest.fixture(scope="module")
def cases() -> dict[str, dict[str, Any]]:
    corpus: Corpus = load_corpus(CORPUS_ROOT)
    return {case["id"]: case for case in corpus.cases}


def test_dictionary_key_order_does_not_change_json_equality() -> None:
    assert json_difference({"a": 1, "b": [1, {"x": None, "y": True}]},
                           {"b": [1, {"y": True, "x": None}], "a": 1}) is None
    assert json_difference([1, 2], [2, 1]) is not None


def test_layout_only_edits_keep_the_content_revision(cases: dict[str, dict[str, Any]]) -> None:
    case = cases["document-tools.revision.layout-only-edits-keep-the-revision"]
    expected = {assertion["value"] for assertion in case["assertions"]}
    reference = cases["document-tools.revision.key-order-and-positions-do-not-matter"]["assertions"][0]["value"]
    assert expected == {reference} and len(case["program"]) == 3


def test_step_and_run_simulations_assert_the_same_outcome(cases: dict[str, dict[str, Any]]) -> None:
    stepped = [caseId for caseId in cases if caseId.endswith(".simulation-step")]
    assert stepped
    for caseId in stepped:
        run = cases[caseId.removesuffix("-step") + "-run"]
        steps = [(a["path"], a["op"], a.get("value")) for a in cases[caseId]["assertions"]]
        # Step mode adds intermediate checks; every run-mode outcome must also be asserted, in order.
        remaining = iter(steps)
        assert all(any(step == (a["path"], a["op"], a.get("value")) for step in remaining)
                   for a in run["assertions"]), caseId


def test_serializing_between_completions_preserves_results(cases: dict[str, dict[str, Any]]) -> None:
    generated = [case for caseId, case in cases.items() if caseId.startswith("parallel.generated.")]
    assert len(generated) >= 12
    for case in generated:
        assert [command["op"] for command in case["program"]][:3] == ["start", "complete", "roundTrip"]
    routing = [command["op"] for command in
               cases["parallel.routing.event-mappings-literal-inputs-and-persisted-fork-arrivals"]["program"]]
    assert all(routing[index - 1] == "roundTrip" for index, op in enumerate(routing) if op == "complete")


def test_priority_ties_keep_declaration_order(cases: dict[str, dict[str, Any]]) -> None:
    case = cases["parallel.routing.priority-ties-keep-declaration-order"]
    edges = case["program"][0]["workflow"]["edges"]
    declared = [edge["target"] for edge in edges if edge["source"] == "start"]
    assert declared == ["late", "first", "tie"]
    branches = next(a for a in case["assertions"] if a["at"] == "start" and a["path"] == "/state/activeBranches")
    assert [branch["nodeId"] for branch in branches["value"]] == ["first", "tie", "late"]
