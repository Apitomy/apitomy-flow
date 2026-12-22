"""Node Executors guide example: implement, register, and look up an action executor.

The sections between ``--8<--`` markers are included in ``docs/user-guide/node-executors.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from apitomy_flow import (
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEngine,
    workflow_from_dict,
)


def analyze_cve(cve_id: object) -> str:
    return "high" if cve_id == "CVE-2024-1234" else "low"


# --8<-- [start:example]
class AnalyzeCveExecutor(NodeExecutor):
    def action_type(self) -> str:
        return "analyze-cve"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        cve_id = context.inputs["CVE ID"]

        # Perform analysis...
        severity = analyze_cve(cve_id)

        return NodeResult(NodeResultStatus.COMPLETED, {"severity": severity, "analyzed": True})
# --8<-- [end:example]


class CreatePrExecutor(NodeExecutor):
    def action_type(self) -> str:
        return "create-pr"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        return NodeResult(NodeResultStatus.COMPLETED, {"prNumber": 42})


# --8<-- [start:registration]
engine = WorkflowEngine(ExecutorProvider.from_list([AnalyzeCveExecutor(), CreatePrExecutor()]))
# --8<-- [end:registration]


# --8<-- [start:custom-provider]
class RegistryProvider(ExecutorProvider):
    """Looks executors up in a host registry; returning None means "no executor for this type"."""

    def __init__(self, registry: dict[str, NodeExecutor]) -> None:
        self._registry = registry

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        return self._registry.get(action_type)
# --8<-- [end:custom-provider]


workflow = workflow_from_dict(
    {
        "id": "analyze",
        "name": "Analyze",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {
                "id": "analyze",
                "type": "action",
                "name": "Analyze CVE",
                "config": {
                    "actionType": "analyze-cve",
                    "inputs": {"CVE ID": "context.cveId", "Repository": "context.repository"},
                    "outputs": [
                        {"name": "severity", "type": "string", "required": True},
                        {"name": "analyzed", "type": "boolean", "required": True},
                    ],
                },
            },
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "analyze", "priority": 0, "isDefault": False},
            {"id": "e2", "source": "analyze", "target": "end", "priority": 0, "isDefault": False},
        ],
    }
)
context = {"cveId": "CVE-2024-1234", "repository": "apitomy/axiom"}
for candidate in (engine, WorkflowEngine(RegistryProvider({"analyze-cve": AnalyzeCveExecutor()}))):
    done = candidate.start_workflow(workflow, context)
    assert done.status is InstanceStatus.COMPLETED, done.failure_reason
    assert done.context is not None
    assert done.context["severity"] == "high" and done.context["analyzed"] is True
