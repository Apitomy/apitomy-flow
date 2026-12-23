"""Validation rule cases migrated from WorkflowValidatorTest (Java) and validateWorkflow.test.ts (browser).

Each case pins the complete problem list (length plus every problem with its full identity) so a case
asserts the rule, its severity and the node/edge it is reported on, not only that a code appears. The
workflows follow the native tests; where the Java and browser tests used different inputs for one behavior,
the case uses the stricter input and both sources map to it. Expected problems were written from the test
assertions and validator source, then characterized against all three validators (task 19).
"""
from lib import *
from g_validation_expect import EXPECT

J = "engine-java/src/test/java/io/apitomy/flow/validation/WorkflowValidatorTest.java#WorkflowValidatorTest."
U = "ui/src/validation/validateWorkflow.test.ts#validateWorkflow > "
VAL = ["validation-v1"]


_ID = object()


def n(nodeId, type_, config=None, name=_ID):
    """A node like the native test helpers: name defaults to the ID (``None`` writes JSON null), config to {}."""
    return {"id": nodeId, "name": nodeId if name is _ID else name, "type": type_,
            "config": {} if config is None else config, "position": POS}


def e(edgeId, source, target, condition=None, priority=0, isDefault=False, isTimeout=False):
    out = {"id": edgeId, "source": source, "target": target, "priority": priority, "isDefault": isDefault}
    if condition is not None:
        out["condition"] = condition
    if isTimeout:
        out["isTimeout"] = True
    return out


def w(nodes, edges, wid="w", name="W"):
    return {"id": wid, "name": name, "nodes": nodes, "edges": edges}


X_INPUT = {"inputs": [{"name": "x", "type": "string", "required": True}]}
DEFAULT_PRIORITY = 2147483647


def s(nodeId="start", config=None):
    return n(nodeId, "start", config)


def a(nodeId="a", actionType="test", **config):
    return n(nodeId, "action", {"actionType": actionType, **config})


def end(nodeId="end"):
    return n(nodeId, "end")


def through(middle, start_config=None):
    """start → middle → end with edges e1/e2 (the native tests' common shape)."""
    return w([s(config=start_config), middle, end()],
             [e("e1", "start", middle["id"]), e("e2", middle["id"], "end")])


def ht(nodeId="ht", **config):
    return n(nodeId, "human-task", config)


def recv(nodeId="r", **config):
    return n(nodeId, "receive-event", config)


#: (slug, workflow, sources, description). Expected problems live in g_validation_expect.EXPECT[slug].
def definitions():
    d = []

    def add(slug, workflow, sources, description=None):
        d.append((slug, workflow, sources, description))

    # ------------------------------------------------------------------ structural
    add("no-start-node", w([end()], []), [J + "noStartNode", U + "structural rules > NO_START_NODE when no start"])
    add("multiple-start-nodes", w([s("s1"), s("s2"), end()], [e("e1", "s1", "end"), e("e2", "s2", "end")]),
        [J + "multipleStartNodes", U + "structural rules > MULTIPLE_START_NODES"])
    add("no-end-node", w([s(), a()], [e("e1", "start", "a")]), [J + "noEndNode"])
    add("no-end-node-start-only", w([s()], []), [U + "structural rules > NO_END_NODE"])
    add("invalid-edge-source", w([s(), end()], [e("e1", "nonexistent", "end")]),
        [J + "invalidEdgeSource", U + "structural rules > INVALID_EDGE_SOURCE"])
    add("invalid-edge-target", w([s(), end()], [e("e1", "start", "nonexistent")]),
        [J + "invalidEdgeTarget", U + "structural rules > INVALID_EDGE_TARGET"])
    add("duplicate-node-id", w([s("dup"), n("dup", "end")], [e("e1", "dup", "dup")]), [J + "duplicateNodeId"])
    add("duplicate-node-id-without-edges", w([s("dup"), n("dup", "end")], []),
        [U + "structural rules > DUPLICATE_NODE_ID"])
    add("duplicate-edge-id", w([s(), end()], [e("dup", "start", "end"), e("dup", "start", "end")]),
        [J + "duplicateEdgeId", U + "structural rules > DUPLICATE_EDGE_ID"])
    add("start-has-incoming", w([s(), a(), end()], [e("e1", "start", "a"), e("e2", "a", "start"), e("e3", "a", "end")]),
        [J + "startHasIncoming", U + "structural rules > START_HAS_INCOMING"])
    add("end-has-outgoing", w([s(), end(), a()], [e("e1", "start", "end"), e("e2", "end", "a")]),
        [J + "endHasOutgoing", U + "structural rules > END_HAS_OUTGOING"])
    add("missing-action-inputs-warning-and-no-missing-outputs", through(a()),
        [J + "missingActionInputs", J + "missingActionOutputsIsNotAProblem"],
        "An action without inputs is reported; an action without outputs is not.")
    add("missing-action-type", through(n("a", "action", {}, "A")),
        [J + "missingActionType", U + "structural rules > MISSING_ACTION_TYPE"])
    add("null-config-is-treated-as-empty", through({"id": "a", "name": "A", "type": "action", "config": None,
                                                    "position": POS}),
        [J + "validatorHandlesNullConfigNode"], "A null config validates as an empty config (MISSING_ACTION_TYPE).")
    # ------------------------------------------------------------------ connectivity
    add("no-outgoing-edges", w([s(), a(), end()], [e("e1", "start", "a")]),
        [J + "noOutgoingEdges", U + "connectivity rules > NO_OUTGOING_EDGES"])
    add("disconnected-node", w([s(), end(), a("orphan")], [e("e1", "start", "end")]),
        [J + "disconnectedNode", U + "connectivity rules > DISCONNECTED_NODE"])
    # ------------------------------------------------------------------ edges and conditions
    add("no-default-edge", w([s(), a("a1", "t"), a("a2", "t"), end()],
                             [e("edge1", "start", "a1", "context.x == 1", 1), e("edge2", "start", "a2", "context.x == 2", 2),
                              e("edge3", "a1", "end"), e("edge4", "a2", "end")]),
        [J + "noDefaultEdge", U + "edge/condition rules > NO_DEFAULT_EDGE with conditional edges"])
    add("multiple-default-edges", w([s(), end("end1"), end("end2")],
                                    [e("e1", "start", "end1", priority=DEFAULT_PRIORITY, isDefault=True),
                                     e("e2", "start", "end2", priority=DEFAULT_PRIORITY, isDefault=True)]),
        [J + "multipleDefaultEdges", U + "edge/condition rules > MULTIPLE_DEFAULT_EDGES"])
    for slug, condition, title in [
            ("unbalanced-parentheses", "(context.x == 1", "INVALID_CONDITION for unbalanced parentheses"),
            ("unclosed-string", "context.x == 'hello", "INVALID_CONDITION for unclosed string literal"),
            ("unbalanced-brackets", "context.items[0", "INVALID_CONDITION for unbalanced brackets"),
            ("valid-expression", "context.x == 1 && (context.y == 'hello')", "no INVALID_CONDITION for valid expression"),
            ("escaped-quote", "context.x == 'it\\'s ok'", "no INVALID_CONDITION for escaped quote inside string"),
            ("escaped-backslash", "context.x == 'hello\\\\'",
             "no INVALID_CONDITION for escaped backslash before closing quote")]:
        add(f"condition-{slug}", w([s(), end()], [e("e1", "start", "end", condition)]),
            [U + "edge/condition rules > " + title])
    add("default-sharing-priority-is-not-a-duplicate-priority",
        w([s(), a("a", "x"), end()], [e("e1", "start", "a", "context.x == 1", 0), e("e2", "start", "end", isDefault=True),
                                      e("e3", "a", "end")]),
        [U + "edge/condition rules > no DUPLICATE_EDGE_PRIORITY when default edge shares priority with conditional"])
    add("default-edge-with-condition", w([s(), end()], [e("e1", "start", "end", "context.x == 1", isDefault=True)]),
        [J + "defaultEdgeWithCondition", J + "conditionalDefaultEdgeIsNotRedundant",
         U + "default edge with condition > DEFAULT_EDGE_WITH_CONDITION",
         U + "redundant default edge > no REDUNDANT_DEFAULT_EDGE when the only default edge has a condition"],
        "A conditional default edge is DEFAULT_EDGE_WITH_CONDITION, never REDUNDANT_DEFAULT_EDGE.")
    add("single-conditional-edge", w([s(), end()], [e("e1", "start", "end", "context.x == 1")]),
        [J + "singleConditionalEdge", U + "single conditional edge > SINGLE_CONDITIONAL_EDGE when only edge has condition"])
    add("single-unconditional-edge-is-clean", w([s(config=X_INPUT), end()], [e("e1", "start", "end")]),
        [J + "singleUnconditionalEdgeNoProblem",
         U + "single conditional edge > no SINGLE_CONDITIONAL_EDGE when edge is unconditional"],
        "A single unconditional edge is neither SINGLE_CONDITIONAL_EDGE nor REDUNDANT_DEFAULT_EDGE.")
    add("redundant-default-edge", w([s(), end()], [e("e1", "start", "end", isDefault=True)]),
        [J + "redundantDefaultEdge",
         U + "redundant default edge > REDUNDANT_DEFAULT_EDGE on the edge when the only outgoing edge is an unconditional default"])
    add("fallback-default-edge-is-not-redundant",
        w([s(), end("a"), end("b")], [e("e1", "start", "a", "context.x == 1"), e("e2", "start", "b", isDefault=True)]),
        [J + "fallbackDefaultEdgeIsNotRedundant",
         U + "redundant default edge > no REDUNDANT_DEFAULT_EDGE when the default is a fallback for other edges"])
    add("single-non-default-edge-is-not-redundant", w([s(), end()], [e("e1", "start", "end")]),
        [U + "redundant default edge > no REDUNDANT_DEFAULT_EDGE for a single non-default edge"])
    timeoutRecv = recv(eventType="payment", timeout="PT1H")
    add("timeout-edges-do-not-count-as-outgoing",
        w([s(), timeoutRecv, end("done"), end("expired")],
          [e("e1", "start", "r"), e("e2", "r", "done", isDefault=True), e("t", "r", "expired", isTimeout=True)]),
        [J + "timeoutEdgesDoNotCountAsOutgoingEdges", U + "redundant default edge > timeout edges do not count as outgoing edges"])
    add("timeout-edge-is-never-a-redundant-default",
        w([s(), timeoutRecv, end("done"), end("expired")],
          [e("e1", "start", "r"), e("e2", "r", "done"), e("t", "r", "expired", isDefault=True, isTimeout=True)]),
        [J + "timeoutEdgeIsNeverFlaggedAsRedundantDefault", U + "redundant default edge > never flags a timeout edge"])
    add("self-loop-edge", w([s(), a(), end()], [e("e1", "start", "a"), e("e2", "a", "a"), e("e3", "a", "end")]),
        [J + "selfLoopEdge", U + "self-loop edge > SELF_LOOP_EDGE when source equals target"])
    add("duplicate-edge", w([s(), end()], [e("e1", "start", "end"), e("e2", "start", "end")]),
        [J + "duplicateEdge", U + "duplicate edge > DUPLICATE_EDGE when same source and target"])
    timeoutOnly = recv("recv", timeout="PT5M")
    add("timeout-edge-sharing-a-target-is-not-a-duplicate",
        w([s(), timeoutOnly, end("work")], [e("e0", "start", "recv"), e("e1", "recv", "work", isDefault=True),
                                            e("e2", "recv", "work", isTimeout=True)]),
        [U + "duplicate edge > no DUPLICATE_EDGE when a timeout edge shares a target with a normal edge"])
    add("timeout-edge-first-sharing-a-target-is-not-a-duplicate",
        w([s(), timeoutOnly, end("work")], [e("e0", "start", "recv"), e("e1", "recv", "work", isTimeout=True),
                                            e("e2", "recv", "work", isDefault=True)]),
        [U + "duplicate edge > no DUPLICATE_EDGE when the timeout edge comes first"])
    add("duplicate-normal-edges-beside-a-timeout-edge",
        w([s(), timeoutOnly, end("work")], [e("e0", "start", "recv"), e("e1", "recv", "work", isTimeout=True),
                                            e("e2", "recv", "work", isDefault=True), e("e3", "recv", "work")]),
        [U + "duplicate edge > DUPLICATE_EDGE still reported for two normal edges alongside a timeout edge"])
    # ------------------------------------------------------------------ identity
    add("missing-workflow-id", w([s(), end()], [e("e1", "start", "end")], wid=None), [J + "missingWorkflowId"])
    add("blank-workflow-id", w([s(), end()], [e("e1", "start", "end")], wid="  "), [J + "blankWorkflowId"])
    add("empty-workflow-id", w([s(), end()], [e("e1", "start", "end")], wid=""),
        [U + "workflow identity > MISSING_WORKFLOW_ID when id is empty"])
    add("missing-workflow-name", w([s(), end()], [e("e1", "start", "end")], name=None), [J + "missingWorkflowName"])
    add("empty-workflow-name", w([s(), end()], [e("e1", "start", "end")], name=""),
        [J + "blankWorkflowName", U + "workflow identity > MISSING_WORKFLOW_NAME when name is empty"])
    add("empty-workflow", w([], []), [J + "emptyWorkflow", U + "empty workflow > EMPTY_WORKFLOW when no nodes"])
    add("missing-node-id", w([s(), {"id": None, "name": "A", "type": "action", "config": {"actionType": "test"},
                                     "position": POS}, end()], [e("e1", "start", "end")]), [J + "missingNodeId"])
    add("empty-node-id", w([{"id": "", "name": "A", "type": "action", "config": {"actionType": "x"}, "position": POS},
                            s(), end()], [e("e1", "start", "end")]),
        [U + "node identity > MISSING_NODE_ID when id is empty"])
    add("missing-node-id-precedes-cycle-detection",
        w([s(), {"id": None, "name": "N", "type": "action", "config": {"actionType": "test"}, "position": POS},
           a("a1", "t"), a("a2", "t"), end()],
          [e("e1", "start", "a1"), e("e2", "a1", "a2"), e("e3", "a2", "a1"), e("e4", "a2", "end")]),
        [J + "nullIdActionNodeIsRejectedBeforeCycleDetection"])
    add("missing-node-name", through(n("a", "action", {"actionType": "test"}, None)), [J + "missingNodeName"])
    add("empty-node-name", through(n("a", "action", {"actionType": "x"}, "")),
        [U + "node identity > MISSING_NODE_NAME when name is empty"])
    add("missing-edge-id", w([s(), end()], [e(None, "start", "end")]), [J + "missingEdgeId"])
    add("empty-edge-id", w([s(), end()], [e("", "start", "end")]), [U + "edge identity > MISSING_EDGE_ID when id is empty"])
    add("null-edge-target", w([s(), end()], [e("e-bad", "start", None), e("e1", "start", "end")]),
        [J + "validatorHandlesNullEdgeTarget"], "A null edge target is reported instead of failing validation.")
    add("null-edge-source", w([s(), end()], [e("e-bad", None, "end"), e("e1", "start", "end")]),
        [J + "validatorHandlesNullEdgeSource"], "A null edge source is reported instead of failing validation.")
    # ------------------------------------------------------------------ node configuration
    add("invalid-action-type-number", through(a(actionType=42)),
        [J + "invalidActionTypeValue", U + "action type value > INVALID_ACTION_TYPE_VALUE when actionType is a number"])
    add("invalid-action-type-blank", through(a(actionType="  ")),
        [J + "blankActionTypeValue", U + "action type value > INVALID_ACTION_TYPE_VALUE when actionType is blank"])
    add("invalid-inputs-type-string", through(a(inputs="not-a-map")),
        [J + "invalidInputsType", U + "invalid inputs type > INVALID_INPUTS_TYPE when inputs is a string"])
    add("invalid-inputs-type-array", through(a(inputs=["a", "b"])),
        [U + "invalid inputs type > INVALID_INPUTS_TYPE when inputs is an array"])
    add("invalid-outputs-type-string", through(a(outputs="not-a-list")),
        [J + "invalidOutputsType", U + "invalid outputs type > INVALID_OUTPUTS_TYPE when outputs is a string"])
    add("empty-action-input-expression", through(a(inputs={"url": "", "method": "context.method"}, outputs=[]), X_INPUT),
        [J + "emptyActionInputExpression",
         U + "semantic rules > EMPTY_ACTION_INPUT_EXPRESSION when action input has empty expression"])
    add("filled-action-input-expressions", through(a(inputs={"url": "context.url", "method": "context.method"}, outputs=[]),
                                                   X_INPUT),
        [U + "semantic rules > no EMPTY_ACTION_INPUT_EXPRESSION when all expressions filled"])
    decision = [{"name": "decision", "type": "string", "required": True}]
    add("empty-task-input-expression", through(ht(description="Do it", inputs={"score": ""}, outputs=decision), X_INPUT),
        [J + "emptyTaskInputExpression",
         U + "semantic rules > EMPTY_TASK_INPUT_EXPRESSION when human task input has empty expression"])
    add("filled-task-input-expressions",
        through(ht(description="Do it", inputs={"score": "context.score"}, outputs=decision), X_INPUT),
        [U + "semantic rules > no EMPTY_TASK_INPUT_EXPRESSION when all expressions filled"])
    add("missing-event-type", through(recv()), [J + "missingEventType", U + "semantic rules > MISSING_EVENT_TYPE"])
    add("invalid-event-type-blank", through(recv(eventType="  ")),
        [J + "blankEventTypeValue", U + "invalid event type value > INVALID_EVENT_TYPE_VALUE when eventType is blank"])
    for bad in ["forever", "PT0S", "P0D", "-PT5M", "P1M", "PT"]:
        add(f"invalid-lookback-{bad.lower().replace('-', 'minus-')}", through(recv(eventType="t", lookback=bad)),
            [U + "semantic rules > INVALID_LOOKBACK for %s"]
            + ([J + "invalidLookbackIsError"] if bad in ("forever", "PT0S", "-PT5M", "P1M") else [])
            + (["engine-java/src/test/java/io/apitomy/flow/model/EventLookbackTest.java#EventLookbackTest.rejectsInvalidValues"]
               if bad in ("forever", "PT0S", "P1M") else []))
    for slug, bad in [("empty", ""), ("uppercase-keyword", "RUN-START"), ("unit-suffix", "10m")]:
        add(f"invalid-lookback-{slug}", through(recv(eventType="t", lookback=bad)),
            ["engine-java/src/test/java/io/apitomy/flow/model/EventLookbackTest.java#EventLookbackTest.rejectsInvalidValues"])
    add("invalid-lookback-number", through(recv(eventType="t", lookback=10)), [J + "nonStringLookbackIsError"])
    for ok in ["run-start", "none", "PT10M", "P1DT2H", "PT0.5S"]:
        add(f"valid-lookback-{ok.lower().replace('.', '-')}", through(recv(eventType="t", lookback=ok)),
            [U + "semantic rules > accepts lookback %s"] + ([J + "validLookbackValuesAccepted"] if ok != "PT0.5S" else []))
    add("missing-task-description-and-outputs", through(ht()),
        [J + "missingTaskDescription", J + "missingTaskOutputs"])
    add("whitespace-task-description", through(ht("t", description="   ", outputs=[{"name": "x", "type": "string",
                                                                                     "required": True}])),
        [U + "semantic rules > MISSING_TASK_DESCRIPTION for whitespace-only description"])
    xOut = [{"name": "x", "type": "string", "required": True}]
    add("invalid-task-title-expression", through(ht("t", title="'Review ' +=", description="d", outputs=xOut)),
        [J + "invalidTaskTitleExpressionIsAWarning",
         U + "semantic rules > INVALID_TASK_TITLE_EXPRESSION warning for malformed title"])
    add("concatenating-task-title-expression", through(ht("t", title="'Review ' += context.id", description="d",
                                                          outputs=xOut)),
        [J + "validTaskTitleExpressionHasNoProblem", U + "semantic rules > accepts a concatenating title expression"])
    add("engine-only-task-title-syntax", through(ht("t", title="context.id.toUpperCase()", description="d", outputs=xOut)),
        [U + "semantic rules > UNSUPPORTED_EXPRESSION_DIALECT for a title using engine-only syntax"],
        "Method-call syntax in a title is outside the shared expression subset.")
    add("unsupported-expression-dialect-at-every-location",
        w([s(), ht("t", title="context.name.toUpperCase()", body="Items ${[1, 2]}", assignees=["context.owner = 'a'"],
                   description="d", outputs=xOut),
           recv("r", eventType="e", outputs=[{"contextKey": "k", "expression": "x -> x"}],
                correlationKey={"subscriptionKey": "{'a': 1}", "eventKey": "event.a; event.b"}), end()],
          [e("cond", "start", "t", "empty []", 0), e("other", "start", "end", None, 1, True), e("tr", "t", "r"),
           e("re", "r", "end")]),
        [J + "syntaxOutsideTheExpressionSubsetIsADialectWarning"],
        "Every validated expression location reports the dialect warning, also where a malformed expression is an "
        "error (output mappings and correlation keys).")
    for slug, body in [("malformed", "Hi ${'a' +=}"), ("unterminated", "Hi ${context.name")]:
        add(f"invalid-task-body-{slug}", through(ht("t", body=body, description="d", outputs=xOut)),
            [J + "invalidTaskBodyExpressionIsAWarning",
             U + "semantic rules > INVALID_TASK_BODY_EXPRESSION warning for a malformed or unterminated body"])
    add("valid-markdown-task-body", through(ht("t", body="## ${context.id}\n\nPlain {braces} and **${'x' += context.y}**",
                                               description="d", outputs=xOut)),
        [J + "validTaskBodyTemplateHasNoProblem", U + "semantic rules > accepts a valid markdown body template"])
    add("task-assignee-expressions", through(ht("t", assignees=["'alice'", "context.owner", "'a' +=", " "],
                                                description="d", outputs=xOut)),
        [J + "invalidOrBlankTaskAssigneesAreWarnings",
         U + "semantic rules > warns about malformed and blank assignees only"])
    add("object-match-configs-are-rejected",
        w([s(), recv("r1", eventType="deploy", match={"repo": "a", "branch": "main"}),
           recv("r2", eventType="deploy", match={"branch": "main", "repo": "a"}), end()],
          [e("e1", "start", "r1"), e("e2", "r1", "end"), e("e3", "start", "r2"), e("e4", "r2", "end")]),
        [U + "semantic rules > rejects object match configs before checking duplicate receivers"])
    add("missing-wait-duration", through(n("w", "wait", {}, "Wait")), [J + "missingWaitDuration"])
    add("invalid-wait-duration", through(n("w", "wait", {"duration": "30 minutes"}, "Wait")),
        [J + "invalidWaitDuration", U + "invalid wait duration > INVALID_WAIT_DURATION when duration is not ISO 8601"])
    add("valid-wait-duration", through(n("wt", "wait", {"duration": "PT30M"}), X_INPUT),
        [J + "validWaitDuration", U + "invalid wait duration > no INVALID_WAIT_DURATION for valid ISO 8601"])
    add("missing-start-inputs", w([s(), end()], [e("e1", "start", "end")]),
        [J + "missingStartInputs", U + "semantic rules > MISSING_START_INPUTS"])
    # ------------------------------------------------------------------ input/output definitions
    add("input-definition-without-name", w([s(config={"inputs": [{"type": "string", "required": True}]}), end()],
                                           [e("e1", "start", "end")]),
        [J + "invalidInputDefinitionMissingName",
         U + "input definition validation > INVALID_INPUT_DEFINITION when input has no name"])
    add("input-definition-blank-name", w([s(config={"inputs": [{"name": "  ", "type": "string", "required": True}]}),
                                          end()], [e("e1", "start", "end")]),
        [U + "input definition validation > INVALID_INPUT_DEFINITION when input name is blank"])
    add("duplicate-input-name", w([s(config={"inputs": [{"name": "x", "type": "string", "required": True},
                                                        {"name": "x", "type": "number", "required": False}]}), end()],
                                  [e("e1", "start", "end")]),
        [J + "duplicateInputName", U + "duplicate input name > DUPLICATE_INPUT_NAME when start has duplicate inputs"])
    add("start-input-default-type-mismatch",
        w([s(config={"inputs": [{"name": "n", "type": "number", "defaultValue": "abc"}]}), end()], [e("e1", "start", "end")]),
        [U + "start input default value > DEFAULT_VALUE_TYPE_MISMATCH when a start input default does not match its type"])
    add("untyped-start-input-is-a-string",
        w([s(config={"inputs": [{"name": "s", "defaultValue": 5}]}), end()], [e("e1", "start", "end")]),
        [U + "start input default value > treats an untyped start input as string"])
    add("start-input-defaults-matching-types",
        w([s(config={"inputs": [{"name": "a", "type": "string", "defaultValue": "x"},
                                {"name": "b", "type": "number", "defaultValue": 0},
                                {"name": "c", "type": "boolean", "defaultValue": False},
                                {"name": "d", "type": "object", "defaultValue": {"k": 1}},
                                {"name": "e", "type": "string", "defaultValue": None}]}), end()], [e("e1", "start", "end")]),
        [U + "start input default value > no DEFAULT_VALUE_TYPE_MISMATCH when start input defaults match their types"])
    add("duplicate-action-output-name",
        through(a(outputs=[{"name": "result", "type": "string", "required": True},
                           {"name": "result", "type": "number", "required": False}]), X_INPUT),
        [J + "duplicateOutputName", U + "duplicate output name > DUPLICATE_OUTPUT_NAME on action node"])
    add("duplicate-human-task-output-name",
        through(ht(description="Do it", outputs=[{"name": "decision", "type": "string", "required": True},
                                                 {"name": "decision", "type": "boolean", "required": False}]), X_INPUT),
        [J + "duplicateOutputNameOnHumanTask", U + "duplicate output name > DUPLICATE_OUTPUT_NAME on human task node"])
    add("duplicate-effective-context-key",
        through(a(outputs=[{"name": "result", "type": "string", "required": True},
                           {"name": "other", "type": "number", "required": False, "contextKey": "result"}]), X_INPUT),
        [J + "duplicateEffectiveContextKeyViaContextKeyAlias",
         U + "duplicate output name > DUPLICATE_OUTPUT_NAME when a contextKey alias collides with another output"])
    add("distinct-context-keys",
        through(a(outputs=[{"name": "result", "type": "string", "required": True, "contextKey": "firstResult"},
                           {"name": "result", "type": "number", "required": False, "contextKey": "secondResult"}]),
                X_INPUT),
        [J + "distinctContextKeysDoNotCollide", U + "duplicate output name > no DUPLICATE_OUTPUT_NAME when contextKeys are distinct"])
    # ------------------------------------------------------------------ receive-event output mappings
    R = U + "receive-event output mappings > "
    for slug, outputs, sources in [
            ("missing-context-key", [{"expression": "event.id"}],
             [J + "missingContextKeyOnEventOutputMapping", R + "MISSING_OUTPUT_CONTEXT_KEY when a mapping has no contextKey"]),
            ("missing-expression", [{"contextKey": "orderId"}],
             [J + "missingExpressionOnEventOutputMapping", R + "MISSING_OUTPUT_EXPRESSION when a mapping has no expression"]),
            ("balanced-invalid-expression", [{"contextKey": "orderId", "expression": "event. .id !!!"}],
             [J + "invalidExpressionOnEventOutputMapping",
              R + "INVALID_OUTPUT_EXPRESSION for a malformed expression that is delimiter-balanced"]),
            ("unbalanced-expression", [{"contextKey": "orderId", "expression": "(((unbalanced"}],
             [R + "INVALID_OUTPUT_EXPRESSION when a mapping's expression is not valid EL"]),
            ("duplicate-context-key", [{"contextKey": "orderId", "expression": "event.id"},
                                       {"contextKey": "orderId", "expression": "event.otherId"}],
             [J + "duplicateContextKeyAcrossEventOutputMappings",
              R + "DUPLICATE_OUTPUT_NAME when two mappings on the same node share a contextKey"]),
            ("non-string-context-key", [{"contextKey": 42, "expression": "event.id"}],
             [J + "nonStringContextKeyOnEventOutputMappingIsTreatedAsMissing",
              R + "MISSING_OUTPUT_CONTEXT_KEY when contextKey is not a string"]),
            ("non-string-expression", [{"contextKey": "answer", "expression": 42}],
             [J + "nonStringExpressionOnEventOutputMappingIsTreatedAsMissing",
              R + "MISSING_OUTPUT_EXPRESSION when expression is not a string"]),
            ("null-entry", [None],
             [J + "nonMapEventOutputMappingEntryIsTreatedAsMissingContextKey",
              R + "MISSING_OUTPUT_CONTEXT_KEY when a mapping entry is not an object"]),
            ("valid-mapping", [{"contextKey": "orderId", "expression": "event.id"}],
             [J + "validEventOutputMappingsProduceNoOutputMappingProblems", R + "no output-mapping problems for a valid mapping"])]:
        add(f"event-mapping-{slug}", through(recv(eventType="order.created", outputs=outputs)), sources)
    for slug, key, title in [
            ("complete", {"subscriptionKey": "context.orderId", "eventKey": "event.data.orderId"}, "accepts a complete correlationKey"),
            ("missing-expression", {"subscriptionKey": "context.orderId"},
             "MISSING_CORRELATION_KEY_EXPRESSION when an expression is absent"),
            ("unparseable", {"subscriptionKey": "(((unbalanced", "eventKey": "event.id"},
             "INVALID_CORRELATION_KEY_EXPRESSION when an expression does not parse"),
            ("not-an-object", "context.orderId", "INVALID_CORRELATION_KEY when correlationKey is not an object")]:
        add(f"correlation-key-{slug}", through(recv(eventType="order.created", correlationKey=key)), [R + title])
    # ------------------------------------------------------------------ human-task output metadata
    H = U + "human-task output metadata > "

    def task(outputs):
        return through(ht("ht", description="Do it", outputs=outputs), X_INPUT)
    for slug, outputs, sources in [
            ("select-without-options", [{"name": "choice", "type": "string", "widget": "select"}],
             [J + "selectWidgetWithoutOptionsWarns", H + "SELECT_MISSING_OPTIONS when select widget has no options"]),
            ("select-with-options", [{"name": "choice", "type": "string", "widget": "select",
                                      "options": [{"label": "A", "value": "a"}]}],
             [J + "selectWidgetWithOptionsIsClean", H + "no SELECT_MISSING_OPTIONS when select widget has options"]),
            ("option-without-value", [{"name": "choice", "type": "string", "widget": "select", "options": [{"label": "A"}]}],
             [J + "malformedOptionWithoutValueWarns", H + "MALFORMED_OUTPUT_OPTION when an option has no value"]),
            ("textarea-on-number", [{"name": "n", "type": "number", "widget": "textarea"}], [J + "widgetOnNonStringTypeWarns"]),
            ("select-on-number", [{"name": "n", "type": "number", "widget": "select", "options": [{"label": "A", "value": "a"}]}],
             [H + "WIDGET_TYPE_MISMATCH when widget set on a non-string type"]),
            ("default-type-mismatch", [{"name": "n", "type": "number", "defaultValue": "not-a-number"}],
             [J + "defaultValueTypeMismatchWarns", H + "DEFAULT_VALUE_TYPE_MISMATCH when default does not match type"]),
            ("default-matching-type", [{"name": "n", "type": "number", "defaultValue": 42}],
             [H + "no DEFAULT_VALUE_TYPE_MISMATCH when default matches type"]),
            ("minimal-output", [{"name": "decision", "type": "string", "required": True}],
             [J + "minimalOutputsProduceNoMetadataWarnings",
              H + "minimal output (name/type/required only) produces no metadata warnings"])]:
        add(f"task-output-{slug}", task(outputs), sources)
    # ------------------------------------------------------------------ automated cycles
    add("single-automated-cycle", w([s(), a("a1", "t"), a("a2", "t"), end()],
                                    [e("e1", "start", "a1"), e("e2", "a1", "a2"), e("e3", "a2", "a1"), e("e4", "a2", "end")]),
        [J + "detectsSingleAutomatedCycle"])
    add("independent-automated-cycles",
        w([s(), a("a1", "t"), a("a2", "t"), a("b1", "t"), a("b2", "t"), end()],
          [e("e1", "start", "a1"), e("e2", "a1", "a2"), e("e3", "a2", "a1"), e("e4", "a2", "b1"),
           e("e5", "b1", "b2"), e("e6", "b2", "b1"), e("e7", "b2", "end")]),
        [J + "detectsAllIndependentAutomatedCycles"])
    add("acyclic-actions", w([s(), a("a1", "t"), a("a2", "t"), end()],
                             [e("e1", "start", "a1"), e("e2", "a1", "a2"), e("e3", "a2", "end")]),
        [J + "noAutomatedCycleForAcyclicActions"])
    add("valid-workflow-has-no-errors", through(a(), X_INPUT),
        [J + "validWorkflowHasNoErrors", U + "valid workflows > valid workflow has no errors"])
    # ------------------------------------------------------------------ parallel structure
    P = U + "parallel structure > "
    add("balanced-action-fork-join",
        w([s(), a("a1", "t1"), a("a2", "t2"), a("j", "tj"), end()],
          [e("e1", "start", "a1"), e("e2", "start", "a2"), e("e3", "a1", "j"), e("e4", "a2", "j"), e("e5", "j", "end")]),
        [J + "balancedForkJoinHasNoParallelProblems"])
    add("balanced-wait-fork-join",
        w([s(), n("f", "wait"), a("a", "x"), a("b", "y"), n("j", "wait"), end()],
          [e("s", "start", "f"), e("fa", "f", "a"), e("fb", "f", "b"), e("aj", "a", "j"), e("bj", "b", "j"),
           e("je", "j", "end")]),
        [P + "no longer emits the retired UNCONDITIONAL_MULTIPLE_EDGES warning",
         P + "a well-formed structured fork/join produces no parallel-structure errors"])
    add("mixed-fork-edges-with-join",
        w([s(), a("a", "t"), a("b", "t2"), a("j", "tj"), end()],
          [e("e1", "start", "a"), e("e2", "start", "b", "context.x == 1", 1), e("e3", "a", "j"), e("e4", "b", "j"),
           e("e5", "j", "end")]),
        [J + "mixedForkEdgesIsError"])
    add("mixed-fork-edges-to-ends",
        w([s(), end("a"), end("b")], [e("ea", "start", "a"), e("eb", "start", "b", "context.x == 1")]),
        [P + "MIXED_FORK_EDGES when a node mixes unconditional and conditional edges"])
    add("fork-branches-reaching-separate-ends",
        w([s(), a("a1", "t1"), a("a2", "t2"), end("end1"), end("end2")],
          [e("e1", "start", "a1"), e("e2", "start", "a2"), e("e3", "a1", "end1"), e("e4", "a2", "end2")]),
        [J + "forkBranchReachingEndIsError"])
    add("fork-branch-reaching-end-before-join",
        w([s(), a("a", "x"), a("b", "y"), n("j", "wait"), end("end1"), end("end2")],
          [e("fa", "start", "a"), e("fb", "start", "b"), e("aj", "a", "j"), e("be", "b", "end2"), e("je", "j", "end1")]),
        [P + "PARALLEL_BRANCH_REACHES_END when a branch can hit END before the join"])
    told = {"description": "d", "outputs": [{"name": "ok", "type": "boolean"}]}
    for slug, fork in (("human-task", ht("f", timeout="PT1H", **told)),
                       ("receive-event", recv("f", eventType="paid", timeout="PT1H"))):
        add(f"{slug}-fork-timeout-edge-into-its-own-branch",
            w([s(), fork, *(ht(i, **told) for i in ("a", "a2", "b", "j")), end()],
              [e("s", "start", "f"), e("fa", "f", "a"), e("fb", "f", "b", priority=1), e("t", "f", "a2", priority=2, isTimeout=True),
               e("a12", "a", "a2"), e("aj", "a2", "j"), e("bj", "b", "j"), e("je", "j", "end")]), [],
            "Following the timeout edge would activate one branch, so the join could never fire.")
    add("edge-reference-errors-skip-parallel-analysis",
        w([s(), a("a", "x"), end()], [e("fa", "start", "a"), e("fb", "start", "nonexistent"), e("ae", "a", "end")]),
        [P + "skips parallel analysis when there are edge-reference errors"])
    return d


def pin(problems, unordered):
    """The whole problem list, or per position when some positions have an unspecified cross-source order.

    ``None`` means the document is rejected as a definition error before semantic validation.
    """
    if problems is None:
        return [has("validate", "/error", {"category": "definition"}), absent("validate", "/problems")]
    if not unordered:
        return [eq("validate", "/problems", problems)]
    out = [length("validate", "/problems", len(problems))]
    for index, problem in enumerate(problems):
        if index in unordered:
            out += [eq("validate", f"/problems/{index}/code", problem["code"]),
                    eq("validate", f"/problems/{index}/severity", problem["severity"])]
        else:
            out.append(eq("validate", f"/problems/{index}", problem))
    return out


def cases():
    out = []
    for slug, workflow, sources, description in definitions():
        program = [{"id": "validate", "op": "validate", "workflow": workflow}]
        groups = EXPECT.get(slug, [(None, None, None, "characterize")])
        assertions = []
        variants = []
        for group in groups:
            profiles, deviationId, problems = group[:3]
            unordered = group[3] if len(group) > 3 else set()
            pinned = ([present("validate", "/problems")] if unordered == "characterize"
                      else pin(problems, unordered))
            if profiles is None:
                assertions = pinned
            else:
                variants.append(variant(profiles, deviationId, pinned))
        out.append(case(f"validation.rules.{slug}", VAL, program, assertions, description=description,
                        provenance=sources, variants=variants or None))
    return out
