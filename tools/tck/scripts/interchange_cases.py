"""Build ``conformance/tck/v1/cases/interchange.json`` from verified runtime cases.

Each interchange case splits an existing case's program: the prefix (with its assertions) is exported by
one runtime adapter, and the remainder (with its assertions) runs on the importing adapter with fresh host
scripts. Expected values therefore come from reviewed cases; the few additions below pin intermediate
checkpoints at the cut. Run ``uv run python scripts/interchange_cases.py`` from ``tools/tck`` and then
``python -m flow_tck validate``; update the manifest's ``interchange`` case IDs if the set changes.
"""
import copy
import json
from pathlib import Path

CASES = Path(__file__).resolve().parents[3] / "conformance" / "tck" / "v1" / "cases"
ALL = {c["id"]: c for f in CASES.glob("*.json") if f.name != "interchange.json"
       for c in json.loads(f.read_text())["cases"]}


def eq(at, path, value):
    return {"at": at, "path": path, "op": "equals", "value": value}


def pending(*types):
    script = {"responses": [{"kind": "result", "status": "pending"}], "repeatLast": True}
    return {"executors": {actionType: copy.deepcopy(script) for actionType in types}}


def split(sourceId, newId, description, cut, requires, prefixHost="keep", continuationHost=None,
          extraPrefix=(), extraContinuation=(), dropPark=False):
    source = copy.deepcopy(ALL[sourceId])
    ids = [c["id"] for c in source["program"]]
    index = ids.index(cut) + 1
    prefix, rest = source["program"][:index], source["program"][index:]
    prefixIds = set(ids[:index])
    assertions = list(source["assertions"])
    for variant in source.get("variants", []):
        assertions.extend(variant["assertions"])
    case = {"id": newId, "description": description, "requires": requires,
            "provenance": [f"conformance/tck/v1 case {sourceId} (split after '{cut}')"]}
    host = source.get("host") if prefixHost == "keep" else prefixHost
    if host:
        case["host"] = host
    case["program"] = prefix
    case["assertions"] = [a for a in assertions if a["at"] in prefixIds] + list(extraPrefix)
    interchange = {}
    if continuationHost:
        interchange["host"] = continuationHost
    interchange["program"] = rest
    interchange["assertions"] = [a for a in assertions if a["at"] not in prefixIds] + list(extraContinuation)
    case["interchange"] = interchange
    return case


cases = []
ROUTING = "parallel.routing.event-mappings-literal-inputs-and-persisted-fork-arrivals"
cases.append(split(ROUTING, "interchange.routing.receive-event-mapping",
                   "Parked receive-event resumed on the destination maps event fields into context.",
                   "persist1", ["routing-pending-v1", "parallel-v1", "runtime-host-v1", "runtime-wire-v1"],
                   continuationHost=pending("pending")))
cases.append(split(ROUTING, "interchange.routing.linear-pending-action",
                   "A parked pending action exported after event delivery completes on the destination.",
                   "resume1", ["routing-pending-v1", "parallel-v1", "runtime-host-v1", "runtime-wire-v1"],
                   continuationHost=pending("pending")))
cases.append(split(ROUTING, "interchange.routing.one-of-two-parallel-arrivals",
                   "One recorded join arrival survives the wire; the second arrival releases the join.",
                   "resume3", ["routing-pending-v1", "parallel-v1", "runtime-host-v1", "runtime-wire-v1"],
                   continuationHost=pending("pending")))
NESTED = "parallel.topology.nested-balanced-regions.chosen-first"
cases.append(split(NESTED, "interchange.parallel.nested-join-arrivals",
                   "Inner and outer join arrivals and nested branch IDs survive the wire.",
                   "complete2", ["routing-pending-v1", "parallel-v1", "runtime-host-v1", "runtime-wire-v1"],
                   continuationHost=pending("record"),
                   extraPrefix=[eq("complete2", "/state/status", "waiting"),
                                eq("complete2", "/state/activeBranches",
                                   [{"branchId": "root.0.1", "nodeId": "y"}]),
                                eq("complete2", "/state/joinArrivals", {"inner": ["e4"], "end": ["e7"]})]))
cases.append(split("actions.pending.parks-and-merges-partial-output", "interchange.actions.partial-pending-output",
                   "Partial output merged while PENDING survives the wire; the destination completes the action.",
                   "start", ["runtime-host-v1", "runtime-wire-v1"],
                   extraContinuation=[eq("finish", "/state/status", "completed"),
                                      eq("finish", "/state/context", {"correlationId": "req-42", "status": "ok"}),
                                      eq("finish", "/state/history/1/output", {"status": "ok"})]))
cases[-1]["interchange"]["program"] = [{"id": "finish", "op": "complete", "nodeId": "action",
                                        "result": {"status": "completed", "output": {"status": "ok"}}}]
cases.append(split("events.timeout.timeout-follows-timeout-edge", "interchange.events.timeout-path",
                   "A parked receive-event with a timeout edge times out on the destination.",
                   "start", ["runtime-events-v1", "runtime-host-v1", "runtime-wire-v1"],
                   continuationHost={"listeners": [{"name": "audit"}]}))
cases.append(split("history.inputs.preserved-through-wire-round-trip", "interchange.history.human-task-input",
                   "Recorded action and human-task inputs survive the wire and the destination's completion.",
                   "persist", ["runtime-host-v1", "runtime-wire-v1"]))
cases.append(split("history.title-and-body.preserved-through-wire-round-trip",
                   "interchange.history.human-task-title-and-body",
                   "Human-task titles and bodies recorded at entry survive the wire.",
                   "persist", ["routing-pending-v1", "runtime-wire-v1"]))
cases.append(split("history.title-and-body.loop-visits-capture-their-own-values",
                   "interchange.history.loop-visit-history",
                   "Per-visit loop history recorded before export is kept; the destination records the next visit.",
                   "p2", ["routing-pending-v1", "runtime-wire-v1"],
                   extraPrefix=[eq("p2", "/state/status", "waiting"), eq("p2", "/state/history/1/title", "Pass 1"),
                                eq("p2", "/state/history/2/title", "Pass 2")]))
cases.append(split("recovery.retry.mapping-error-pending-awaits-another-delivery",
                   "interchange.recovery.retry-after-deserialization",
                   "The destination's fresh error handler recovers a mapping error on an imported instance.",
                   "start", ["runtime-host-v1", "runtime-recovery-v1", "runtime-wire-v1"], prefixHost=None,
                   continuationHost=ALL["recovery.retry.mapping-error-pending-awaits-another-delivery"]["host"],
                   extraPrefix=[eq("start", "/state/status", "waiting"),
                                eq("start", "/state/activeBranches",
                                   [{"branchId": "root.0", "nodeId": "event"},
                                    {"branchId": "root.1", "nodeId": "sibling"}])]))
cases.append(split("lifecycle.cancel.waiting-instance-notifies-listener", "interchange.lifecycle.cancel-imported",
                   "Cancelling an imported waiting instance notifies the destination's listener.",
                   "start", ["runtime-host-v1", "runtime-wire-v1"],
                   continuationHost={"listeners": [{"name": "audit"}]},
                   extraPrefix=[eq("start", "/state/status", "waiting")]))
cases.append(split("lifecycle.cancel.terminal-instance-is-a-no-op", "interchange.lifecycle.terminal-cancel-no-op",
                   "Cancelling an imported completed instance is a no-op without callbacks.",
                   "complete", ["runtime-host-v1", "runtime-wire-v1"],
                   continuationHost={"listeners": [{"name": "audit"}]},
                   extraPrefix=[eq("complete", "/state/status", "completed")]))

out = {"schemaVersion": 1,
       "description": "Runtime wire interchange cases: each program is exported by one runtime adapter and the "
                      "interchange continuation runs on the importing adapter (flow-tck interchange).",
       "cases": cases}
(CASES / "interchange.json").write_text(json.dumps(out, indent=4, ensure_ascii=False) + "\n")
print([c["id"] for c in cases])
