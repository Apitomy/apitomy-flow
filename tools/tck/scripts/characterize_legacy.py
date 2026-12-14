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
    "java": (["engine/tck-adapter.sh"], REPO_ROOT),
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

    def each(self, program: list[dict[str, Any]], select: Any) -> Any:
        """Return the agreed value, else each adapter's value (encoded as profile variants)."""
        values = {name: select(self.observations(name, program)) for name in self.processes}
        return values["java"] if values["java"] == values["browser"] else values


def _problem_index(problems: list[dict[str, Any]], expected: dict[str, Any]) -> int:
    for index, problem in enumerate(problems):
        if all(problem.get(key) == value for key, value in expected.items()):
            return index
    raise SystemExit(f"problem {expected} not reported: {problems}")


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

    invalid = json.loads((CONFORMANCE / "config-invalid-v1.json").read_text(encoding="utf-8"))
    indexes: dict[str, int] = {}
    for number, row in enumerate(invalid, start=1):
        workflow = {"id": "bad", "name": "Bad", "version": 1,
                    "nodes": [{"id": "bad", "type": row["type"], "name": "Bad", "config": row["config"]}],
                    "edges": []}
        caseId = f"validation.config.{number:02d}-{slug(row['type'])}-{slug(row['code'])}"
        indexes[caseId] = adapters.agreed([{"id": "v", "op": "validate", "workflow": workflow}],
                                          lambda o, row=row: _problem_index(o[0]["problems"], {
                                              "code": row["code"], "severity": "error", "nodeId": "bad"}))
    result["configInvalidProblemIndex"] = indexes

    config = json.loads((CONFORMANCE / "config-v1.json").read_text(encoding="utf-8"))
    result["configProblems"] = adapters.each([{"id": "v", "op": "validate", "workflow": config["workflow"]}],
                                               lambda o: o[0]["problems"])

    topology = json.loads((CONFORMANCE / "parallel-topology.json").read_text(encoding="utf-8"))
    problems: dict[str, Any] = {}
    drivers: dict[str, Any] = {}
    analyzer: dict[str, Any] = {}
    for row in topology:
        name = slug(row["name"])
        program = [{"id": "v", "op": "validate", "workflow": topology_workflow(row)}]
        if "problem" in row:
            analyzer[f"topology.{name}"] = adapters.agreed(
                [{"id": "t", "op": "topology", "workflow": topology_workflow(row)}],
                lambda o: o[0]["topology"]["problems"])
            problems[f"topology.{name}"] = adapters.agreed(program, lambda o, row=row: _problem_index(
                o[0]["problems"], {**row["problem"], "severity": "error"}))
            continue
        problems[f"topology.{name}"] = adapters.each(program, lambda o: o[0]["problems"])
        for choose in (True, False):
            for order in ("first", "last"):
                key = f"{name}.{'chosen' if choose else 'default'}-{order}"
                runs = {adapter: _drive(adapters, adapter, row, choose, order) for adapter in ADAPTERS}
                if runs["java"] != runs["browser"]:
                    raise SystemExit(f"driver {key} differs: {json.dumps(runs)}")
                if runs["java"]["status"] != "completed":
                    raise SystemExit(f"driver {key} did not complete: {runs['java']}")
                drivers[key] = {"completions": runs["java"]["completions"], "history": runs["java"]["history"]}
    result["topologyAnalyzerProblems"] = analyzer
    result["topologyProblems"] = problems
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
