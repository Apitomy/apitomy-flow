"""Derive ``conformance/tck/v1/legacy-characterization.json`` from the Java and browser adapters.

Development tool, run by hand when a legacy fixture changes:

    uv run --project tools/tck python tools/tck/scripts/characterize_legacy.py

It pins only values the legacy runners obtained from an engine at test time and requires the Java and
browser adapters to agree on each of them; any disagreement aborts instead of being pinned. The generated
cases re-assert every pinned value, and ``tests/test_legacy.py`` checks pinned driver histories against the
legacy visit counts and contexts.
"""

import json
import sys
from pathlib import Path
from typing import Any

from flow_tck.legacy import CHARACTERIZATION_FILE, slug, topology_output, topology_workflow
from flow_tck.process import AdapterProcess

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
CONFORMANCE: Path = REPO_ROOT / "conformance"
ADAPTERS: dict[str, tuple[list[str], Path]] = {
    "java": (["engine-java/tck-adapter.sh"], REPO_ROOT),
    "browser": (["node", ".tck-dist/adapter.mjs"], REPO_ROOT / "ui"),
}


class Adapters:
    """Both adapters, executing the same program and requiring identical answers."""

    def __init__(self) -> None:
        self.processes = {name: AdapterProcess(command, cwd, timeout=120)
                          for name, (command, cwd) in ADAPTERS.items()}
        self.count = 0
        for process in self.processes.values():
            process.request({"protocolVersion": 1, "requestId": "describe", "operation": "describe"})

    def observations(self, name: str, program: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.count += 1
        response = self.processes[name].request({
            "protocolVersion": 1, "requestId": f"c{self.count}", "operation": "execute",
            "caseId": "legacy.characterize", "program": program, "host": {}})
        if response.get("harnessErrors"):
            raise SystemExit(f"{name} harness errors: {response['harnessErrors']}")
        observations: list[dict[str, Any]] = response["observations"]
        return observations

    def agreed(self, program: list[dict[str, Any]], select: Any) -> Any:
        values = {name: select(self.observations(name, program)) for name in self.processes}
        if values["java"] != values["browser"]:
            raise SystemExit(f"adapters disagree: {json.dumps(values, indent=1)[:4000]}")
        return values["java"]


def _drive(adapters: Adapters, name: str, row: dict[str, Any], choose: bool, order: str) -> dict[str, Any]:
    program: list[dict[str, Any]] = [{"id": "start", "op": "start", "workflow": topology_workflow(row),
                                      "context": {"choose": choose}, "parkActions": True}]
    completions: list[dict[str, Any]] = []
    for _attempt in range(50):
        state = adapters.observations(name, program)[-1]["state"]
        if state["status"] != "waiting":
            break
        branch = state["activeBranches"][0 if order == "first" else -1]
        nodeId = branch["nodeId"]
        count = sum(1 for visit in state["history"] if visit["nodeId"] == nodeId)
        output = topology_output(row, nodeId, count)
        completions.append({"nodeId": nodeId, "output": output})
        program.append({"id": f"complete{len(completions) - 1}", "op": "complete", "nodeId": nodeId,
                        "result": {"status": "completed", "output": output}})
    final = adapters.observations(name, program)[-1]["state"]
    return {"completions": completions, "history": [visit["nodeId"] for visit in final["history"]],
            "status": final["status"]}


def main() -> int:
    adapters = Adapters()
    result: dict[str, Any] = {
        "schemaVersion": 1,
        "description": ("Values the legacy conformance runners obtained from an engine at test time, pinned for "
                        "the generated TCK cases (which re-assert them). Derived by "
                        "tools/tck/scripts/characterize_legacy.py; the Java and browser adapters must agree "
                        "on every value."),
    }

    topology = json.loads((CONFORMANCE / "parallel-topology.json").read_text(encoding="utf-8"))
    drivers: dict[str, Any] = {}
    for row in topology:
        name = slug(row["name"])
        if "problem" in row:
            continue
        for choose in (True, False):
            for order in ("first", "last"):
                key = f"{name}.{'chosen' if choose else 'default'}-{order}"
                runs = {adapter: _drive(adapters, adapter, row, choose, order) for adapter in ADAPTERS}
                if runs["java"] != runs["browser"]:
                    raise SystemExit(f"driver {key} differs: {json.dumps(runs)}")
                if runs["java"]["status"] != "completed":
                    raise SystemExit(f"driver {key} did not complete: {runs['java']}")
                drivers[key] = {"completions": runs["java"]["completions"], "history": runs["java"]["history"]}
    result["parallelDrivers"] = drivers

    changesets = json.loads((CONFORMANCE / "changesets.json").read_text(encoding="utf-8"))
    result["changeSetBaseRevisions"] = {
        name: adapters.agreed([{"id": "r", "op": "revision", "document": document}], lambda o: o[0]["revision"])
        for name, document in changesets["workflows"].items()}

    target = CONFORMANCE / "tck" / "v1" / CHARACTERIZATION_FILE
    target.write_text(json.dumps(result, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
