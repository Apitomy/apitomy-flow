"""Routing cases migrated from simulate.test.ts, applicable to every profile (routing-pending-v1).

Every work node parks (``parkActions``), so the browser simulator and the runtimes execute the same
operation sequence: start, then one ``complete`` per parked node. The browser tests used WAIT nodes as
fork/join points; WAIT parks in the runtimes (deviation browser-wait-advances), so these cases fork from
START or an action and join at an action, which preserves the asserted behavior. Simulator overlay state
(``edgeEvaluations``, ``visitedNodeIds``, ``blockedOn``, ``transitions``) has no runtime equivalent; the
same facts are asserted through the checkpoint's history, edge IDs and active branches. The browser's
``currentNodeId`` of ``""`` with several active branches is a simulator convention and stays native.
"""
import json
from pathlib import Path

from lib import *

U = "ui/src/simulation/simulate.test.ts#"
ROUTE = ["routing-pending-v1"]
PAR = ["routing-pending-v1", "parallel-v1"]
CVE = json.loads((Path(__file__).resolve().parent / "cve_triage.json").read_text())


def n(nodeId, type_, **config):
    return {"id": nodeId, "name": nodeId, "type": type_, "config": config, "position": POS}


def e(edgeId, source, target, **extra):
    out = {"id": edgeId, "source": source, "target": target, "priority": 0, "isDefault": False}
    out.update(extra)
    return out


def w(nodes, edges):
    return {"id": "wf", "name": "wf", "nodes": nodes, "edges": edges}


def go(workflow, context=None):
    return cmd_start(workflow, {} if context is None else context, parkActions=True)


def done(cid, nodeId, output=None):
    return cmd_complete(cid, nodeId, "completed", {} if output is None else output)


def recv_case(slug, title, outputs, context, event, assertions, description=None):
    workflow = w([n("start", "start"), n("recv", "receive-event", eventType="order.created",
                                         **({"outputs": outputs} if outputs is not None else {})), n("end", "end")],
                 [e("e1", "start", "recv"), e("e2", "recv", "end")])
    return case(f"routing.simulate.{slug}", ROUTE, [go(workflow, context), done("deliver", "recv", event)],
                [status("start", "waiting"), branches("start", [("root", "recv")])] + assertions,
                description=description, provenance=[U + "node lifecycle > " + title])


def cases():
    cs = []
    # ------------------------------------------------------------------ recorded inputs
    wf1 = w([n("start", "start", inputs=[{"name": "id", "type": "string", "required": True}]),
             n("act", "action", actionType="x", inputs={"theId": "context.id", "limit": 5}),
             n("task", "human-task", inputs={"theId": "context.id"}), n("end", "end")],
            [e("e1", "start", "act"), e("e2", "act", "task"), e("e3", "task", "end")])
    cs.append(case("routing.simulate.inputs-are-recorded-at-entry", ROUTE,
                   [go(wf1, {"id": "original", "extra": 1}), done("act", "act", {"id": "changed"}), done("task", "task")],
                   flat(status("task", "completed"), visits("task", ["start", "act", "task", "end"]),
                        eq("task", "/state/history/0/input", {"id": "original"}),
                        eq("task", "/state/history/1/input", {"theId": "original", "limit": 5}),
                        eq("task", "/state/history/2/input", {"theId": "changed"}),
                        absent("task", "/state/history/3/input")),
                   description="START records declared inputs only; ACTION/HUMAN record resolved inputs as of entry.",
                   provenance=[U + "recorded inputs > records start, action and human-task inputs as of entry, not the final context"]))
    wf2 = w([n("start", "start"), n("titled", "human-task", title="'Review ' += context.id"),
             n("broken", "human-task", title="'Review ' += context.missing"), n("end", "end")],
            [e("e1", "start", "titled"), e("e2", "titled", "broken"), e("e3", "broken", "end")])
    cs.append(case("routing.simulate.titles-are-recorded-on-human-task-entries", ROUTE,
                   [go(wf2, {"id": "A-1"}), done("titled", "titled"), done("broken", "broken")],
                   flat(status("broken", "completed"), visits("broken", ["start", "titled", "broken", "end"]),
                        eq("broken", "/state/history/1/title", "Review A-1"),
                        eq("broken", "/state/history/2/title", "broken"),
                        absent("broken", "/state/history/0/title"), absent("broken", "/state/history/3/title")),
                   description="A title that fails to evaluate falls back to the node name; only human tasks record titles.",
                   provenance=[U + "recorded inputs > records the computed title on human-task entries only, falling back to the node name"]))
    wf3 = w([n("start", "start"), n("withBody", "human-task", body="Item ${context.id}", description="d"),
             n("withoutBody", "human-task", description="d"), n("end", "end")],
            [e("e1", "start", "withBody"), e("e2", "withBody", "withoutBody"), e("e3", "withoutBody", "end")])
    cs.append(case("routing.simulate.bodies-are-recorded-only-when-configured", ROUTE,
                   [go(wf3, {"id": "A-1"}), done("first", "withBody", {"id": "B-2"}), done("second", "withoutBody")],
                   flat(status("second", "completed"), eq("second", "/state/history/1/body", "Item A-1"),
                        absent("second", "/state/history/2/body"), absent("second", "/state/history/0/body")),
                   provenance=[U + "recorded inputs > records the rendered body only on human-task entries that configure one"]))
    wf4 = w([n("start", "start"), n("task", "human-task", inputs={"bad": "this is not valid !!!"}), n("end", "end")],
            [e("e1", "start", "task"), e("e2", "task", "end")])
    cs.append(case("routing.simulate.unresolvable-inputs-are-not-recorded", ROUTE, [go(wf4)],
                   flat(visits("start", ["start", "task"]), absent("start", "/state/history/0/input"),
                        absent("start", "/state/history/1/input"), branches("start", [("root", "task")])),
                   description="An input expression that cannot be resolved records no inputs on the entry.",
                   variants=[variant(RUNTIME, "browser-display-only-inputs", [status("start", "failed")]),
                             variant(BROWSER, "browser-display-only-inputs", [status("start", "waiting")])],
                   provenance=[U + "recorded inputs > records no inputs when an expression cannot be resolved"]))
    cs.append(case("routing.simulate.missing-start-node", ROUTE, [go(w([n("end", "end")], []))], [],
                   description="A definition without a start node never enters a node.",
                   variants=[variant(RUNTIME, "invalid-definition-start",
                                     [has("start", "/error", {"category": "validation"}), absent("start", "/state"),
                                      elem("start", "/problems", {"code": "NO_START_NODE", "severity": "error",
                                                                  "nodeId": None, "edgeId": None, "field": None})]),
                             variant(BROWSER, "invalid-definition-start",
                                     [status("start", "failed"), eq("start", "/state/history", []),
                                      eq("start", "/state/activeBranches", [])])],
                   provenance=[U + "startSimulation > fails immediately when there is no start node"]))
    # ------------------------------------------------------------------ start
    wfNull = w([n("start", "start", inputs=[{"name": "region", "defaultValue": "us-east"}]), n("end", "end")],
               [e("e1", "start", "end")])
    cs.append(case("routing.simulate.explicit-null-input-is-not-replaced-by-a-default", ROUTE,
                   [go(wfNull, {"region": None})],
                   [status("start", "completed"), eq("start", "/state/context", {"region": None})],
                   provenance=[U + "startSimulation > does not override an explicitly supplied null value with a default"]))
    # ------------------------------------------------------------------ edge selection
    ends = [n("start", "start"), n("a", "end"), n("b", "end")]
    cs.append(case("routing.simulate.lowest-priority-matching-edge-wins", ROUTE,
                   [go(w(ends, [e("high", "start", "a", priority=2, condition="context.x == 1"),
                                e("low", "start", "b", priority=1, condition="context.x == 1")]), {"x": 1})],
                   flat(status("start", "completed"), visits("start", ["start", "b"]),
                        eq("start", "/state/history/1/edgeId", "low")),
                   provenance=[U + "edge selection — parity with WorkflowEngine.selectEdge > chooses the lowest-priority matching conditional edge"]))
    cs.append(case("routing.simulate.default-edge-when-no-condition-matches", ROUTE,
                   [go(w(ends, [e("cond", "start", "a", priority=1, condition="context.x == 99"),
                                e("def", "start", "b", priority=2, isDefault=True)]), {"x": 1})],
                   flat(status("start", "completed"), visits("start", ["start", "b"]),
                        eq("start", "/state/history/1/edgeId", "def")),
                   provenance=[U + "edge selection — parity with WorkflowEngine.selectEdge > falls back to the default edge when no condition matches"]))
    cs.append(case("routing.simulate.no-matching-edge-fails", ROUTE,
                   [go(w([n("start", "start"), n("a", "end")], [e("cond", "start", "a", condition="context.x == 99")]),
                       {"x": 1})],
                   flat(status("start", "failed"), visits("start", ["start"]),
                        branches("start", [("root", "start")])),
                   provenance=[U + "edge selection — parity with WorkflowEngine.selectEdge > fails when no edge matches and there is no default"]))
    cs.append(case("routing.simulate.condition-error-fails-before-the-default", ROUTE,
                   [go(w(ends, [e("bad", "start", "a", priority=1, condition="this is !!! not valid"),
                                e("def", "start", "b", priority=2, isDefault=True)]))],
                   flat(status("start", "failed"), visits("start", ["start"])),
                   description="A condition that cannot be evaluated fails routing; the default edge is not taken.",
                   provenance=[U + "edge selection — parity with WorkflowEngine.selectEdge > surfaces a condition evaluation error tied to the offending edge"]))
    cs.append(case("routing.simulate.unsupported-condition-syntax-fails-before-the-default", ROUTE,
                   [go(w(ends, [e("bad", "start", "a", priority=1, condition="context.name.length() > 0"),
                                e("def", "start", "b", priority=2, isDefault=True)]), {"name": "n"})],
                   flat(status("start", "failed"), visits("start", ["start"])),
                   description="A condition outside the expression subset fails routing like any failing condition."))
    # ------------------------------------------------------------------ action outputs
    linearAct = lambda **config: w([n("start", "start"), n("act", "action", actionType="x", **config), n("end", "end")],
                                   [e("e1", "start", "act"), e("e2", "act", "end")])
    cs.append(case("routing.simulate.action-parks-and-merges-output", ROUTE,
                   [go(linearAct()), done("resume", "act", {"severity": "high"})],
                   flat(status("start", "waiting"), branches("start", [("root", "act")]),
                        status("resume", "completed"), eq("resume", "/state/context", {"severity": "high"}),
                        eq("resume", "/state/currentNodeId", "end")),
                   provenance=[U + "node lifecycle > blocks at an action node and merges its mock output into context"]))
    cs.append(case("routing.simulate.action-output-context-key-override", ROUTE,
                   [go(linearAct(outputs=[{"name": "result", "type": "string", "required": True,
                                           "contextKey": "orderResult"}])),
                    done("resume", "act", {"result": "42"})],
                   [status("resume", "completed"), eq("resume", "/state/context", {"orderResult": "42"})],
                   provenance=[U + "node lifecycle > merges an action node's mock output under its declared contextKey override"]))
    aliased = w([n("start", "start"),
                 n("first", "action", actionType="x", outputs=[{"name": "result", "type": "string", "required": True,
                                                                "contextKey": "firstResult"}]),
                 n("second", "action", actionType="x", outputs=[{"name": "result", "type": "string", "required": True,
                                                                 "contextKey": "secondResult"}]),
                 n("end", "end")], [e("e1", "start", "first"), e("e2", "first", "second"), e("e3", "second", "end")])
    cs.append(case("routing.simulate.aliased-outputs-do-not-shadow", ROUTE,
                   [go(aliased), done("first", "first", {"result": "A"}), done("second", "second", {"result": "B"})],
                   [status("second", "completed"), eq("second", "/state/context", {"firstResult": "A", "secondResult": "B"})],
                   provenance=[U + "node lifecycle > does not shadow two same-typed action nodes when each aliases its output"]))
    # ------------------------------------------------------------------ receive-event mappings
    cs.append(recv_case("receive-event-without-mappings-writes-nothing",
                        "writes nothing to context for a receive-event node with no output mappings declared", None,
                        {"existing": "keep"}, {"orderId": "ord-42", "storeId": "s1"},
                        [status("deliver", "completed"), eq("deliver", "/state/context", {"existing": "keep"})]))
    cs.append(recv_case("event-to-event-mapping-stores-the-whole-event",
                        "stores the whole event under `event` with an event -> event mapping",
                        [{"contextKey": "event", "expression": "event"}], {}, {"orderId": "ord-42"},
                        [status("deliver", "completed"), eq("deliver", "/state/context", {"event": {"orderId": "ord-42"}})]))
    cs.append(recv_case("mappings-replace-the-flat-merge",
                        "evaluates a receive-event node's output mappings against the event, replacing the flat merge",
                        [{"contextKey": "orderId", "expression": "event.payload.id"}], {},
                        {"payload": {"id": "ord-42"}, "storeId": "s1"},
                        [status("deliver", "completed"), eq("deliver", "/state/context", {"orderId": "ord-42"})]))
    cs.append(recv_case("mapping-may-reference-context",
                        "lets a receive-event output mapping expression reference existing context",
                        [{"contextKey": "region", "expression": "context.defaultRegion"}], {"defaultRegion": "us-east"},
                        {"orderId": "ord-42"},
                        [status("deliver", "completed"),
                         eq("deliver", "/state/context", {"defaultRegion": "us-east", "region": "us-east"})]))
    cs.append(recv_case("mapping-to-null-is-stored", "stores a mapping expression that resolves to null without throwing",
                        [{"contextKey": "orderId", "expression": "event.id"}], {}, {"other": "x"},
                        [status("deliver", "completed"), eq("deliver", "/state/context", {"orderId": None})]))
    cs.append(recv_case("throwing-mapping-fails-the-node",
                        "fails the simulation when a mapping expression throws instead of resuming successfully",
                        [{"contextKey": "total", "expression": "event.amount + 1"}], {}, {"amount": "not-a-number"},
                        [status("deliver", "failed"), eq("deliver", "/state/context", {})]))
    cs.append(recv_case("proto-context-key-is-an-own-property",
                        'stores a mapping to the "__proto__" context key as an own property',
                        [{"contextKey": "__proto__", "expression": "event.payload"}], {}, {"payload": {"id": 42}},
                        [status("deliver", "completed"), eq("deliver", "/state/context", {"__proto__": {"id": 42}})]))
    # ------------------------------------------------------------------ parking kinds
    cs.append(case("routing.simulate.human-task-parks", ROUTE,
                   [go(w([n("start", "start"), n("task", "human-task"), n("end", "end")],
                         [e("e1", "start", "task"), e("e2", "task", "end")]))],
                   [status("start", "waiting"), branches("start", [("root", "task")])],
                   provenance=[U + "node lifecycle > blocks at a human-task node"]))
    cs.append(case("routing.simulate.receive-event-parks", ROUTE,
                   [go(w([n("start", "start"), n("recv", "receive-event", eventType="pr.merged"), n("end", "end")],
                         [e("e1", "start", "recv"), e("e2", "recv", "end")]))],
                   [status("start", "waiting"), branches("start", [("root", "recv")])],
                   provenance=[U + "node lifecycle > blocks at a receive-event node"]))
    # ------------------------------------------------------------------ cveTriage sample
    triage = U + "end-to-end with the cveTriage sample > "
    cs.append(case("routing.simulate.cve-triage-affected", ROUTE,
                   [go(CVE, {"cveId": "CVE-1"}), done("analyze", "analyze", {"severity": "high", "affectedVersions": "1.0.0"}),
                    done("triage", "triage", {"affected": True, "triageNotes": "confirmed"}),
                    done("mitigate", "mitigate", {"mitigationPlan": "upgrade"})],
                   flat(status("mitigate", "completed"), eq("mitigate", "/state/currentNodeId", "end-mitigated"),
                        visits("mitigate", ["start", "analyze", "triage", "mitigate", "end-mitigated"]),
                        eq("mitigate", "/state/history/3/edgeId", "e3"),
                        eq("triage", "/state/history/2/title", "Triage CVE-1 (high severity)")),
                   provenance=[triage + 'takes the "affected" branch to Mitigated']))
    cs.append(case("routing.simulate.cve-triage-not-affected", ROUTE,
                   [go(CVE, {"cveId": "CVE-1"}), done("analyze", "analyze", {"severity": "low"}),
                    done("triage", "triage", {"affected": False}), done("close", "close", {"closedAt": "2026-01-01"})],
                   flat(status("close", "completed"), eq("close", "/state/currentNodeId", "end-not-affected"),
                        visits("close", ["start", "analyze", "triage", "close", "end-not-affected"]),
                        eq("close", "/state/history/3/edgeId", "e4")),
                   provenance=[triage + 'takes the default "not affected" branch to Not Affected']))
    # ------------------------------------------------------------------ branches
    cs.append(case("routing.simulate.linear-flow-runs-on-the-root-branch", ROUTE,
                   [go(linearAct()), done("resume", "act", {"done": True})],
                   flat(branches("start", [("root", "act")]), status("resume", "completed"),
                        [eq("resume", f"/state/history/{i}/branchId", "root") for i in range(3)],
                        length("resume", "/state/history", 3)),
                   provenance=[U + "active-branch model — linear parity > runs a linear flow on the root branch with attributed history"]))
    fj = w([n("start", "start"), n("a", "action", actionType="x"), n("b", "action", actionType="y"),
            n("j", "action", actionType="join"), n("end", "end")],
           [e("fa", "start", "a"), e("fb", "start", "b", priority=1), e("aj", "a", "j"), e("bj", "b", "j"),
            e("je", "j", "end")])
    F = U + "fork / AND-join > "
    cs.append(case("routing.simulate.fork-parks-each-branch-and-joins-once", PAR,
                   [go(fj), done("a", "a", {"fromA": 1}), done("b", "b", {"fromB": 2}), done("join", "j")],
                   flat(status("start", "waiting"), branches("start", [("root.0", "a"), ("root.1", "b")]),
                        eq("start", "/state/history/1/branchId", "root.0"), eq("start", "/state/history/2/branchId", "root.1"),
                        status("a", "waiting"), branches("a", [("root.1", "b")]),
                        noelem("a", "/state/history", {"nodeId": "j"}),
                        status("b", "waiting"), branches("b", [("j#join", "j")]),
                        status("join", "completed"), eq("join", "/state/context", {"fromA": 1, "fromB": 2}),
                        visits("join", ["start", "a", "b", "j", "end"])),
                   description="Both branches park on their actions; the join fires once, after the last arrival.",
                   provenance=[F + "fans out into both branches and parks each on its action",
                               F + "waits for all branches, then fires the join once and completes",
                               F + "attributes branch history to distinct child branch ids"]))
    failing = w([n("start", "start"), n("a", "action", actionType="x"), n("b", "action", actionType="y"),
                 n("j", "action", actionType="join"), n("end", "end")],
                [e("fa", "start", "a"), e("fb", "start", "b", priority=1), e("aj", "a", "j"),
                 e("bj", "b", "j", condition="context.never == true"), e("je", "j", "end")])
    cs.append(case("routing.simulate.branch-without-a-route-fails-the-instance", PAR,
                   [go(failing), done("b", "b")],
                   flat(status("b", "failed"), branches("b", [("root.0", "a"), ("root.1", "b")])),
                   description="The failing branch fails the instance; the failure state retains both branch cursors.",
                   provenance=[F + "fails the whole simulation when one branch cannot route"]))
    nested = w([n("start", "start"), n("a", "action", actionType="a"), n("g", "action", actionType="g"),
                n("c", "action", actionType="c"), n("d", "action", actionType="d"), n("ij", "action", actionType="ij"),
                n("j", "action", actionType="j"), n("end", "end")],
               [e("fa", "start", "a"), e("fg", "start", "g", priority=1), e("gc", "g", "c"), e("gd", "g", "d", priority=1),
                e("cij", "c", "ij"), e("dij", "d", "ij"), e("ijj", "ij", "j"), e("aj", "a", "j"), e("je", "j", "end")])
    cs.append(case("routing.simulate.nested-fork-join-completes-once", PAR,
                   [go(nested), done("g", "g"), done("c", "c"), done("d", "d"), done("ij", "ij"), done("a", "a"),
                    done("j", "j")],
                   flat(status("j", "completed"), visits("j", ["start", "a", "g", "c", "d", "ij", "j", "end"])),
                   provenance=[F + "handles a nested fork/join and completes once"]))
    reversed_ = w([n("start", "start"), n("a", "action", actionType="a"), n("b", "action", actionType="b"),
                   n("j", "action", actionType="j"), n("end", "end")],
                  [e("fb", "start", "b", priority=2), e("fa", "start", "a", priority=1), e("aj", "a", "j"),
                   e("bj", "b", "j"), e("je", "j", "end")])
    cs.append(case("routing.simulate.child-branch-ids-follow-priority-order", PAR,
                   [go(reversed_)],
                   [status("start", "waiting"), branches("start", [("root.0", "a"), ("root.1", "b")])],
                   provenance=[F + "assigns child branch ids in priority order, not array order"]))
    return cs
