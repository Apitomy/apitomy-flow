from lib import *

EL = "WorkflowEngineEligibilityTest"
AS = "AsyncActionNodeTest"
WN = "WaitNodeTest"
HO = "WorkflowEngineHumanTaskOutputTest"
K = "WorkflowEngineContextKeyTest"
HE = ["runtime-host-v1", "runtime-events-v1"]
H = ["runtime-host-v1"]
KINDS = ["action", "human-task", "receive-event", "wait"]
PENDING = {"executors": {"pending": script(result("pending", {}), repeatLast=True)}}
APPROVED = {"type": "approved"}


def parked(nodeId, kind):
    return {"action": lambda: action(nodeId, "pending"), "human-task": lambda: human(nodeId),
            "receive-event": lambda: receive(nodeId, "approved"), "wait": lambda: wait(nodeId, "PT1M")}[kind]()


def eligible(prefix, kind, nodeId):
    """Node-addressed and convenience info/match for an eligible node of ``kind``."""
    program, assertions = [], []
    for k in KINDS:
        program += [cmd_info(f"{prefix}-{k}", k, nodeId), cmd_info(f"{prefix}-{k}-any", k)]
        if k == kind:
            assertions += [eq(f"{prefix}-{k}", "/info/nodeId", nodeId), eq(f"{prefix}-{k}-any", "/info/nodeId", nodeId)]
        else:
            assertions += [eq(f"{prefix}-{k}", "/info", None), eq(f"{prefix}-{k}-any", "/info", None)]
    program += [cmd_match(f"{prefix}-match", APPROVED, nodeId), cmd_match(f"{prefix}-match-any", APPROVED)]
    assertions += [eq(f"{prefix}-match", "/matched", kind == "receive-event"),
                   eq(f"{prefix}-match-any", "/matched", kind == "receive-event")]
    return program, assertions


def ineligible(prefix, nodeId):
    program = [cmd_info(f"{prefix}-{k}", k, nodeId) for k in KINDS] + [cmd_match(f"{prefix}-match", APPROVED, nodeId)]
    assertions = [eq(f"{prefix}-{k}", "/info", None) for k in KINDS] + [eq(f"{prefix}-match", "/matched", False)]
    return program, assertions


def cases():
    cs = []
    for kind in KINDS:
        workflow = wf([start(), parked("first", kind), parked("future", kind), end()],
                      [edge("start-first", "start", "first"), edge("first-future", "first", "future"),
                       edge("future-end", "future", "end")])
        program, assertions = [cmd_start(workflow, {})], [status("start", "waiting")]
        for prefix, nodeId, ok in [("first", "first", True), ("future", "future", False), ("missing", "missing", False),
                                   ("startNode", "start", False)]:
            p, a = eligible(prefix, kind, nodeId) if ok else ineligible(prefix, nodeId)
            program += p
            assertions += a
        program.append(cmd_complete("advance", "first"))
        assertions.append(status("advance", "waiting"))
        for prefix, nodeId, ok in [("next", "future", True), ("done", "first", False)]:
            p, a = eligible(prefix, kind, nodeId) if ok else ineligible(prefix, nodeId)
            program += p
            assertions += a
        cs.append(case(
            f"introspection.eligibility.{kind}-future-and-completed-nodes-are-ineligible",
            HE, program, assertions,
            description="Only the active parked activation is eligible; future, completed, unknown and start nodes are not, and other info kinds return null.",
            host=PENDING if kind == "action" else None,
            provenance=[src(EL, "futureAndPreviouslyCompletedNodesAreIneligible")]))
        workflow = wf([start(), parked("left", kind), parked("right", kind), end()],
                      [edge("start-left", "start", "left"), edge("start-right", "start", "right"),
                       edge("left-end", "left", "end"), edge("right-end", "right", "end")])
        program = [cmd_start(workflow, {})]
        assertions = [status("start", "waiting"), eq("start", "/state/currentNodeId", None),
                      branches("start", [("root.0", "left"), ("root.1", "right")])]
        for prefix, nodeId in [("left", "left"), ("right", "right")]:
            p, a = eligible(prefix, kind, nodeId)
            # convenience methods select the first eligible branch in activeBranches order
            a = [x if not x["at"].endswith("-any") or x["path"] != "/info/nodeId" else dict(x, value="left") for x in a]
            program += p
            assertions += a
        program.append(cmd_complete("afterLeft", "left"))
        assertions.append(status("afterLeft", "waiting"))
        p, a = ineligible("leftDone", "left")
        program += p
        assertions += a
        p, a = eligible("rightStill", kind, "right")
        program += p
        assertions += a
        cs.append(case(
            f"introspection.eligibility.{kind}-parallel-siblings-remain-addressable",
            HE + ["parallel-v1"], program, assertions,
            description="Both parked siblings are addressable; convenience methods return the first eligible branch; a completed sibling becomes ineligible while the other stays eligible.",
            host=PENDING if kind == "action" else None,
            provenance=[src(EL, "activeSiblingQueriesRespectNodeTypeAndRemainEligibleAfterOtherBranchCompletes")]))
    # ---------------------------------------------------------------- mixed kinds / convenience selection
    mixed = wf([start(), human("task"), action("call", "pending"), receive("event", "approved"), action("join", "noop"), end()],
               [edge("s-task", "start", "task"), edge("s-call", "start", "call"), edge("s-event", "start", "event"),
                edge("task-join", "task", "join"), edge("call-join", "call", "join"), edge("event-join", "event", "join"),
                edge("join-end", "join", "end")])
    cs.append(case(
        "introspection.convenience.first-eligible-branch-of-the-requested-kind",
        HE + ["parallel-v1"],
        [cmd_start(mixed, {}), cmd_info("action", "action"), cmd_info("human", "human-task"),
         cmd_info("event", "receive-event"), cmd_info("wait", "wait"), cmd_match("match", APPROVED)],
        [branches("start", [("root.0", "task"), ("root.1", "call"), ("root.2", "event")]),
         eq("action", "/info/nodeId", "call"), eq("human", "/info/nodeId", "task"), eq("event", "/info/nodeId", "event"),
         eq("wait", "/info", None), eq("match", "/matched", True)],
        description="Without a node ID, each info method skips parked branches of other kinds.",
        host={"executors": {"pending": script(result("pending", {}))}},
        provenance=[src("WorkflowEngineParallelTest", "concurrentReceiveEventsAreBranchAddressable")]))
    # ---------------------------------------------------------------- terminal / non-waiting
    simple_action = wf([start(), action("action", "test"), end()], [edge("e1", "start", "action"), edge("e2", "action", "end")])
    program = [cmd_start(simple_action, {})] + [cmd_info(k, k) for k in KINDS] + [cmd_info("byNode", "action", "action")]
    cs.append(case(
        "introspection.terminal.completed-instance-has-no-info",
        H, program,
        [status("start", "completed")] + [eq(k, "/info", None) for k in KINDS] + [eq("byNode", "/info", None)],
        host={"executors": {"test": script(result("completed", {"executed": "test"}))}},
        provenance=[src(AS, "getActionInfoReturnsNullForNonWaiting")]))
    wait_wf = wf([start(inputs=[inp("input")]), wait("delay", "PT1M"), end()], [edge("e1", "start", "delay"), edge("e2", "delay", "end")])
    cs.append(case(
        "introspection.terminal.completed-wait-has-no-info",
        H, [cmd_start(wait_wf, {"input": "test"}), cmd_complete("complete", None), cmd_info("wait", "wait")],
        [status("complete", "completed"), eq("wait", "/info", None)],
        provenance=[src(WN, "getWaitInfoReturnsNullForCompletedInstance")]))
    cs.append(case(
        "introspection.terminal.failed-and-cancelled-instances-have-no-info",
        H, [cmd_start(wf([start(), human("task"), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")]), {}),
            {"id": "cancel", "op": "cancel"}, cmd_info("human", "human-task"), cmd_info("byNode", "human-task", "task")],
        [status("cancel", "cancelled"), branches("cancel", [("root", "task")]), eq("human", "/info", None),
         eq("byNode", "/info", None)],
        description="A cancelled instance keeps its branch but nothing is eligible."))
    # ---------------------------------------------------------------- unresolved inputs at info time
    unresolved = wf([start(), action("call", "pending", inputs={"next": "context.n + 1"}),
                     human("review", inputs={"v": "context.n + 1"}), human("edit"), action("join", "noop"), end()],
                    [edge("s-call", "start", "call"), edge("s-review", "start", "review"), edge("s-edit", "start", "edit"),
                     edge("call-join", "call", "join"), edge("review-join", "review", "join"), edge("edit-join", "edit", "join"),
                     edge("join-end", "join", "end")])
    cs.append(case(
        "introspection.inputs.unresolvable-inputs-fail-the-info-call-only",
        H + ["parallel-v1"],
        [cmd_start(unresolved, {"n": 1}), cmd_info("before", "action", "call"),
         cmd_complete("edit", "edit", output={"n": "abc"}), cmd_info("actionInfo", "action", "call"),
         cmd_info("humanInfo", "human-task", "review"), cmd_complete("call", "call", output={}),
         cmd_complete("review", "review", output={})],
        flat(eq("before", "/info/resolvedInputs", {"next": 2}), eq("start", "/executorCalls/0/inputs", {"next": 2}),
             status("edit", "waiting"), eq("edit", "/state/context", {"n": "abc"}),
             has("actionInfo", "/error", {"category": "workflow-error", "phase": "input-resolution", "nodeId": "call",
                                          "field": "next", "expression": "context.n + 1"}),
             absent("actionInfo", "/info"),
             has("humanInfo", "/error", {"category": "workflow-error", "phase": "input-resolution", "nodeId": "review",
                                         "field": "v", "expression": "context.n + 1"}),
             status("call", "waiting"), eq("call", "/state/joinArrivals", {"join": ["edit-join", "call-join"]}),
             status("review", "completed")),
        description="Info re-resolves inputs against the current context; a failure is reported to the caller without changing the parked instance.",
        host={"executors": {"pending": script(result("pending", {})), "noop": script(result("completed", {}))}},
        provenance=[src("WorkflowEngineStructuredErrorTest", "readOnlyInputIntrospectionReportsFailureWithoutMutatingParkedState")]))
    # ---------------------------------------------------------------- action info
    cs.append(case(
        "introspection.action.pending-action-details",
        H, [cmd_start(wf([start(), action("a", "agent-call", inputs={"prompt": "context.userPrompt"},
                                          outputs=[inp("response")]), end()],
                         [edge("e1", "start", "a"), edge("e2", "a", "end")]), {"userPrompt": "Analyze this CVE"}),
            cmd_info("info", "action")],
        [eq("info", "/info", {"nodeId": "a", "nodeName": "a", "actionType": "agent-call",
                              "resolvedInputs": {"prompt": "Analyze this CVE"},
                              "expectedOutputs": [{"name": "response", "type": "string", "required": True, "label": None,
                                                   "description": None, "widget": None, "defaultValue": None,
                                                   "options": None, "contextKey": None}]})],
        description="Action expected outputs are reported as declared (no human-task widget/label defaults).",
        host={"executors": {"agent-call": script(result("pending", {"correlationId": "req-42"}))}},
        provenance=[src(AS, "getActionInfoReturnsPendingActionDetails")]))
    cs.append(case(
        "introspection.action.null-for-parked-human-task",
        H, [cmd_start(wf([start(), human("task"), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")], "wf-2"), {}),
            cmd_info("info", "action"), cmd_info("wait", "wait")],
        [eq("info", "/info", None), eq("wait", "/info", None)],
        provenance=[src(AS, "getActionInfoReturnsNullForHumanTask"), src(WN, "getWaitInfoReturnsNullForHumanTask")]))
    cs.append(case(
        "introspection.action.expected-output-context-key",
        H, [cmd_start(linear(start(), action("action", "process", inputs={},
                                             outputs=[out("result", contextKey="orderResult")]), end()), {}),
            cmd_info("info", "action", "action")],
        [eq("info", "/info/expectedOutputs/0/contextKey", "orderResult")],
        host={"executors": {"process": script(result("pending", {}))}},
        provenance=[src(K, "getActionInfoParsesContextKey")]))
    # ---------------------------------------------------------------- wait info
    cs.append(case(
        "introspection.wait.parks-and-exposes-duration",
        H, [cmd_start(wf([start(inputs=[inp("input")]), wait("delay", "PT2H"), end()],
                         [edge("e1", "start", "delay"), edge("e2", "delay", "end")]), {"input": "test"}),
            cmd_info("info", "wait"), cmd_complete("complete", None)],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "delay"),
             eq("info", "/info", {"nodeId": "delay", "nodeName": "delay", "duration": "PT2H"}),
             status("complete", "completed"), eq("complete", "/state/currentNodeId", "end")),
        provenance=[src(WN, "enginePausesAtWaitNode"), src(WN, "getWaitInfoReturnsDuration"),
                    src(WN, "completeWaitNodeResumesExecution")]))
    cs.append(case(
        "introspection.wait.after-synchronous-action",
        H, [cmd_start(wf([start(inputs=[inp("input")]), action("act", "process"), wait("delay", "P1D"), end()],
                         [edge("e1", "start", "act"), edge("e2", "act", "delay"), edge("e3", "delay", "end")]),
                      {"input": "test"}),
            cmd_info("info", "wait"), cmd_complete("complete", None)],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "delay"),
             eq("start", "/state/context", {"input": "test", "processed": True}),
             eq("info", "/info/duration", "PT24H"), status("complete", "completed")),
        description="Durations use the canonical seconds-based ISO-8601 form: one day is PT24H.",
        host={"executors": {"process": script(result("completed", {"processed": True}))}},
        provenance=[src(WN, "waitNodeChainedWithActions")]))
    cs.append(case(
        "introspection.wait.runtime-parks-at-wait-node",
        ["routing-pending-v1"],
        [cmd_start(wf([start(inputs=[inp("input")]), wait("delay", "PT30M"), end()],
                      [edge("e1", "start", "delay"), edge("e2", "delay", "end")]), {"input": "test"})],
        [eq("start", "/state/history/0/nodeId", "start")],
        variants=[variant(RUNTIME, "browser-wait-advances", flat(status("start", "waiting"),
                                                                 eq("start", "/state/currentNodeId", "delay"),
                                                                 visits("start", ["start", "delay"]))),
                  variant(BROWSER, "browser-wait-advances", flat(status("start", "completed"),
                                                                 eq("start", "/state/currentNodeId", "end"),
                                                                 visits("start", ["start", "delay", "end"])))],
        provenance=[src(WN, "enginePausesAtWaitNode")]))
    # ---------------------------------------------------------------- human-task output metadata
    def human_info(outputs):
        return [cmd_start(wf([start(), human("task", description="Do it", outputs=outputs), end()],
                             [edge("e1", "start", "task"), edge("e2", "task", "end")], "wf"), {}),
                cmd_info("info", "human-task")]

    def od(name, type_, required=False, label=None, description=None, widget=None, defaultValue=None, options=None,
           contextKey=None):
        return {"name": name, "type": type_, "required": required, "label": label or name, "description": description,
                "widget": widget, "defaultValue": defaultValue, "options": options, "contextKey": contextKey}
    cs.append(case(
        "introspection.human-task.minimal-output-applies-defaults",
        H, human_info([out("decision")]),
        [eq("info", "/info/outputs", [od("decision", "string", True, widget="text")])],
        provenance=[src(HO, "minimalOutputAppliesDefaults")]))
    cs.append(case(
        "introspection.human-task.widget-inferred-from-type",
        H, human_info([{"name": "amount", "type": "number"}, {"name": "active", "type": "boolean"},
                       {"name": "payload", "type": "object"}]),
        [eq("info", "/info/outputs", [od("amount", "number", widget="number"), od("active", "boolean", widget="checkbox"),
                                      od("payload", "object", widget="textarea")])],
        provenance=[src(HO, "widgetInferredFromType")]))
    cs.append(case(
        "introspection.human-task.explicit-metadata-passes-through",
        H, human_info([{"name": "notes", "type": "string", "label": "Reviewer Notes",
                        "description": "Explain your decision", "widget": "textarea", "defaultValue": "n/a"}]),
        [eq("info", "/info/outputs", [od("notes", "string", label="Reviewer Notes", description="Explain your decision",
                                         widget="textarea", defaultValue="n/a")])],
        provenance=[src(HO, "explicitMetadataPassesThrough")]))
    cs.append(case(
        "introspection.human-task.select-options",
        H, human_info([{"name": "category", "type": "string", "widget": "select", "defaultValue": "a",
                        "options": [{"label": "Alpha", "value": "a"}, {"label": "Beta", "value": "b"}]}]),
        [eq("info", "/info/outputs", [od("category", "string", widget="select", defaultValue="a",
                                         options=[{"label": "Alpha", "value": "a"}, {"label": "Beta", "value": "b"}])])],
        provenance=[src(HO, "selectOptionsAreParsed")]))
    cs.append(case(
        "introspection.human-task.output-context-key",
        H, [cmd_start(linear(start(), human("task", description="Approve", inputs={},
                                            outputs=[out("approved", "boolean", contextKey="managerApproved")]),
                             end(), wid="wf"), {}),
            cmd_info("info", "human-task")],
        [eq("info", "/info/outputs/0/contextKey", "managerApproved"), eq("info", "/info/description", "Approve")],
        provenance=[src(K, "getHumanTaskInfoParsesContextKey")]))
    return cs
