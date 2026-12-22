"""Event Correlation guide example: match, inspect, deliver, time out, and key-correlate receive-event nodes.

The sections between ``--8<--`` markers are included in ``docs/user-guide/event-correlation.md``; the test
suite runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from apitomy_flow import (
    InstanceStatus,
    LookbackMode,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEngine,
    WorkflowInstance,
    workflow_from_dict,
)


def _edge(id: str, source: str, target: str, *, timeout: bool = False) -> dict[str, object]:
    return {"id": id, "source": source, "target": target, "priority": 0, "isDefault": False, "isTimeout": timeout}


definition = workflow_from_dict(
    {
        "id": "pr-flow",
        "name": "PR flow",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {
                "id": "await-merge",
                "type": "receive-event",
                "name": "Await merge",
                "config": {
                    "eventType": "pr-merged",
                    "match": [
                        "event.repository == context.repository",
                        "event.pull_request.number == context.prNumber",
                    ],
                    "outputs": [{"contextKey": "mergedPr", "expression": "event.pull_request.number"}],
                    "lookback": "PT10M",
                    "timeout": "P2D",
                },
            },
            {"id": "deploy", "type": "end", "name": "Deploy", "config": {}},
            {"id": "escalate", "type": "end", "name": "Escalate", "config": {}},
        ],
        "edges": [
            _edge("e1", "start", "await-merge"),
            _edge("e-merged", "await-merge", "deploy"),
            _edge("e-expired", "await-merge", "escalate", timeout=True),
        ],
    }
)
shipping = workflow_from_dict(
    {
        "id": "shipping",
        "name": "Shipping",
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}},
            {
                "id": "await-shipment",
                "type": "receive-event",
                "name": "Await shipment",
                "config": {
                    "eventType": "order-shipped",
                    "correlationKey": {"subscriptionKey": "context.orderId", "eventKey": "event.data.orderId"},
                },
            },
            {"id": "end", "type": "end", "name": "End", "config": {}},
        ],
        "edges": [_edge("e1", "start", "await-shipment"), _edge("e2", "await-shipment", "end")],
    }
)

engine = WorkflowEngine()
instance = engine.start_workflow(definition, {"repository": "apitomy/axiom", "prNumber": 42})
node_id = "await-merge"
event_payload = {"type": "pr-merged", "repository": "apitomy/axiom", "pull_request": {"number": 42}}

# --8<-- [start:matches-any]
matches = engine.matches_event(definition, instance, event_payload)  # any parked receiver
# --8<-- [end:matches-any]
assert matches is True

# --8<-- [start:matches]
matches = engine.matches_event(definition, instance, event_payload, node_id=node_id)
# --8<-- [end:matches]
assert matches is True
assert not engine.matches_event(definition, instance, {**event_payload, "repository": "other"}, node_id=node_id)

# --8<-- [start:info]
info = engine.get_receive_event_info(definition, instance)
# info.event_type        -> "pr-merged"
# info.match_expressions -> ("event.repository == context.repository", ...)
# info.lookback          -> EventLookback(mode=LookbackMode.DURATION, duration=<10 minutes>)
# --8<-- [end:info]
assert info is not None and info.event_type == "pr-merged" and len(info.match_expressions) == 2
assert info.lookback.mode is LookbackMode.DURATION and str(info.lookback.duration) == "PT10M"
assert str(info.timeout) == "PT48H"

# --8<-- [start:timeout]
next_instance = engine.on_receive_event_timeout(definition, instance, node_id)
# --8<-- [end:timeout]
assert next_instance.status is InstanceStatus.COMPLETED and next_instance.current_node_id == "escalate"
assert engine.on_receive_event_timeout(definition, next_instance, node_id) is next_instance  # stale timer: no-op

order = engine.start_workflow(shipping, {"orderId": "A-17"})
event = {"type": "order-shipped", "data": {"orderId": "A-17"}}
# --8<-- [start:correlation-key]
info = engine.get_receive_event_info(shipping, order, "await-shipment")  # None unless parked there
if info is not None:
    subscription_key = info.subscription_key  # store in an indexed column
event_key = engine.evaluate_event_key(shipping, "await-shipment", event)  # look up waiting runs
# --8<-- [end:correlation-key]
assert subscription_key == event_key == "A-17"
assert engine.matches_event(shipping, order, event, node_id="await-shipment")

stored: dict[str, WorkflowInstance] = {}
waiting_instances = [instance]


def get_definition(workflow_id: str | None) -> Workflow:
    return definition


def save(updated: WorkflowInstance) -> None:
    stored[str(updated.id)] = updated


# --8<-- [start:flow]
# An event arrives from GitHub
event = {"type": "pr-merged", "repository": "apitomy/axiom", "pull_request": {"number": 42}}

# Check all waiting instances
for instance in waiting_instances:
    definition = get_definition(instance.workflow_id)

    for branch in instance.active_branches:
        if engine.matches_event(definition, instance, event, node_id=branch.node_id):
            result = NodeResult(NodeResultStatus.COMPLETED, event)
            updated = engine.complete_node(definition, instance, str(branch.node_id), result)
            save(updated)
            break  # This host policy delivers to the first matching receiver only.
# --8<-- [end:flow]

[delivered] = stored.values()
assert delivered.status is InstanceStatus.COMPLETED and delivered.current_node_id == "deploy"
assert delivered.context is not None
assert delivered.context["mergedPr"] == 42 and "pull_request" not in delivered.context
