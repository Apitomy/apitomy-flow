"""Engine Usage guide example: create the engine, park on four parallel branches, inspect and resume each.

The sections between ``--8<--`` markers are included in ``docs/user-guide/engine-usage.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from collections.abc import Mapping

from apitomy_flow import (
    DefaultErrorHandler,
    ExecutorProvider,
    InstanceStatus,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEngine,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    workflow_from_dict,
)


def _edge(id: str, source: str, target: str) -> dict[str, object]:
    return {"id": id, "source": source, "target": target, "priority": 0, "isDefault": False}


def _action(id: str, action_type: str) -> dict[str, object]:
    config = {"actionType": action_type, "inputs": {"CVE ID": "context.cveId"}}
    return {"id": id, "type": "action", "name": id, "config": config}


# fetch-cve forks into four branches that park in four different ways, then join at create-report.
workflow = workflow_from_dict(
    {
        "id": "cve-triage",
        "name": "CVE triage",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            _action("fetch-cve", "fetch-cve"),
            {
                "id": "notify-team",
                "type": "human-task",
                "name": "Notify team",
                "config": {
                    "title": "'Triage ' += context.cveId",
                    "inputs": {"CVE": "context.cveId"},
                    "outputs": [{"name": "acknowledged", "type": "boolean"}],
                },
            },
            {
                "id": "await-merge",
                "type": "receive-event",
                "name": "Await fix merge",
                "config": {
                    "eventType": "pr-merged",
                    "match": ["event.repository == context.repository"],
                    "outputs": [{"contextKey": "mergedPr", "expression": "event.number"}],
                },
            },
            {"id": "cool-down", "type": "wait", "name": "Cool down", "config": {"duration": "PT1H"}},
            _action("run-scan", "run-scan"),
            _action("create-report", "create-report"),
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [
            _edge("e-start", "start", "fetch-cve"),
            *(_edge(f"e-{n}", "fetch-cve", n) for n in ("notify-team", "await-merge", "cool-down", "run-scan")),
            *(_edge(f"j-{n}", n, "create-report") for n in ("notify-team", "await-merge", "cool-down", "run-scan")),
            _edge("e-end", "create-report", "end"),
        ],
    }
)
approval = workflow_from_dict(
    {
        "id": "approval",
        "name": "Approval",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {"id": "review", "type": "human-task", "name": "Review", "config": {}},
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [_edge("e1", "start", "review"), _edge("e2", "review", "end")],
    }
)


class _Completes(NodeExecutor):
    def __init__(self, action_type: str, output: Mapping[str, object]) -> None:
        self._type = action_type
        self._output = output

    def action_type(self) -> str:
        return self._type

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        return NodeResult(NodeResultStatus.COMPLETED, self._output)


class _Scanner:
    def submit(self, inputs: Mapping[str, object]) -> str:
        return "scan-1"


scanner = _Scanner()


def _context(instance: WorkflowInstance) -> Mapping[str, object]:
    assert instance.context is not None
    return instance.context


# --8<-- [start:pending]
class RunScan(NodeExecutor):
    def action_type(self) -> str:
        return "run-scan"

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        job_id = scanner.submit(context.inputs)  # start the external work idempotently
        return NodeResult(NodeResultStatus.PENDING, {"jobId": job_id})
# --8<-- [end:pending]


class _Recorder(WorkflowEventListener):
    def __init__(self) -> None:
        self.entered: list[str] = []

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self.entered.append(str(node.id))


executor1 = _Completes("fetch-cve", {"severity": "high"})
executor2 = _Completes("create-report", {"report": "done"})
listener1 = _Recorder()
listener2 = WorkflowEventListener()
my_error_handler = DefaultErrorHandler()

# --8<-- [start:create]
engine = WorkflowEngine(
    ExecutorProvider.from_list([executor1, executor2, RunScan()]),  # executor provider
    [listener1, listener2],  # WorkflowEventListener implementations
    my_error_handler,  # WorkflowErrorHandler (optional; None fails on every error)
)
# --8<-- [end:create]

definition = approval
initial_context = {"cveId": "CVE-2024-1234"}

# --8<-- [start:start]
# With an auto-generated UUID
instance = engine.start_workflow(definition, initial_context)

# With a caller-provided ID
instance = engine.start_workflow(definition, initial_context, "my-id-123")
# --8<-- [end:start]
assert instance.id == "my-id-123" and instance.status is InstanceStatus.WAITING

# --8<-- [start:complete]
result = NodeResult(NodeResultStatus.COMPLETED, {"approved": True, "comment": "Looks good"})

updated = engine.complete_current_node(definition, instance, result)
# --8<-- [end:complete]
assert updated.status is InstanceStatus.COMPLETED and _context(updated)["approved"] is True

# --8<-- [start:cancel]
cancelled = engine.cancel_workflow(definition, instance)
# --8<-- [end:cancel]
assert cancelled.status is InstanceStatus.CANCELLED
assert engine.cancel_workflow(definition, updated) is updated  # terminal: no-op

# --8<-- [start:immutability]
waiting = engine.start_workflow(definition, {})
completed = engine.complete_current_node(definition, waiting, result)

# 'waiting' is unchanged
assert waiting.status is InstanceStatus.WAITING
assert completed.status is InstanceStatus.COMPLETED
# --8<-- [end:immutability]

inputs = {"cveId": "CVE-2024-1234", "repository": "apitomy/axiom"}
found: dict[str, str] = {}

# --8<-- [start:wait-states]
instance = engine.start_workflow(workflow, inputs)

if instance.status is InstanceStatus.WAITING:
    for branch in instance.active_branches:
        node_id = branch.node_id
        task = engine.get_human_task_info(workflow, instance, node_id)
        event = engine.get_receive_event_info(workflow, instance, node_id)
        wait = engine.get_wait_info(workflow, instance, node_id)
        action = engine.get_action_info(workflow, instance, node_id)
        # For this node, dispatch the applicable task/event/timer/action integration.
        # Store node_id with the work item; persist state before durable dispatch.
        # --8<-- [end:wait-states]
        kind = next(type(i).__name__ for i in (task, event, wait, action) if i is not None)
        found[str(node_id)] = kind
assert found == {
    "notify-team": "HumanTaskInfo",
    "await-merge": "ReceiveEventInfo",
    "cool-down": "WaitInfo",
    "run-scan": "ActionInfo",
}
assert _context(instance)["jobId"] == "scan-1"  # partial PENDING output is merged immediately

# --8<-- [start:parallel]
active = instance.active_branches  # one ActiveBranch per parked branch
print(instance.current_node_id)  # None during a multi-branch wait
# --8<-- [end:parallel]

# --8<-- [start:parallel-complete]
# Complete one waiting branch, addressed by node id; its siblings keep waiting:
next_instance = engine.complete_node(
    workflow, instance, "notify-team", NodeResult(NodeResultStatus.COMPLETED, {"acknowledged": True})
)
# --8<-- [end:parallel-complete]
assert len(active) == 4 and instance.current_node_id is None
assert {b.node_id for b in next_instance.active_branches} == {"await-merge", "cool-down", "run-scan"}

# --8<-- [start:resolve]
value = engine.resolve_expression("context.cveId", instance.context or {})
# --8<-- [end:resolve]
assert value == "CVE-2024-1234"

# --8<-- [start:task-info]
info = engine.get_human_task_info(workflow, instance, "notify-team")
# info.title  -> "Triage CVE-2024-1234"
# info.inputs -> {"CVE": "CVE-2024-1234"}
# --8<-- [end:task-info]
assert info is not None and info.title == "Triage CVE-2024-1234" and dict(info.inputs) == {"CVE": "CVE-2024-1234"}
assert [o.widget for o in info.outputs] == ["checkbox"]

# --8<-- [start:wait-info]
wait_info = engine.get_wait_info(workflow, instance, "cool-down")
# wait_info.duration -> Duration of one hour; schedule a timer, then:
instance = engine.complete_node(workflow, instance, "cool-down", NodeResult(NodeResultStatus.COMPLETED))
# --8<-- [end:wait-info]
assert wait_info is not None and str(wait_info.duration) == "PT1H"

instance = engine.complete_node(workflow, instance, "notify-team", NodeResult(NodeResultStatus.COMPLETED))
instance = engine.complete_node(
    workflow,
    instance,
    "await-merge",
    NodeResult(NodeResultStatus.COMPLETED, {"type": "pr-merged", "repository": "apitomy/axiom", "number": 7}),
)
instance = engine.complete_node(workflow, instance, "run-scan", NodeResult(NodeResultStatus.COMPLETED, {}))
assert instance.status is InstanceStatus.COMPLETED, instance.failure_reason
assert instance.context is not None
assert instance.context["mergedPr"] == 7 and instance.context["report"] == "done"
assert listener1.entered.count("create-report") == 1  # the AND-join fired once

definition = workflow_from_dict(
    {
        "id": "timed-approval",
        "name": "Timed approval",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {"id": "review", "type": "human-task", "name": "Review", "config": {"timeout": "P2D"}},
            {"id": "approved", "type": "end", "name": "Approved", "config": {}},
            {"id": "expired", "type": "end", "name": "Expired", "config": {}},
        ],
        "edges": [
            _edge("e1", "start", "review"),
            _edge("e2", "review", "approved"),
            {**_edge("e3", "review", "expired"), "isTimeout": True},
        ],
    }
)
node_id = "review"
instance = engine.start_workflow(definition, {})
timed_task = engine.get_human_task_info(definition, instance, node_id)
assert timed_task is not None and str(timed_task.timeout) == "PT48H"

# --8<-- [start:task-timeout]
next_instance = engine.on_human_task_timeout(definition, instance, node_id)
# --8<-- [end:task-timeout]
assert next_instance.current_node_id == "expired"
assert engine.on_human_task_timeout(definition, next_instance, node_id) is next_instance  # stale timer: no-op
