"""Deliberately simple fake TCK adapter used to test the runner's transport and comparison gates.

Usage: ``python fake_adapter.py MODE [PROFILE [MARKER]]``. ``crash-then-<mode>`` exits on the first
execute and, once ``MARKER`` exists, restarts in ``<mode>``. The fake understands only ``expression`` commands whose
source is a JSON literal or ``context.<name> + <integer>``; it never sees expected values. Modes other than
``correct`` break the protocol (or the result) in exactly one way so tests can prove the runner fails.
"""

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

PROFILES_FILE: Path = Path(__file__).resolve().parents[3] / "conformance" / "tck" / "v1" / "profiles.json"
EXPECTATION_FIELDS: frozenset[str] = frozenset(
    ["assertions", "variants", "provenance", "requires", "description", "expected", "migration"])


def _capabilities(profile: str) -> list[str]:
    profiles = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))["profiles"]
    return sorted(cap for cap, entry in profiles[profile]["capabilities"].items() if entry["status"] == "required")


def _contains_expectations(value: Any) -> bool:
    if isinstance(value, dict):
        return any(key in EXPECTATION_FIELDS or _contains_expectations(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_expectations(item) for item in value)
    return False


def _evaluate(command: dict[str, Any]) -> dict[str, Any]:
    source: str = command["source"]
    context: dict[str, Any] = command.get("context", {})
    match = re.fullmatch(r"context\.([A-Za-z_]\w*) \+ (-?\d+)", source)
    try:
        if match:
            value: Any = float(context[match.group(1)]) + int(match.group(2))
            value = int(value) if value.is_integer() else value
        else:
            value = json.loads(source)
    except (KeyError, ValueError):
        return {"commandId": command["id"], "classification": "unsupported",
                "error": {"category": "expression"}}
    return {"commandId": command["id"], "classification": "supported",
            "value": {"kind": "json", "value": value}, "condition": value is True}


def _execute(request: dict[str, Any], mode: str, calls: list[str]) -> dict[str, Any]:
    if mode != "leaky":
        calls.clear()
    observations: list[dict[str, Any]] = []
    for executor in sorted(request.get("host", {}).get("executors", {})):
        calls.append(executor)
    for command in request["program"]:
        if command["op"] != "expression":
            return {"protocolVersion": 1, "requestId": request["requestId"],
                    "protocolError": {"code": "unsupported-command", "message": command["op"]}}
        observation = _evaluate(command)
        observation["executorCalls"] = list(calls)
        observations.append(observation)
    if mode == "wrong-result":
        for observation in observations:
            observation["value"] = {"kind": "json", "value": "wrong"}
    if mode == "unknown-observation":
        observations.append({"commandId": "ghost"})
    if mode == "missing-observation":
        observations.pop()
    return {"protocolVersion": 1, "requestId": request["requestId"], "observations": observations}


def main() -> int:
    mode = sys.argv[1]
    profile = sys.argv[2] if len(sys.argv) > 2 else "java-runtime-v1"
    calls: list[str] = []
    for line in sys.stdin:
        request = json.loads(line)
        print(f"fake adapter received {request.get('operation')}", file=sys.stderr, flush=True)
        if request["operation"] == "describe":
            if mode.startswith("crash-then-"):
                marker = Path(sys.argv[3])
                if marker.exists():
                    mode = mode.removeprefix("crash-then-")
                else:
                    marker.write_text("started", encoding="utf-8")
                    mode = "exit"
            capabilities = _capabilities(profile)
            if mode == "missing-capability":
                capabilities = capabilities[1:]
            declared = "python-runtime-v1" if mode == "wrong-profile" else profile
            response: dict[str, Any] = {"protocolVersion": 1, "requestId": request["requestId"],
                                        "implementation": "fake-adapter", "revision": "fake-revision",
                                        "profile": declared, "capabilities": capabilities}
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
            continue
        if _contains_expectations(request):
            response = {"protocolVersion": 1, "requestId": request["requestId"],
                        "protocolError": {"code": "expectation-leak", "message": "request carries expectations"}}
        else:
            response = _execute(request, mode, calls)
        if mode == "wrong-request-id":
            response["requestId"] = "not-" + request["requestId"]
        if mode == "exit":
            return 3
        if mode == "close-stdout":
            sys.stdout.close()
            os.close(1)
            time.sleep(3600)
        if mode == "timeout":
            time.sleep(3600)
        if mode == "invalid-json":
            sys.stdout.write("{not json\n")
        elif mode == "extra-stdout":
            sys.stdout.write("debug: hello\n" + json.dumps(response) + "\n")
        elif mode == "oversized":
            response["padding"] = "x" * 4096
            sys.stdout.write(json.dumps(response) + "\n")
        elif mode == "duplicate-response":
            sys.stdout.write(json.dumps(response) + "\n" + json.dumps(response) + "\n")
        else:
            sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
