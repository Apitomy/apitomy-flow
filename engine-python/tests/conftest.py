"""Shared input builders for the Python engine tests."""

from typing import Any

import pytest


def minimal_instance_wire(context: dict[str, Any] | None) -> dict[str, Any]:
    """Build an instance wire dictionary with every current field (input data only)."""
    return {
        "id": "inst-1",
        "workflowId": "wf-1",
        "currentNodeId": "task",
        "status": "waiting",
        "context": context,
        "history": [
            {
                "nodeId": "start",
                "nodeName": "Start",
                "edgeId": None,
                "edgeCondition": None,
                "enteredOn": "2026-01-02T03:04:05Z",
                "completedOn": "2026-01-02T03:04:06Z",
                "output": {},
                "branchId": None,
            }
        ],
        "activeBranches": [{"branchId": "root", "nodeId": "task"}],
        "joinArrivals": {},
        "failureReason": None,
        "createdOn": "2026-01-02T03:04:05Z",
        "updatedOn": "2026-01-02T03:04:06.123Z",
    }


@pytest.fixture
def instance_wire() -> dict[str, Any]:
    """Fixture form of :func:`minimal_instance_wire` with an empty context."""
    return minimal_instance_wire(context={})
