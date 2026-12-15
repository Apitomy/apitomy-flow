"""Pending-approval example: a synchronous executor, a parked human task, persistence, and resumption.

Run with ``uv run --project engine-python python engine-python/examples/pending_approval.py`` or, against an installed
``apitomy-flow`` distribution, ``python pending_approval.py``. Prints the final status and context as JSON.
"""

import json

from apitomy_flow import (
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEngine,
    dump_instance,
    load_instance,
    workflow_from_dict,
)

WORKFLOW = workflow_from_dict(
    {
        "id": "expense",
        "name": "Expense approval",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {"inputs": []}},
            {
                "id": "score",
                "type": "action",
                "name": "Score risk",
                "config": {"actionType": "score-risk", "inputs": {"amount": "context.amount"}},
            },
            {
                "id": "approve",
                "type": "human-task",
                "name": "Approve",
                "config": {
                    "title": "'Approve expense of ' += context.amount",
                    "outputs": [{"name": "approved", "type": "boolean"}],
                },
            },
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "score", "priority": 0, "isDefault": False},
            {"id": "e2", "source": "score", "target": "approve", "priority": 0, "isDefault": False},
            {"id": "e3", "source": "approve", "target": "end", "priority": 0, "isDefault": False},
        ],
    }
)


class ScoreRisk(NodeExecutor):
    """Synchronous executor: completes immediately with a risk score derived from the resolved inputs."""

    def action_type(self) -> str:
        """Return the action type this executor handles."""
        return "score-risk"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        """Score the amount; amounts above 100 are high risk."""
        amount = context.inputs["amount"]
        risk = "high" if isinstance(amount, int) and amount > 100 else "low"
        return NodeResult(NodeResultStatus.COMPLETED, {"risk": risk})


def run() -> dict[str, object]:
    """Start, persist while parked, reload, complete the approval, and return a JSON-ready summary."""
    engine = WorkflowEngine(ExecutorProvider.from_list([ScoreRisk()]))
    parked = engine.start_workflow(WORKFLOW, {"amount": 250}, "expense-1")
    assert parked.status is InstanceStatus.WAITING
    task = engine.get_human_task_info(WORKFLOW, parked)
    assert task is not None

    stored = dump_instance(parked)  # persist the waiting instance (e.g. in a database)
    restored = load_instance(stored)
    done = engine.complete_node(
        WORKFLOW, restored, "approve", NodeResult(NodeResultStatus.COMPLETED, {"approved": True})
    )
    assert done.status is InstanceStatus.COMPLETED
    return {"taskTitle": task.title, "status": done.status.value, "context": dict(done.context or {})}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
