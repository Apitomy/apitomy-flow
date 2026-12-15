"""Data-driven run of shared ``validate`` and ``topology`` commands against the Python validator/analyzer.

Applies ``python-runtime-v1`` expectations (base plus Python variants) to every applicable corpus case with
such commands. Observations follow the TCK protocol shapes: ``problems`` as code/severity/node/edge/field
tuples in engine order, and ``topology`` as forks/joins/joinArrivals/problems.
"""

from typing import Any

import pytest
from tck_support import applicable_cases, check, pointer, profile_assertions

from apitomy_flow import workflow_from_dict
from apitomy_flow.topology import analyze_parallel_regions
from apitomy_flow.validation import validate_shape, validate_workflow


def _observe(command: dict[str, Any]) -> dict[str, Any]:
    if command["op"] == "validate":
        document = command["workflow"]
        shape = validate_shape(document)
        if shape:
            return {"problems": [p.to_dict() for p in shape]}
        try:
            parsed = workflow_from_dict(document)
        except ValueError as error:  # codec boundary failure after an empty shape preflight
            return {"error": {"category": "definition", "message": str(error)}}
        return {"problems": [p.to_dict() for p in validate_workflow(parsed)]}
    wf = workflow_from_dict(command["workflow"])
    analysis = analyze_parallel_regions(wf)
    return {
        "topology": {
            "forks": [{"nodeId": f, "joinNodeId": analysis.join_for(f)} for f in analysis.forks],
            "joins": list(analysis.joins),
            "joinArrivals": {j: list(edges) for j, edges in analysis.arrival_edges.items()},
            "problems": [{"code": p.code, "nodeId": p.nodeId} for p in analysis.problems],
        }
    }


@pytest.mark.parametrize(("case", "commands"), applicable_cases(("validate", "topology")))
def test_tck_case(case: dict[str, Any], commands: dict[str, dict[str, Any]]) -> None:
    observations = {commandId: _observe(command) for commandId, command in commands.items()}
    checked = [a for a in profile_assertions(case) if a["at"] in observations]
    assert checked, "case has validate/topology commands but no Python assertions on them"
    for assertion in checked:
        check(pointer(observations[assertion["at"]], assertion["path"]), assertion)


def test_corpus_has_validation_and_topology_cases() -> None:
    ids = [str(p.id) for p in applicable_cases(("validate", "topology"))]
    assert len(ids) >= 100
    assert any(i.startswith("topology.") for i in ids) and any(i.startswith("validation.config.") for i in ids)
