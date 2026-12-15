"""Shared workflow builders for graph, topology, and validation tests (wire-shaped dictionaries)."""

from typing import Any

from apitomy_flow import Workflow, workflow_from_dict


def node(nodeId: str, kind: str, config: dict[str, Any] | None = None, name: str | None = "") -> dict[str, Any]:
    """Build a node wire dictionary; ``name`` defaults to the id."""
    return {"id": nodeId, "type": kind, "name": nodeId if name == "" else name, "config": config or {}}


def start(nodeId: str = "start", inputs: list[Any] | None = None) -> dict[str, Any]:
    """Build a start node with declared ``inputs`` (an empty list by default)."""
    return node(nodeId, "start", {"inputs": [] if inputs is None else inputs})


def end(nodeId: str = "end") -> dict[str, Any]:
    """Build an end node."""
    return node(nodeId, "end")


def action(nodeId: str, actionType: str = "t") -> dict[str, Any]:
    """Build an action node with empty inputs."""
    return node(nodeId, "action", {"actionType": actionType, "inputs": {}})


def edge(
    edgeId: str,
    source: str | None,
    target: str | None,
    condition: str | None = None,
    priority: int = 0,
    isDefault: bool = False,
    isTimeout: bool = False,
) -> dict[str, Any]:
    """Build an edge wire dictionary."""
    return {
        "id": edgeId,
        "source": source,
        "target": target,
        "condition": condition,
        "priority": priority,
        "isDefault": isDefault,
        "isTimeout": isTimeout,
    }


def wire(nodes: list[Any], edges: list[Any]) -> dict[str, Any]:
    """Build a workflow wire dictionary."""
    return {"id": "w", "name": "W", "nodes": nodes, "edges": edges}


def workflow(nodes: list[Any], edges: list[Any]) -> Workflow:
    """Build a model workflow."""
    return workflow_from_dict(wire(nodes, edges))


def diamond() -> Workflow:
    """start forks to a1/a2, joining at j, then end."""
    return workflow(
        [start(), action("a1"), action("a2"), action("j"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "j"),
            edge("e4", "a2", "j"),
            edge("e5", "j", "end"),
        ],
    )
