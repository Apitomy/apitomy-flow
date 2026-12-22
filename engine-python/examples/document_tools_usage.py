"""AI-assisted editing guide example: content revisions and change sets (needs the ``document-tools`` extra).

The sections between ``--8<--`` markers are included in ``docs/user-guide/ai-assisted-editing.md``; the test
suite runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from apitomy_flow.snapshots import JsonValue

workflow: dict[str, JsonValue] = {
    "id": "notify",
    "name": "Notify",
    "nodes": [
        {"id": "start", "type": "start", "name": "Start", "config": {}, "position": {"x": 0, "y": 0}},
        {
            "id": "notify",
            "type": "action",
            "name": "Notify",
            "config": {"actionType": "notify", "inputs": {"foo": "context.foo", "bar": "context.bar"}},
        },
        {"id": "end", "type": "end", "name": "End", "config": {}},
    ],
    "edges": [
        {"id": "e1", "source": "start", "target": "notify", "priority": 0, "isDefault": False},
        {"id": "e2", "source": "notify", "target": "end", "priority": 0, "isDefault": False},
    ],
}

# --8<-- [start:revision]
from apitomy_flow.document_tools import apply_changeset_checked, content_revision  # noqa: E402

revision = content_revision(workflow)  # "sha256:3f1c..."; takes the workflow's JSON form (a dict)
# --8<-- [end:revision]
assert revision.startswith("sha256:")
moved: dict[str, JsonValue] = {**workflow, "nodes": [{**n, "position": {"x": 5, "y": 5}} for n in workflow["nodes"]]}  # type: ignore[dict-item, union-attr]
assert content_revision(moved) == revision  # layout-only edits keep the revision

change_set: dict[str, JsonValue] = {
    "id": "cs-42",
    "author": "agent:assistant",
    "summary": "Stop passing foo to the action",
    "baseRevision": revision,
    "ops": [{"op": "updateNode", "id": "notify", "patch": {"config": {"inputs": {"bar": "context.bar"}}}}],
}

# --8<-- [start:changeset]
result = apply_changeset_checked(workflow, change_set)  # also checks baseRevision
if result.error is not None:
    print(result.error.code, result.error.opIndex, result.error.reason)
else:
    updated_workflow = result.document
# --8<-- [end:changeset]
assert result.error is None and result.document is not None
assert result.document["nodes"][1]["config"]["inputs"] == {"bar": "context.bar"}  # type: ignore[call-overload, index]

stale = apply_changeset_checked(result.document, change_set)
assert stale.error is not None and stale.error.code == "stale" and stale.document is None
