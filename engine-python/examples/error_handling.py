"""Error Handling guide example: a structured error handler that routes failed actions to a repair task.

The sections between ``--8<--`` markers are included in ``docs/user-guide/error-handling.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from apitomy_flow import (
    ErrorResolution,
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    WorkflowEngine,
    WorkflowError,
    WorkflowErrorHandler,
    WorkflowErrorPhase,
    WorkflowInstance,
    WorkflowNode,
    workflow_from_dict,
)


class CallApi(NodeExecutor):
    def action_type(self) -> str:
        return "call-api"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        raise ConnectionError("service unavailable")


# --8<-- [start:handler]
class RepairHandler(WorkflowErrorHandler):
    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        # error.phase, error.nodeId, error.edgeId, error.expression and error.field describe the failure;
        # fields that do not apply are None. error.cause is the original exception, if any.
        if error.phase is WorkflowErrorPhase.EXECUTION and node.id == "call-api":
            return ErrorResolution.transition_to("repair")
        return ErrorResolution.fail()
# --8<-- [end:handler]


def _edge(id: str, source: str, target: str, condition: str | None = None) -> dict[str, object]:
    return {"id": id, "source": source, "target": target, "condition": condition, "priority": 0, "isDefault": False}


workflow = workflow_from_dict(
    {
        "id": "with-repair",
        "name": "With repair",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {
                "id": "call-api",
                "type": "action",
                "name": "Call API",
                "config": {"actionType": "call-api", "inputs": {}},
            },
            {"id": "repair", "type": "human-task", "name": "Repair", "config": {}},
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [
            _edge("e1", "start", "call-api", "context.manual != true"),
            _edge("e2", "call-api", "end"),
            _edge("e-manual", "start", "repair", "context.manual == true"),
            _edge("e3", "repair", "end"),
        ],
    }
)

# --8<-- [start:register]
engine = WorkflowEngine(ExecutorProvider.from_list([CallApi()]), [], RepairHandler())
# --8<-- [end:register]

repaired = engine.start_workflow(workflow, {"manual": False})
assert repaired.status is InstanceStatus.WAITING and repaired.current_node_id == "repair", repaired.failure_reason

failed = WorkflowEngine(ExecutorProvider.from_list([CallApi()])).start_workflow(workflow, {"manual": False})
assert failed.status is InstanceStatus.FAILED and failed.failure_reason
