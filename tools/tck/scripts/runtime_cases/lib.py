"""Authoring helpers for hand-written runtime TCK cases (mirrors engine TestWorkflows builders)."""
from typing import Any

POS = {"x": 0, "y": 0}
RUNTIME = ["java-runtime-v1", "python-runtime-v1"]
BROWSER = ["browser-simulation-v1"]


def start(nodeId="start", inputs=None):
    return {"id": nodeId, "name": "Start", "type": "start", "config": {} if inputs is None else {"inputs": inputs},
            "position": POS}


def inp(name, type_="string", required=True):
    return {"name": name, "type": type_, "required": required}


def out(name, type_="string", required=True, contextKey=None, **extra):
    o = {"name": name, "type": type_, "required": required}
    if contextKey:
        o["contextKey"] = contextKey
    o.update(extra)
    return o


def action(nodeId, actionType="test", inputs=None, outputs=None, name=None):
    config = {"actionType": actionType}
    if inputs is not None:
        config["inputs"] = inputs
    if outputs is not None:
        config["outputs"] = outputs
    return {"id": nodeId, "name": name or nodeId, "type": "action", "config": config, "position": POS}


def human(nodeId, name=None, **config):
    return {"id": nodeId, "name": name or nodeId, "type": "human-task", "config": config, "position": POS}


def receive(nodeId, eventType="approved", name=None, **config):
    cfg = {"eventType": eventType}
    cfg.update(config)
    return {"id": nodeId, "name": name or nodeId, "type": "receive-event", "config": cfg, "position": POS}


def wait(nodeId, duration="PT1M"):
    return {"id": nodeId, "name": nodeId, "type": "wait", "config": {"duration": duration}, "position": POS}


def end(nodeId="end"):
    return {"id": nodeId, "name": "End", "type": "end", "config": {}, "position": POS}


def edge(edgeId, source, target, condition=None, priority=0, default=False, timeout=False):
    e: dict[str, Any] = {"id": edgeId, "source": source, "target": target, "priority": priority}
    if condition is not None:
        e["condition"] = condition
    if default:
        e["isDefault"] = True
        e["priority"] = 2147483647
    if timeout:
        e["isTimeout"] = True
    return e


def wf(nodes, edges, wid="w"):
    return {"id": wid, "name": "W", "nodes": nodes, "edges": edges}


def linear(*nodes, wid="w"):
    """start → ... → end with edges named source-target."""
    edges = [edge(f"{a['id']}-{b['id']}", a["id"], b["id"]) for a, b in zip(nodes, nodes[1:])]
    return wf(list(nodes), edges, wid)


# ------------------------------------------------------------------------------------------ commands
def cmd_start(workflow, context=None, cid="start", **extra):
    c = {"id": cid, "op": "start", "workflow": workflow}
    if context is not None:
        c["context"] = context
    c.update(extra)
    return c


def cmd_complete(cid, nodeId, status="completed", output=None):
    r: dict[str, Any] = {"status": status}
    if output is not None:
        r["output"] = output
    c = {"id": cid, "op": "complete", "result": r}
    if nodeId is not None:
        c["nodeId"] = nodeId
    return c


def cmd_info(cid, kind, nodeId=None):
    c = {"id": cid, "op": "info", "kind": kind}
    if nodeId is not None:
        c["nodeId"] = nodeId
    return c


def cmd_match(cid, event, nodeId=None):
    c = {"id": cid, "op": "matchesEvent", "event": event}
    if nodeId is not None:
        c["nodeId"] = nodeId
    return c


# ------------------------------------------------------------------------------------------ host
def result(status="completed", output=None):
    r: dict[str, Any] = {"kind": "result", "status": status}
    if output is not None:
        r["output"] = output
    return r


def throw(message):
    return {"kind": "throw", "message": message}


def malformed(form):
    return {"kind": "malformed", "form": form}


def resolution(act, target=None):
    r = {"kind": "resolution", "action": act}
    if target:
        r["targetNodeId"] = target
    return r


def script(*responses, repeatLast=False, expectedUnused=0):
    s: dict[str, Any] = {"responses": list(responses)}
    if repeatLast:
        s["repeatLast"] = True
    if expectedUnused:
        s["expectedUnused"] = expectedUnused
    return s


# ------------------------------------------------------------------------------------------ assertions
def eq(at, path, value):
    return {"at": at, "path": path, "op": "equals", "value": value}


def has(at, path, value):
    return {"at": at, "path": path, "op": "containsFields", "value": value}


def absent(at, path):
    return {"at": at, "path": path, "op": "absent"}


def present(at, path):
    return {"at": at, "path": path, "op": "present"}


def pattern(at, path, value):
    return {"at": at, "path": path, "op": "matchesPattern", "value": value}


def length(at, path, n):
    return {"at": at, "path": path, "op": "length", "value": n}


def elem(at, path, value):
    return {"at": at, "path": path, "op": "containsElement", "value": value}


def noelem(at, path, value):
    return {"at": at, "path": path, "op": "noElementMatching", "value": value}


def status(at, value):
    return eq(at, "/state/status", value)


def visits(at, nodeIds):
    """History node sequence: exact length plus every nodeId in order."""
    return [length(at, "/state/history", len(nodeIds))] + [
        eq(at, f"/state/history/{i}/nodeId", n) for i, n in enumerate(nodeIds)]


def branches(at, pairs):
    return eq(at, "/state/activeBranches", [{"branchId": b, "nodeId": n} for b, n in pairs])


def calls(at, n):
    return length(at, "/executorCalls", n)


def no_recovery(at):
    return eq(at, "/recoveryCalls", [])


def rcall(at, index, **fields):
    return has(at, f"/recoveryCalls/{index}", fields)


def case(caseId, requires, program, assertions, description=None, host=None, provenance=None, variants=None):
    c: dict[str, Any] = {"id": caseId}
    if description:
        c["description"] = description
    c["requires"] = requires
    if provenance:
        c["provenance"] = provenance
    if host:
        c["host"] = host
    c["program"] = program
    for a in assertions:  # controller ruling: failureReason text is limited to budget fragments
        assert not (a["path"].endswith("/failureReason") and a["op"] == "matchesPattern"
                    and a["value"] not in ("transition limit", "retry limit")), (caseId, a)
    seen = {}
    for a in assertions:
        key = (a["at"], a["path"])
        assert key not in seen or seen[key] == a, (caseId, key)
        seen[key] = a
    c["assertions"] = assertions
    if variants:
        c["variants"] = variants
    return c


def variant(profiles, deviationId, assertions):
    return {"profiles": profiles, "deviationId": deviationId, "assertions": assertions}


def flat(*items):
    """Flatten nested assertion lists."""
    result = []
    for item in items:
        if isinstance(item, list):
            result.extend(flat(*item))
        else:
            result.append(item)
    return result


def src(cls, method):
    return f"engine-java/src/test/java/io/apitomy/flow/engine/{cls}.java#{cls}.{method}"
