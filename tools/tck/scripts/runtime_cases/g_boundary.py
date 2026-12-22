"""Boundary (shape preflight) cases migrated from WorkflowBoundaryTest (Java) and workflowBoundary.test.ts.

Raw definitions are sent unchanged, so shape problems are observed exactly as each validator reports them for
untrusted JSON. Expected problem lists live in g_boundary_expect.EXPECT (same format as g_validation_expect):
written from the native assertions (code, error severity, node identity), then characterized against all
three validators and reviewed. Inputs without a JSON form (non-string map keys, NaN/Infinity coordinates)
stay native.
"""
import copy

from g_boundary_expect import EXPECT
from g_validation import pin
from lib import *

J = "engine-java/src/test/java/io/apitomy/flow/validation/WorkflowBoundaryTest.java#WorkflowBoundaryTest."
U = "ui/src/utils/workflowBoundary.test.ts#workflow JSON boundary > "
VAL = ["validation-v1"]


def java_with(node):
    """WorkflowBoundaryTest.withNode: s → a → e with the given node as ``a`` (position omitted)."""
    return {"id": "w", "name": "W",
            "nodes": [{"id": "s", "name": "Start", "type": "start", "config": {}, "position": POS}, node,
                      {"id": "e", "name": "End", "type": "end", "config": {}, "position": POS}],
            "edges": [{"id": "sa", "source": "s", "target": "a", "priority": 0, "isDefault": False},
                      {"id": "ae", "source": "a", "target": "e", "priority": 0, "isDefault": False}]}


def java_node(type_, config, nodeId="a"):
    return {"id": nodeId, "name": "A", "type": type_, "config": config}


def ui_definition():
    """workflowBoundary.test.ts definition(): positionless nodes, edges without priority/isDefault."""
    return {"id": "test", "name": "Test",
            "nodes": [{"id": "s", "type": "start", "name": "Start", "config": {"inputs": []}},
                      {"id": "a", "type": "action", "name": "Action",
                       "config": {"actionType": "noop", "inputs": {}, "outputs": []}},
                      {"id": "e", "type": "end", "name": "End", "config": {}}],
            "edges": [{"id": "sa", "source": "s", "target": "a"}, {"id": "ae", "source": "a", "target": "e"}]}


def mutated(mutate):
    raw = ui_definition()
    mutate(raw)
    return raw


def setitem(target, key, value):
    target[key] = value


def definitions():
    d = []

    def add(slug, workflow, sources):
        d.append((slug, workflow, sources))

    add("null-workflow", None, [J + "rejectsNullWorkflowAndGraphEntriesWithoutIncidentalExceptions"])
    add("null-node-entry", {"id": "w", "name": "W", "nodes": [None], "edges": []},
        [J + "rejectsNullWorkflowAndGraphEntriesWithoutIncidentalExceptions"])
    add("null-edge-entry", {"id": "w", "name": "W",
                            "nodes": [{"id": "s", "name": "Start", "type": "start", "config": {}, "position": POS},
                                      {"id": "e", "name": "End", "type": "end", "config": {}, "position": POS}],
                            "edges": [None]},
        [J + "rejectsNullWorkflowAndGraphEntriesWithoutIncidentalExceptions"])
    add("null-node-and-edge-entries", {"id": "w", "name": "W", "nodes": [None], "edges": [None]},
        [J + "rejectsJsonNullEntriesAfterDeserialization"])
    add("non-object-node-entry", {"id": "w", "name": "W", "nodes": ["bad"], "edges": []},
        [J + "rejectsRawCollectionElementsWithoutClassCastExceptions"])
    add("empty-object-edge-entry", {"id": "w", "name": "W", "nodes": [], "edges": [{}]},
        [J + "rejectsRawCollectionElementsWithoutClassCastExceptions"])
    add("null-node-type", java_with(java_node(None, {})), [J + "rejectsMissingNodeKindsAndIdsBeforeTraversal"])
    add("null-node-id", java_with({"id": None, "name": "A", "type": "start", "config": {}}),
        [J + "rejectsMissingNodeKindsAndIdsBeforeTraversal"])
    add("blank-edge-source", {"id": "w", "name": "W",
                              "nodes": [{"id": "s", "name": "Start", "type": "start", "config": {}, "position": POS},
                                        {"id": "e", "name": "End", "type": "end", "config": {}, "position": POS}],
                              "edges": [{"id": "bad", "source": " ", "target": "e", "priority": 0, "isDefault": False}]},
        [J + "rejectsNonFinitePositionAndBlankEndpoints"])
    add("literal-inputs-and-host-config", java_with(java_node("action", {
        "actionType": "noop", "inputs": {"count": 3, "enabled": False, "data": {"x": [1]}}, "outputs": [],
        "host": {"custom": True}})), [J + "acceptsLiteralInputsAndAbsentLayoutWithHostConfig"])
    nested = J + "rejectsMalformedNestedCollectionsAndPrimitives"
    for slug, type_, config in [
            ("action-inputs-list", "action", {"actionType": "noop", "inputs": []}),
            ("action-outputs-map", "action", {"actionType": "noop", "outputs": {}}),
            ("action-null-output", "action", {"outputs": [None]}),
            ("action-numeric-output-name", "action", {"outputs": [{"name": 3}]}),
            ("start-inputs-map", "start", {"inputs": {}}),
            ("start-null-input", "start", {"inputs": [None]}),
            ("start-string-required", "start", {"inputs": [{"name": "x", "required": "false"}]}),
            ("human-task-object-description", "human-task", {"description": {}}),
            ("human-task-numeric-title", "human-task", {"title": 42}),
            ("human-task-numeric-body", "human-task", {"body": 42}),
            ("human-task-options-map", "human-task", {"outputs": [{"name": "x", "options": {}}]}),
            ("human-task-null-option", "human-task", {"outputs": [{"name": "x", "options": [None]}]}),
            ("receive-event-match-map", "receive-event", {"match": {}}),
            ("receive-event-null-match-entry", "receive-event", {"match": [None]}),
            ("wait-numeric-duration", "wait", {"duration": 3})]:
        add(f"nested-{slug}", java_with(java_node(type_, config)), [nested])
    for slug, assignees in [("string", "alice"), ("numeric-entry", ["'alice'", 42])]:
        add(f"nested-human-task-assignees-{slug}", java_with(java_node("human-task", {"assignees": assignees})),
            ["engine-java/src/main/java/io/apitomy/flow/validation/WorkflowShape.java"])
    # ------------------------------------------------------------------ browser JSON boundary
    for index, (slug, raw) in enumerate([
            ("null", None), ("number", 3), ("boolean", True), ("string", "workflow"), ("array", []), ("empty-object", {}),
            ("object-nodes", {"id": "x", "name": "X", "nodes": {}, "edges": []}),
            ("null-edges", {"id": "x", "name": "X", "nodes": [], "edges": None})]):
        add(f"malformed-root-{slug}", raw, [U + "reports malformed roots as structured errors: %j"])
    for slug, mutate in [
            ("unknown-kind", lambda r: r["nodes"][1].update(type="unknown")),
            ("null-node", lambda r: setitem(r["nodes"], 1, None)),
            ("null-edge", lambda r: setitem(r["edges"], 0, None)),
            ("missing-endpoints", lambda r: r["edges"].append({"id": "bad"})),
            ("blank-target", lambda r: r["edges"][0].update(target=" ")),
            ("numeric-id", lambda r: r["nodes"][1].update(id=42)),
            ("object-name", lambda r: r["nodes"][1].update(name={})),
            ("array-config", lambda r: r["nodes"][1].update(config=[])),
            ("array-inputs", lambda r: r["nodes"][1]["config"].update(inputs=[])),
            ("object-outputs", lambda r: r["nodes"][1]["config"].update(outputs={})),
            ("null-output", lambda r: r["nodes"][1]["config"].update(outputs=[None])),
            ("object-output-name", lambda r: r["nodes"][1]["config"].update(outputs=[{"name": {}}])),
            ("string-required", lambda r: r["nodes"][0]["config"].update(inputs=[{"name": "x", "required": "false"}])),
            ("object-start-inputs", lambda r: r["nodes"][0]["config"].update(inputs={})),
            ("null-start-input", lambda r: r["nodes"][0]["config"].update(inputs=[None])),
            ("object-match", lambda r: r["nodes"][1].update(type="receive-event", config={"match": {}})),
            ("null-match-entry", lambda r: r["nodes"][1].update(type="receive-event", config={"match": [None]})),
            ("numeric-duration", lambda r: r["nodes"][1].update(type="wait", config={"duration": 3})),
            ("object-description", lambda r: r["nodes"][1].update(type="human-task", config={"description": {}})),
            ("null-option", lambda r: r["nodes"][1].update(type="human-task",
                                                           config={"outputs": [{"name": "x", "options": [None]}]})),
            ("object-option-label", lambda r: r["nodes"][1].update(
                type="human-task", config={"outputs": [{"name": "x", "options": [{"label": {}, "value": "x"}]}]})),
            ("object-options", lambda r: r["nodes"][1].update(type="human-task",
                                                             config={"outputs": [{"name": "x", "options": {}}]})),
            ("object-condition", lambda r: r["edges"][0].update(condition={})),
            ("string-priority", lambda r: r["edges"][0].update(priority="1")),
            ("string-default", lambda r: r["edges"][0].update(isDefault="false")),
            ("object-label", lambda r: r["edges"][0].update(label={})),
            ("string-is-timeout", lambda r: r["edges"][0].update(isTimeout="yes")),
            ("partial-position", lambda r: r["nodes"][1].update(position={"x": 1})),
            ("string-position", lambda r: r["nodes"][1].update(position="origin"))]:
        add(f"malformed-{slug}", mutated(mutate), [U + "rejects %s before semantic analysis or rendering"])
    for nodeId in ["constructor", "toString", "__proto__", "layout-0"]:
        def rename(r, nodeId=nodeId):
            r["nodes"][1]["id"] = nodeId
            r["edges"][0]["target"] = nodeId
            r["edges"][1]["source"] = nodeId
        add(f"legitimate-id-{nodeId.strip('_').lower()}", mutated(rename),
            [U + "lays out the legitimate ID %s safely"])
    return d


def literal_inputs(type_):
    raw = ui_definition()
    raw["nodes"][1].update(type=type_, config={
        "actionType": "noop", "description": "Do it", "outputs": [],
        "inputs": {"count": 3, "zero": 0, "enabled": False, "data": {"nested": [True, None, 1]}, "list": [1, 2]}})
    return raw


def cases():
    out = []
    for slug, workflow, sources in definitions():
        assertions, variants = [], []
        if slug not in EXPECT:  # characterization pass (characterize.py); every committed slug is pinned
            assertions = [present("validate", "/problems")]
        for group in EXPECT.get(slug, []):
            profiles, deviationId, problems = group[:3]
            pinned = pin(problems, group[3] if len(group) > 3 else set())
            if profiles is None:
                assertions = pinned
            else:
                variants.append(variant(profiles, deviationId, pinned))
        out.append(case(f"validation.boundary.{slug}", VAL, [{"id": "validate", "op": "validate", "workflow": workflow}],
                        assertions, provenance=sources, variants=variants or None))
    for type_ in ["action", "human-task"]:
        raw = literal_inputs(type_)
        code = "EMPTY_ACTION_INPUT_EXPRESSION" if type_ == "action" else "EMPTY_TASK_INPUT_EXPRESSION"
        out.append(case(f"definition.boundary.literal-inputs-on-{type_}", ["definition-v1", "validation-v1"],
                        [{"id": "validate", "op": "validate", "workflow": raw},
                         {"id": "revalidate", "op": "validate", "workflow": copy.deepcopy(raw)},
                         {"id": "import", "op": "definitionRoundTrip", "workflow": copy.deepcopy(raw)}],
                        [noelem("validate", "/problems", {"severity": "error"}),
                         noelem("revalidate", "/problems", {"code": code}),
                         eq("import", "/document/nodes/1/config/inputs", raw["nodes"][1]["config"]["inputs"])],
                        description="JSON literal inputs are valid and preserved verbatim; they are not empty expressions.",
                        provenance=[U + "preserves JSON literal inputs on %s nodes"]))
    positioned = ui_definition()
    for index, node in enumerate(positioned["nodes"]):
        node["position"] = {"x": 10, "y": index * 100, "host": True}
    out.append(case("definition.boundary.explicit-positions-are-preserved", ["definition-v1"],
                    [{"id": "import", "op": "definitionRoundTrip", "workflow": positioned}],
                    flat([[eq("import", f"/document/nodes/{i}/position/x", 10),
                            eq("import", f"/document/nodes/{i}/position/y", i * 100)] for i in range(3)]),
                    description="Supplied positions survive a definition round trip; host fields inside a position "
                                "are preserved only by the browser.",
                    variants=[variant(RUNTIME, "browser-unknown-top-level-fields",
                                      [absent("import", f"/document/nodes/{i}/position/host") for i in range(3)]),
                              variant(BROWSER, "browser-unknown-top-level-fields",
                                      [eq("import", f"/document/nodes/{i}/position/host", True) for i in range(3)])],
                    provenance=[U + "preserves explicit positions and does not mutate input during validation"]))
    extended = ui_definition()
    extended["host"] = {"theme": "dark"}
    extended["nodes"][0]["hostNode"] = {"key": 1}
    extended["nodes"][1]["config"]["hostConfig"] = {"items": [None, 1]}
    extended["edges"][0]["hostEdge"] = ["custom"]
    out.append(case("definition.boundary.extensions-and-edge-defaults", ["definition-v1"],
                    [{"id": "import", "op": "definitionRoundTrip", "workflow": extended}],
                    [eq("import", "/document/nodes/1/config/hostConfig", {"items": [None, 1]}),
                     eq("import", "/document/edges/0/priority", 0), eq("import", "/document/edges/0/isDefault", False)],
                    description="Nested config extensions survive a round trip and omitted edge flags default; "
                                "top-level, node and edge extension fields are preserved only by the browser.",
                    variants=[variant(RUNTIME, "browser-unknown-top-level-fields",
                                      [absent("import", "/document/host"), absent("import", "/document/nodes/0/hostNode"),
                                       absent("import", "/document/edges/0/hostEdge")]),
                              variant(BROWSER, "browser-unknown-top-level-fields",
                                      [eq("import", "/document/host", {"theme": "dark"}),
                                       eq("import", "/document/nodes/0/hostNode", {"key": 1}),
                                       eq("import", "/document/edges/0/hostEdge", ["custom"])])],
                    provenance=[U + "normalizes optional defaults, lays out missing positions, and preserves extensions through editing"]))
    return out
