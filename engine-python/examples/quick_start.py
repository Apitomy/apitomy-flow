"""Quick Start guide example: define a review workflow, start it, and complete its human task.

The sections between ``--8<--`` markers are included in ``docs/getting-started/quick-start.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

# --8<-- [start:define]
from apitomy_flow import NodeResult, NodeResultStatus, WorkflowEngine, workflow_from_dict

workflow = workflow_from_dict(
    {
        "id": "my-workflow",
        "name": "Review Process",
        "nodes": [
            {
                "id": "start",
                "type": "start",
                "name": "Start",
                "config": {"inputs": [{"name": "itemId", "type": "string", "required": True}]},
                "position": {"x": 0, "y": 100},
            },
            {
                "id": "review",
                "type": "human-task",
                "name": "Review Item",
                "config": {"description": "Please review this item"},
                "position": {"x": 250, "y": 100},
            },
            {
                "id": "end-approved",
                "type": "end",
                "name": "Approved",
                "config": {"outcome": "approved"},
                "position": {"x": 500, "y": 50},
            },
            {
                "id": "end-rejected",
                "type": "end",
                "name": "Rejected",
                "config": {"outcome": "rejected"},
                "position": {"x": 500, "y": 150},
            },
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "review", "priority": 0, "isDefault": False},
            {
                "id": "e2",
                "source": "review",
                "target": "end-approved",
                "condition": "context.decision == 'approve'",
                "priority": 1,
                "isDefault": False,
                "label": "Approved",
            },
            {
                "id": "e3",
                "source": "review",
                "target": "end-rejected",
                "priority": 2,
                "isDefault": True,
                "label": "Rejected",
            },
        ],
    }
)
# --8<-- [end:define]

from apitomy_flow import InstanceStatus  # noqa: E402  (used by the checks below)

# --8<-- [start:start]
# This example has no action nodes, so the engine needs no executors.
engine = WorkflowEngine()

# Start the workflow with initial context
instance = engine.start_workflow(workflow, {"itemId": "ITEM-42"})

# The instance is now WAITING at the "review" node
print(instance.status)  # InstanceStatus.WAITING
print(instance.current_node_id)  # review
# --8<-- [end:start]

# --8<-- [start:complete]
# Simulate a human approving the item
completed = engine.complete_current_node(
    workflow, instance, NodeResult(NodeResultStatus.COMPLETED, {"decision": "approve"})
)

print(completed.status)  # InstanceStatus.COMPLETED
print(completed.current_node_id)  # end-approved
# --8<-- [end:complete]

assert instance.status is InstanceStatus.WAITING and instance.current_node_id == "review"
assert completed.status is InstanceStatus.COMPLETED and completed.current_node_id == "end-approved"
