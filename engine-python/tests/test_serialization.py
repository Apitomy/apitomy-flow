import json
from typing import Any

import pytest
from conftest import minimal_instance_wire

from apitomy_flow import (
    InstanceStatus,
    NodeType,
    Workflow,
    WorkflowInstance,
    dump_instance,
    dump_workflow,
    instance_from_dict,
    load_instance,
    load_workflow,
    workflow_from_dict,
)
from apitomy_flow import instance_to_dict as _instance_to_dict
from apitomy_flow import workflow_to_dict as _workflow_to_dict


def instance_to_dict(instance: WorkflowInstance) -> Any:
    """Exported instance wire typed loosely for test navigation."""
    return _instance_to_dict(instance)


def workflow_to_dict(workflow: Workflow) -> Any:
    """Exported workflow wire typed loosely for test navigation."""
    return _workflow_to_dict(workflow)


def workflow_wire() -> dict[str, Any]:
    return {
        "id": "wf-1",
        "name": "Flow",
        "description": None,
        "version": 2,
        "nodes": [
            {"id": "start", "type": "start", "name": "Start", "config": {}, "position": {"x": 0.0, "y": 1.5}},
            {
                "id": "task",
                "type": "human-task",
                "name": "Task",
                "config": {"title": None, "x-ext": {"a": [1]}},
                "position": None,
            },
        ],
        "edges": [
            {
                "id": "e1",
                "source": "start",
                "target": "task",
                "condition": None,
                "priority": 0,
                "isDefault": False,
                "label": None,
            },
            {
                "id": "e2",
                "source": "task",
                "target": "start",
                "condition": "${x}",
                "priority": 3,
                "isDefault": True,
                "label": "back",
                "isTimeout": True,
            },
        ],
    }


def test_model_owns_nested_context() -> None:
    wire = minimal_instance_wire(context={"items": [{"value": 1}]})
    instance = instance_from_dict(wire)
    wire["context"]["items"][0]["value"] = 9
    assert instance_to_dict(instance)["context"] == {"items": [{"value": 1}]}


def test_nanosecond_timestamp_survives_round_trip() -> None:
    wire = minimal_instance_wire(context={})
    wire["createdOn"] = "2026-12-14T10:20:30.123456789Z"
    assert instance_to_dict(instance_from_dict(wire))["createdOn"] == wire["createdOn"]


def test_export_mutation_cannot_alter_snapshot() -> None:
    instance = instance_from_dict(minimal_instance_wire(context={"a": {"b": [1]}}))
    exported = instance_to_dict(instance)
    exported["context"]["a"]["b"].append(2)
    exported["history"][0]["output"]["x"] = 1
    exported["joinArrivals"]["j"] = ["e"]
    assert instance_to_dict(instance) == instance_to_dict(instance_from_dict(minimal_instance_wire({"a": {"b": [1]}})))


def test_instance_round_trip_is_exact() -> None:
    wire = minimal_instance_wire(context={"k": "v", "n": None, "f": 1.0, "i": 1})
    wire["joinArrivals"] = {"join": ["e1", "e2"]}
    assert instance_to_dict(instance_from_dict(wire)) == wire


def test_instance_field_order_matches_java() -> None:
    keys = list(instance_to_dict(instance_from_dict(minimal_instance_wire({}))))
    assert keys == [
        "id",
        "workflowId",
        "currentNodeId",
        "status",
        "context",
        "history",
        "activeBranches",
        "joinArrivals",
        "failureReason",
        "createdOn",
        "updatedOn",
    ]


def test_history_optional_fields_present_only_when_non_null() -> None:
    wire = minimal_instance_wire({})
    entry = instance_to_dict(instance_from_dict(wire))["history"][0]
    assert list(entry) == [
        "nodeId",
        "nodeName",
        "edgeId",
        "edgeCondition",
        "enteredOn",
        "completedOn",
        "output",
        "branchId",
    ]
    wire["history"][0].update({"input": {"q": 1}, "title": "T", "body": None, "output": None})
    entry = instance_to_dict(instance_from_dict(wire))["history"][0]
    assert entry["input"] == {"q": 1}
    assert entry["title"] == "T"
    assert "body" not in entry
    assert entry["output"] is None


def test_legacy_instance_normalizes_branch_state_but_not_context_or_history() -> None:
    wire = minimal_instance_wire(None)
    del wire["activeBranches"]
    wire["joinArrivals"] = None
    wire["history"] = None
    instance = instance_from_dict(wire)
    assert instance.active_branches == ()
    assert dict(instance.join_arrivals) == {}
    assert instance.context is None
    assert instance.history is None
    out = instance_to_dict(instance)
    assert out["activeBranches"] == [] and out["joinArrivals"] == {}
    assert out["context"] is None and out["history"] is None


def test_unknown_top_level_fields_are_ignored_like_java() -> None:
    wire = minimal_instance_wire({})
    wire["extra"] = {"x": 1}
    assert "extra" not in instance_to_dict(instance_from_dict(wire))
    workflowWire = workflow_wire()
    workflowWire["schemaVersion"] = 9
    assert "schemaVersion" not in workflow_to_dict(workflow_from_dict(workflowWire))


def test_status_wire_values() -> None:
    assert [status.value for status in InstanceStatus] == ["running", "waiting", "completed", "failed", "cancelled"]
    wire = minimal_instance_wire({})
    wire["status"] = "WAITING"
    with pytest.raises(ValueError, match="status"):
        instance_from_dict(wire)


def test_wrong_types_are_rejected() -> None:
    wire = minimal_instance_wire({})
    wire["context"] = [1]
    with pytest.raises(ValueError, match="context"):
        instance_from_dict(wire)
    wire = minimal_instance_wire({})
    wire["createdOn"] = 12
    with pytest.raises(ValueError, match="createdOn"):
        instance_from_dict(wire)
    with pytest.raises(ValueError):
        instance_from_dict([])  # type: ignore[arg-type]


def test_workflow_round_trip_and_field_shapes() -> None:
    wire = workflow_wire()
    workflow = workflow_from_dict(wire)
    assert workflow.nodes[1] is not None and workflow.nodes[1].type is NodeType.HUMAN_TASK
    out = workflow_to_dict(workflow)
    expected = json.loads(json.dumps(wire))
    assert out == expected
    assert "isTimeout" not in out["edges"][0]
    assert out["edges"][1]["isTimeout"] is True
    assert out["nodes"][1]["config"] == {"title": None, "x-ext": {"a": [1]}}


def test_workflow_legacy_nulls_normalize() -> None:
    workflow = workflow_from_dict({"id": "w", "nodes": None, "edges": None})
    assert workflow.nodes == () and workflow.edges == ()
    out = workflow_to_dict(workflow)
    assert out == {"id": "w", "name": None, "description": None, "version": None, "nodes": [], "edges": []}


def test_node_and_edge_null_defaults() -> None:
    workflow = workflow_from_dict(
        {
            "id": "w",
            "nodes": [{"id": "n", "type": "action", "config": None, "position": {"x": 3}}],
            "edges": [
                {"id": "e", "source": "a", "target": "b", "priority": None, "isDefault": None, "isTimeout": None}
            ],
        }
    )
    node = workflow_to_dict(workflow)["nodes"][0]
    assert node["config"] == {}
    assert node["position"] == {"x": 3.0, "y": 0.0}
    assert type(node["position"]["x"]) is float
    edge = workflow_to_dict(workflow)["edges"][0]
    assert edge["priority"] == 0 and edge["isDefault"] is False and "isTimeout" not in edge


def test_node_type_wire_values_and_unknown_type() -> None:
    assert [nodeType.value for nodeType in NodeType] == [
        "start",
        "end",
        "action",
        "human-task",
        "receive-event",
        "wait",
    ]
    with pytest.raises(ValueError, match="type"):
        workflow_from_dict({"id": "w", "nodes": [{"id": "n", "type": "fork"}]})


def test_boolean_is_not_an_integer_priority() -> None:
    with pytest.raises(ValueError, match="priority"):
        workflow_from_dict({"id": "w", "edges": [{"id": "e", "priority": True}]})


def test_text_codecs_round_trip() -> None:
    text = json.dumps(minimal_instance_wire({"k": [1, 2.5, "é"]}))
    assert json.loads(dump_instance(load_instance(text))) == json.loads(text)
    workflowText = json.dumps(workflow_wire())
    assert json.loads(dump_workflow(load_workflow(workflowText))) == json.loads(workflowText)


def test_dump_rejects_opaque_payloads() -> None:
    instance = instance_from_dict(minimal_instance_wire({}))
    from dataclasses import replace

    from apitomy_flow.snapshots import freeze

    opaque = replace(instance, context=freeze({"host": object()}))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="JSON"):
        dump_instance(opaque)
