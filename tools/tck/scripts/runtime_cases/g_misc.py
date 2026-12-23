"""Task 19 audit cases for behaviors whose native tests had no shared case yet.

Each case was written from the cited native assertions and run against every applicable profile.
"""
import json

from lib import *

M = "engine-java/src/test/java/io/apitomy/flow/"
UC = "ui/src/changeset/applyChangeSet.test.ts#"
ROUTE = ["routing-pending-v1"]
#: Content revision of DOC, agreed by all three document-tool implementations (asserted by the case's own
#: ``revision`` command, so a wrong constant fails the case rather than passing silently).
DOC_REVISION = "sha256:979b0f6659cc68186a0c8ed82f4e0599f8390f50b0cae5f718988ea133689a3a"
DOC = {"id": "w", "name": "W", "nodes": [{"id": "s", "type": "start", "name": "S", "config": {}}], "edges": []}


def n(nodeId, type_, **config):
    return {"id": nodeId, "name": nodeId, "type": type_, "config": config, "position": POS}


def e(edgeId, source, target, priority=0):
    return {"id": edgeId, "source": source, "target": target, "priority": priority, "isDefault": False}


def document_cases():
    """Change-set boundary cases (document-tools.json)."""
    cs = []
    cs.append(case("document-tools.change-set.missing-ops-is-malformed", ["document-tools-v1"],
                   [{"id": "apply", "op": "applyChanges", "document": DOC, "changeSet": {"id": "x"}}],
                   [has("apply", "/error", {"category": "change-set", "code": "malformed"}), absent("apply", "/error/field")],
                   description="A change set without ops is rejected as malformed with no op index.",
                   provenance=[UC + "applyChangeSet > rejects a change set without ops as malformed with no opIndex"]))
    cs.append(case("document-tools.change-set.non-object-is-malformed", ["document-tools-v1"],
                   [{"id": "string", "op": "applyChanges", "document": DOC, "changeSet": "x"},
                    {"id": "array", "op": "applyChanges", "document": DOC, "changeSet": []},
                    {"id": "number", "op": "applyChanges", "document": DOC, "changeSet": 3}],
                   flat([[has(c, "/error", {"category": "change-set", "code": "malformed"}), absent(c, "/error/field")]
                         for c in ("string", "array", "number")]),
                   description="A non-object change set is malformed (never stale), with no op index.",
                   provenance=[M + "changeset/ChangeSetConformanceTest.java#ChangeSetConformanceTest.nonObjectChangeSetIsMalformed",
                               UC + "applyChangeSetChecked > reports a non-object change set as malformed rather than stale"]))
    # Checked application succeeds when the base revision matches (the stale side is change-set.stale-base-revision).
    cs.append(case("document-tools.change-set.matching-base-revision-applies", ["document-tools-v1"],
                   [{"id": "base", "op": "revision", "document": DOC},
                    {"id": "apply", "op": "applyChanges", "document": DOC,
                     "changeSet": {"id": "cs", "baseRevision": DOC_REVISION, "author": "agent:test", "summary": "t",
                                   "ops": [{"op": "metadata", "patch": {"name": "Renamed"}}]}}],
                   [eq("base", "/revision", DOC_REVISION), absent("apply", "/error"),
                    eq("apply", "/document/name", "Renamed")],
                   provenance=[UC + "applyChangeSetChecked > applies when the base revision matches and rejects as stale otherwise"]))
    # Metamorphic: layout-only edits and key order never change the content revision. The expected value is the
    # reviewed conformance/content-revision.json vector "key order and positions do not matter".
    revision = "sha256:e09ffb8ddf410850689c559223eab3d60b3ab7686e2f5f56f7133bce0f53f357"
    variants = layout_variants()
    cs.append(case("document-tools.revision.layout-only-edits-keep-the-revision", ["document-tools-v1"],
                   [{"id": slug, "op": "revision", "document": document} for slug, document in variants],
                   [eq(slug, "/revision", revision) for slug, _ in variants],
                   description="Moving, removing or reordering layout and keys leaves the content revision unchanged.",
                   provenance=["conformance/tck/v1 case document-tools.revision.key-order-and-positions-do-not-matter"]))
    return cs


def layout_variants():
    """The reviewed content-revision vector document, re-laid-out and with reordered keys."""
    base = {"id": "w", "name": "W",
            "nodes": [{"id": "s", "type": "start", "name": "Start", "config": {}, "position": {"x": 10, "y": 20}},
                      {"id": "e", "type": "end", "name": "End", "config": {}, "position": {"x": 300, "y": 20}}],
            "edges": [{"id": "se", "source": "s", "target": "e", "priority": 0, "isDefault": False}]}
    moved = json.loads(json.dumps(base))
    for index, node in enumerate(moved["nodes"]):
        node["position"] = {"x": -5 * index, "y": 999}
    unpositioned = json.loads(json.dumps(base))
    for node in unpositioned["nodes"]:
        del node["position"]
    reordered = json.loads(json.dumps(base, sort_keys=True))
    return [("moved", moved), ("unpositioned", unpositioned), ("reordered", reordered)]


def cases():
    """Routing, parallel and definition cases (lifecycle.json)."""
    cs = []
    # ------------------------------------------------------------------ effective context keys
    OD = M + "model/OutputDefinitionTest.java#OutputDefinitionTest."
    for slug, output, key, method in [
            ("omitted-context-key-uses-the-name", {"name": "result", "type": "string", "required": True}, "result",
             "effectiveContextKeyDefaultsToNameWhenContextKeyOmitted"),
            ("blank-context-key-uses-the-name", {"name": "result", "type": "string", "required": True, "contextKey": "  "},
             "result", "effectiveContextKeyTreatsBlankOverrideAsAbsent")]:
        workflow = wf([start(), n("act", "action", actionType="x", outputs=[output]), end()],
                      [e("e1", "start", "act"), e("e2", "act", "end")])
        cs.append(case(f"routing.output.{slug}", ROUTE,
                       [cmd_start(workflow, {}, parkActions=True), cmd_complete("resume", "act", "completed", {"result": "42"})],
                       [status("resume", "completed"), eq("resume", "/state/context", {key: "42"})],
                       provenance=[OD + method]))
    # ------------------------------------------------------------------ priority ties
    tie = wf([start(), n("first", "action", actionType="x"), n("tie", "action", actionType="x"),
              n("late", "action", actionType="x"), n("j", "action", actionType="j"), end()],
             [e("late", "start", "late", 1), e("first", "start", "first", 0), e("tie", "start", "tie", 0),
              e("fj", "first", "j"), e("tj", "tie", "j"), e("lj", "late", "j"), e("je", "j", "end")])
    cs.append(case("parallel.routing.priority-ties-keep-declaration-order", ["routing-pending-v1", "parallel-v1"],
                   [cmd_start(tie, {}, parkActions=True), cmd_complete("late", "late", "completed", {}),
                    cmd_complete("tie", "tie", "completed", {}), cmd_complete("first", "first", "completed", {})],
                   [branches("start", [("root.0", "first"), ("root.1", "tie"), ("root.2", "late")]),
                    eq("first", "/state/joinArrivals", {}), eq("tie", "/state/joinArrivals", {"j": ["lj", "tj"]}),
                    branches("first", [("j#join", "j")])],
                   description="Fork children are ordered by priority, ties by declaration order; join arrivals are "
                               "recorded in arrival order.",
                   provenance=[M + "engine/GraphReuseTest.java#GraphReuseTest.adjacencyPreservesPriorityTiesAndIncomingDefinitionOrderWithoutRebuilding"]))
    # ------------------------------------------------------------------ definition wire round trip
    kinds = wf([start(), n("act", "action", actionType="x"), n("task", "human-task", description="d"),
                n("recv", "receive-event", eventType="t"), n("pause", "wait", duration="PT1M"), end()],
               [e("e1", "start", "act"), e("e2", "act", "task"), e("e3", "task", "recv"), e("e4", "recv", "pause"),
                e("e5", "pause", "end")])
    cs.append(case("definition.wire.round-trip-keeps-nodes-edges-and-kebab-case-kinds", ["definition-v1"],
                   [{"id": "import", "op": "definitionRoundTrip", "workflow": kinds}],
                   [eq("import", "/document/nodes", kinds["nodes"]), length("import", "/document/edges", len(kinds["edges"]))]
                   + [has("import", f"/document/edges/{i}", edge) for i, edge in enumerate(kinds["edges"])] + [
                    eq("import", "/document/id", "w"), eq("import", "/document/name", "W")],
                   description="Every node kind serializes with its kebab-case wire name; nodes and supplied edge fields "
                               "round-trip unchanged (runtimes may add explicit null condition/label).",
                   provenance=[M + "model/WorkflowSerializationTest.java#WorkflowSerializationTest.workflowRoundTrips",
                               M + "model/WorkflowSerializationTest.java#WorkflowSerializationTest.nodeTypesSerializeAsKebabCase"]))
    # ------------------------------------------------------------------ null config round trip
    nullConfig = {"id": "w", "name": "W", "nodes": [{"id": "s", "name": "S", "type": "start", "config": None, "position": POS},
                                                    {"id": "e", "name": "E", "type": "end", "config": None, "position": POS}],
                  "edges": [e("se", "s", "e")]}
    cs.append(case("definition.boundary.null-config-round-trips-as-empty", ["definition-v1"],
                   [{"id": "import", "op": "definitionRoundTrip", "workflow": nullConfig}],
                   [eq("import", "/document/nodes/0/config", {}), eq("import", "/document/nodes/1/config", {})],
                   provenance=[M + "model/WorkflowSerializationTest.java#WorkflowSerializationTest.nullConfigRoundTrips",
                               M + "model/WorkflowSerializationTest.java#WorkflowSerializationTest.nullConfigDefaultsToEmptyMap"]))
    # ------------------------------------------------------------------ reading through null
    EL = "ui/src/simulation/elEvaluator.test.ts#evaluateCondition — parity with ConditionEvaluatorTest > "

    def review_wf(condition):
        return wf([start(), human("approved", description="d"), human("fallback", description="d"), end()],
                  [edge("yes", "start", "approved", condition), edge("no", "start", "fallback", default=True),
                   edge("e1", "approved", "end"), edge("e2", "fallback", "end")])
    cs.append(case("routing.condition.absent-object-reads-as-null", ROUTE,
                   [cmd_start(review_wf("context.review.approved == true"), {}, "absent"),
                    cmd_start(review_wf("context.review.approved == true"), {"review": None}, "null"),
                    cmd_start(review_wf("context.review.approved == true"), {"review": {"approved": True}}, "approved"),
                    cmd_start(review_wf("context.review.approved != true"), {}, "negated")],
                   [branches("absent", [("root", "fallback")]), branches("null", [("root", "fallback")]),
                    branches("approved", [("root", "approved")]), branches("negated", [("root", "approved")])]
                   + [status(c, "waiting") for c in ("absent", "null", "approved", "negated")],
                   description="A condition reading a field of an absent or null object compares null instead of failing.",
                   provenance=[EL + "reading a property or index of null yields null"]))
    cs.append(case("routing.condition.event-is-not-available", ROUTE,
                   [cmd_start(review_wf("event.type != 'x'"), {})], [status("start", "failed")],
                   description="Edge conditions have no event root: reading it fails instead of reading a field of null.",
                   provenance=[EL + "event is unknown when the scope has none"]))
    reads = wf([start(), human("task", name="Review", description="d", inputs={"by": "context.review.by", "n": "context.n"},
                               title="context.review.title", body="By: ${context.review.by}.",
                               assignees=["context.review.owner", "'bob'"]), end()],
               [e("e1", "start", "task"), e("e2", "task", "end")])
    cs.append(case("history.input.absent-object-reads-as-null", ROUTE, [cmd_start(reads, {"n": 1})],
                   [status("start", "waiting"), eq("start", "/state/history/1/input", {"by": None, "n": 1}),
                    eq("start", "/state/history/1/title", "Review"), eq("start", "/state/history/1/body", "By: ."),
                    eq("start", "/state/history/1/assignees", ["bob"])],
                   description="Inputs reading a field of an absent object resolve to null and the task parks normally; "
                               "title, body and assignees treat the null like any other null result.",
                   provenance=[EL + "reading a property or index of null yields null"]))
    # ------------------------------------------------------------------ float scalar text (java-float-scalar-text)
    titled = wf([start(), {"id": "task", "name": "Task", "type": "human-task",
                           "config": {"description": "d", "title": "context.n"}, "position": POS},
                 {"id": "big", "name": "Big", "type": "human-task", "config": {"description": "d", "title": "context.big"},
                  "position": POS}, end()],
                [e("e1", "start", "task"), e("e2", "task", "big"), e("e3", "big", "end")])
    cs.append(case("history.title.float-valued-text", ROUTE,
                   [cmd_start(titled, {"n": 7.0, "big": 1e20}), cmd_complete("next", "task", "completed", {})],
                   [status("start", "waiting"), status("next", "waiting")],
                   description="Float-valued titles render with each runtime's scalar text: Java String.valueOf "
                               "keeps the binary64 form (7.0, 1.0E20); Python and the browser use the shortest "
                               "integral JSON-style text (7, 100000000000000000000).",
                   variants=[variant(["java-runtime-v1"], "java-float-scalar-text",
                                     [eq("start", "/state/history/1/title", "7.0"),
                                      eq("next", "/state/history/2/title", "1.0E20")]),
                             variant(["python-runtime-v1", "browser-simulation-v1"], "java-float-scalar-text",
                                     [eq("start", "/state/history/1/title", "7"),
                                      eq("next", "/state/history/2/title", "100000000000000000000")])],
                   provenance=["engine-java/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java:377 (title String.valueOf)"]))
    keyed = wf([start(), receive("wait", "order", match=[],
                                 correlationKey={"subscriptionKey": "context.n", "eventKey": "event.data.n"}), end()],
               [e("e1", "start", "wait"), e("e2", "wait", "end")])
    cs.append(case("events.key.float-valued-keys", ["runtime-events-v1"],
                   [cmd_start(keyed, {"n": 7.0}), cmd_info("info", "receive-event"),
                    {"id": "small", "op": "eventKey", "nodeId": "wait", "event": {"type": "order", "data": {"n": 7.0}}},
                    {"id": "large", "op": "eventKey", "nodeId": "wait", "event": {"type": "order", "data": {"n": 1e20}}}],
                   [status("start", "waiting")],
                   description="Float-valued correlation keys are rendered as text by each runtime's scalar formatting, "
                               "so the same JSON number yields different keys in Java and Python; mixed-engine hosts "
                               "must not rely on float-valued correlation keys.",
                   variants=[variant(["java-runtime-v1"], "java-float-scalar-text",
                                     [eq("info", "/info/subscriptionKey", "7.0"), eq("small", "/key", "7.0"),
                                      eq("large", "/key", "1.0E20")]),
                             variant(["python-runtime-v1"], "java-float-scalar-text",
                                     [eq("info", "/info/subscriptionKey", "7"), eq("small", "/key", "7"),
                                      eq("large", "/key", "100000000000000000000")])],
                   provenance=["engine-java/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java:546 (correlation key String.valueOf)"]))
    return cs

