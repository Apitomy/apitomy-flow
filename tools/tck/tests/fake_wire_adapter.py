"""Fake runtime adapter for testing the interchange coordinator's producer/consumer failure handling.

Usage: ``python fake_wire_adapter.py MODE PROFILE [RECORD]``. ``export`` builds a fixed parked instance whose
wire carries nanosecond instants and an unknown host field; ``import`` resumes it by completing the parked
visit and appending an ``end`` visit. When ``RECORD`` is given, every imported ``instance`` is written to it
verbatim so tests can prove the coordinator forwarded the producer's wire unchanged. Modes other than
``correct`` break exactly one thing.
"""

import copy
import json
import sys
from pathlib import Path
from typing import Any

PROFILES_FILE: Path = Path(__file__).resolve().parents[3] / "conformance" / "tck" / "v1" / "profiles.json"
NEW_INSTANT: str = "2026-12-14T10:00:00.5Z"


def _capabilities(profile: str) -> list[str]:
    profiles = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))["profiles"]
    return sorted(cap for cap, entry in profiles[profile]["capabilities"].items() if entry["status"] == "required")


def _parked(context: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "i-1", "workflowId": "w", "currentNodeId": "act", "status": "waiting", "context": context,
        "history": [
            {"nodeId": "start", "branchId": "root", "edgeId": None, "enteredOn": "2026-01-01T00:00:00.123456789Z",
             "completedOn": "2026-01-01T00:00:00.123456789Z", "output": {}},
            {"nodeId": "act", "branchId": "root", "edgeId": "e1", "enteredOn": "2026-01-01T00:00:00.223456789Z",
             "completedOn": None, "output": None, "title": "Act"},
        ],
        "activeBranches": [{"branchId": "root", "nodeId": "act"}], "joinArrivals": {}, "failureReason": None,
        "createdOn": "2026-01-01T00:00:00.123456789Z", "updatedOn": "2026-01-01T00:00:00.323456789Z",
        "hostExtra": {"keep": [1, None]},
    }


def _checkpoint(instance: dict[str, Any]) -> dict[str, Any]:
    return {"status": instance["status"], "currentNodeId": instance["currentNodeId"],
            "context": instance["context"], "activeBranches": instance["activeBranches"],
            "joinArrivals": instance["joinArrivals"], "failureReason": instance["failureReason"],
            "history": [{"nodeId": visit["nodeId"], "branchId": visit["branchId"], "edgeId": visit["edgeId"],
                         "completed": visit["completedOn"] is not None, "output": visit["output"]}
                        for visit in instance["history"]]}


def _resume(instance: dict[str, Any], mode: str) -> dict[str, Any]:
    resumed = copy.deepcopy(instance)
    history = resumed["history"]
    history[-1]["completedOn"] = NEW_INSTANT
    history[-1]["output"] = {}
    history.append({"nodeId": "end", "branchId": "root", "edgeId": "e2",
                    "enteredOn": "yesterday" if mode == "bad-new-timestamp" else NEW_INSTANT,
                    "completedOn": NEW_INSTANT, "output": {}})
    resumed.update(status="failed" if mode == "wrong-final" else "completed", currentNodeId=None,
                   activeBranches=[], updatedOn=NEW_INSTANT)
    if mode == "lose-nanos":
        history[0]["enteredOn"] = "2026-01-01T00:00:00.123Z"
    if mode == "rewrite-branch":
        history[1]["branchId"] = "root.0"
    return resumed


def _respond(request: dict[str, Any], mode: str, record: Path | None) -> dict[str, Any]:
    requestId = request["requestId"]
    operation = request["operation"]
    if mode == f"{operation}-protocol-error":
        return {"protocolVersion": 1, "requestId": requestId,
                "protocolError": {"code": "unsupported-command", "message": "scripted failure"}}
    instance: dict[str, Any] = {}
    observations: list[dict[str, Any]] = []
    if operation == "import":
        if record is not None:
            record.write_text(json.dumps(request["instance"]), encoding="utf-8")
        instance = request["instance"]
    for command in request["program"]:
        if command["op"] == "start":
            instance = _parked(command.get("context", {}))
        elif command["op"] == "complete":
            instance = _resume(instance, mode)
        observations.append({"commandId": command["id"], "state": _checkpoint(instance)})
    response: dict[str, Any] = {"protocolVersion": 1, "requestId": requestId, "observations": observations,
                                "workflow": {"id": "w"}, "instance": instance}
    if mode == "drop-instance" and operation == "import":
        response["instance"] = {}
    if mode == "import-harness-error" and operation == "import":
        response["harnessErrors"] = [{"kind": "adapterFailure", "message": "scripted"}]
    return response


def main() -> int:
    mode = sys.argv[1]
    profile = sys.argv[2]
    record = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    for line in sys.stdin:
        request = json.loads(line)
        if request["operation"] == "describe":
            response: dict[str, Any] = {"protocolVersion": 1, "requestId": request["requestId"],
                                        "implementation": "fake-wire", "revision": "fake-revision",
                                        "profile": profile, "capabilities": _capabilities(profile)}
        else:
            if mode == f"{request['operation']}-exit":
                return 3
            response = _respond(request, mode, record)
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
