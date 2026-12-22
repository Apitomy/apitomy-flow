"""Validation guide example: validate a decoded workflow and a raw JSON document.

The sections between ``--8<--`` markers are included in ``docs/user-guide/validation.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

import json

from apitomy_flow import workflow_from_dict

json_text = json.dumps(
    {
        "id": "broken",
        "name": "Broken",
        "nodes": [{"id": "end", "type": "end", "name": "End", "config": {}}],
        "edges": [],
    }
)
workflow = workflow_from_dict(json.loads(json_text))

# --8<-- [start:usage]
from apitomy_flow.validation import has_errors, validate_document, validate_workflow  # noqa: E402

# A decoded Workflow
problems = validate_workflow(workflow)

# Raw JSON from a host: checks the document's shape before decoding it
problems = validate_document(json.loads(json_text))

if has_errors(problems):
    for problem in problems:
        print(problem.severity.value, problem.code, problem.nodeId, problem.edgeId, problem.message)
# --8<-- [end:usage]

assert has_errors(problems) and "NO_START_NODE" in {p.code for p in problems}
assert validate_workflow(workflow) == problems
assert validate_document({"id": "x"})  # shape preflight problems, not an exception
