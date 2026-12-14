from lib import *
from g_actions import simple, action_wf, failed_callback, AUDIT

E = "WorkflowEngineErrorTest"
SE = "WorkflowEngineStructuredErrorTest"
R = ["runtime-host-v1", "runtime-recovery-v1"]
FAIL = result("failed", {"error": "something broke"})


def mapping_wf(contextKey="amount", se="start-event", ee="event-end"):
    return wf([start(), receive("event", "approved", match=[],
                                outputs=[{"contextKey": contextKey, "expression": "event.amount + 1"}]), end()],
              [edge(se, "start", "event"), edge(ee, "event", "end")])


def edge_wf(edgeId, condition):
    return wf([start(), end()], [edge(edgeId, "start", "end", condition, 0)])


def target_node(kind):
    return {"human-task": lambda: human("target"), "wait": lambda: wait("target", "PT1M"),
            "receive-event": lambda: receive("target", "approved"), "action": lambda: action("target", "test"),
            "end": lambda: end("target")}[kind]()


def cases():
    cs = []
    cs.append(case(
        "recovery.default.failed-result-fails-without-handler",
        ["runtime-host-v1"], [cmd_start(simple(), {})],
        flat(status("start", "failed"), eq("start", "/recoveryCalls", []), eq("start", "/state/context", {}),
             failed_callback("start", 4, phase="execution", nodeId="action")),
        host={"executors": {"test": script(FAIL)}, "listeners": AUDIT},
        provenance=[src(E, "defaultHandlerFailsWorkflowOnNodeError")]))
    cs.append(case(
        "recovery.default.executor-throw-fails-without-handler",
        ["runtime-host-v1"], [cmd_start(simple(), {})],
        flat(status("start", "failed"), failed_callback("start", 4, phase="execution", nodeId="action", message="executor exploded")),
        host={"executors": {"test": script(throw("executor exploded"))}, "listeners": AUDIT},
        provenance=[src(E, "defaultHandlerFailsWorkflowOnException")]))
    cs.append(case(
        "recovery.handler.receives-failed-result-without-cause",
        R, [cmd_start(simple(), {})],
        flat(status("start", "failed"),
             eq("start", "/recoveryCalls", [{"phase": "execution", "nodeId": "action", "edgeId": None,
                                             "expression": None, "field": None, "handlerNodeId": "action",
                                             "resultStatus": "failed", "hasCause": False, "suppressedCount": 0,
                                             "response": "fail"}])),
        host={"executors": {"test": script(FAIL)}, "recovery": script(resolution("fail"))},
        provenance=[src(E, "handleNodeErrorReceivesResultOnFailed")]))
    cs.append(case(
        "recovery.handler.receives-executor-exception-as-cause",
        R, [cmd_start(simple(), {})],
        flat(status("start", "failed"),
             eq("start", "/recoveryCalls", [{"phase": "execution", "nodeId": "action", "edgeId": None,
                                             "expression": None, "field": None, "handlerNodeId": "action",
                                             "resultStatus": None, "hasCause": True, "causeCategory": "scripted",
                                             "causeMessage": "executor exploded", "suppressedCount": 0,
                                             "response": "fail"}])),
        host={"executors": {"test": script(throw("executor exploded"))}, "recovery": script(resolution("fail"))},
        provenance=[src(E, "handleNodeErrorReceivesExceptionOnThrow")]))
    two_ends = wf([start(inputs=[]), action("a", "fail"), end(), end("error-end")],
                  [edge("e1", "start", "a"), edge("e2", "a", "end", "true", 1), edge("e3", "a", "error-end", default=True)])
    cs.append(case(
        "recovery.transition.to-error-end-records-history-and-callbacks",
        R, [cmd_start(two_ends, {})],
        flat(status("start", "completed"), eq("start", "/state/currentNodeId", "error-end"),
             visits("start", ["start", "a", "error-end"]), eq("start", "/state/history/1/completed", True),
             eq("start", "/state/history/2/edgeId", None), eq("start", "/state/history/2/branchId", "root"),
             eq("start", "/callbacks", [
                 {"listener": "audit", "callback": "workflowStarted", "status": "running"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "start"},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "e1"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "a"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "error-end"},
                 {"listener": "audit", "callback": "workflowCompleted", "status": "completed"}])),
        description="TRANSITION enters the target directly: no edge is followed or fabricated in history.",
        host={"executors": {"fail": script(FAIL)}, "recovery": script(resolution("transition", "error-end")),
              "listeners": AUDIT},
        provenance=[src(E, "transitionToErrorNode"), src(E, "transitionToEndNodeCreatesHistoryAndFiresEvents")]))
    rec_wf = wf([start(), action("failing", "fail"), action("recovery", "recover"), end()],
                [edge("e1", "start", "failing"), edge("e2", "failing", "end"), edge("e3", "recovery", "end")])
    cs.append(case(
        "recovery.transition.to-action-executes-it-once",
        R, [cmd_start(rec_wf, {})],
        flat(status("start", "completed"), eq("start", "/state/context", {"recovered": True}),
             calls("start", 2), has("start", "/executorCalls/0", {"nodeId": "failing"}),
             has("start", "/executorCalls/1", {"actionType": "recover", "nodeId": "recovery"}),
             visits("start", ["start", "failing", "recovery", "end"]), eq("start", "/state/history/2/edgeId", None),
             eq("start", "/state/history/3/edgeId", "e3")),
        host={"executors": {"fail": script(FAIL), "recover": script(result("completed", {"recovered": True}))},
              "recovery": script(resolution("transition", "recovery"))},
        provenance=[src(E, "transitionToActionNodeExecutesAction"), src(E, "transitionToActionNodeCreatesHistoryEntry")]))
    chain = wf([start(), action("failing", "fail"), action("recovery", "recover"), action("cleanup", "cleanup"), end()],
               [edge("e1", "start", "failing"), edge("e2", "failing", "end"), edge("e3", "recovery", "cleanup"),
                edge("e4", "cleanup", "end")])
    cs.append(case(
        "recovery.transition.multi-step-chain-follows-target-successors",
        R, [cmd_start(chain, {})],
        flat(status("start", "completed"), eq("start", "/state/currentNodeId", "end"),
             eq("start", "/state/context", {"recovered": True, "cleaned": True}), calls("start", 3),
             visits("start", ["start", "failing", "recovery", "cleanup", "end"]),
             eq("start", "/state/history/4/edgeId", "e4")),
        host={"executors": {"fail": script(FAIL), "recover": script(result("completed", {"recovered": True})),
                            "cleanup": script(result("completed", {"cleaned": True}))},
              "recovery": script(resolution("transition", "recovery"))},
        provenance=[src(E, "transitionToMultiStepRecoveryChainRunsEntireChain")]))
    cs.append(case(
        "recovery.transition.unknown-target-fails",
        R, [cmd_start(simple(), {})],
        flat(status("start", "failed"), length("start", "/recoveryCalls", 1),
             has("start", "/callbacks/4/error", {"category": "workflow-error", "phase": "error-handler", "nodeId": "action"})),
        host={"executors": {"test": script(FAIL)}, "recovery": script(resolution("transition", "nonexistent")),
              "listeners": AUDIT},
        provenance=[src(E, "transitionToInvalidNodeFailsWorkflow")]))
    cs.append(case(
        "recovery.transition.start-target-fails",
        R, [cmd_start(simple(), {})],
        flat(status("start", "failed"), length("start", "/recoveryCalls", 1), rcall("start", 0, response="startTarget"),
             has("start", "/callbacks/4/error", {"category": "workflow-error", "phase": "error-handler", "nodeId": "action"})),
        host={"executors": {"test": script(FAIL)}, "recovery": script(malformed("startTarget")), "listeners": AUDIT},
        provenance=[src(E, "transitionToStartNodeFailsWorkflow")]))
    cs.append(case(
        "recovery.handler-throw-fails-workflow",
        R, [cmd_start(simple(), {})],
        flat(status("start", "failed"), length("start", "/recoveryCalls", 1), rcall("start", 0, response="throw"),
             has("start", "/callbacks/4/error", {"category": "workflow-error", "phase": "error-handler", "nodeId": "action"})),
        host={"executors": {"test": script(FAIL)}, "recovery": script(throw("handler exploded")), "listeners": AUDIT},
        provenance=[src(E, "errorHandlerExceptionFailsWorkflow")]))
    cs.append(case(
        "recovery.edge-condition-failure-reports-expression",
        R, [cmd_start(edge_wf("e1", "1 +"), {})],
        flat(status("start", "failed"),
             eq("start", "/recoveryCalls", [{"phase": "edge-condition", "nodeId": "start", "edgeId": "e1",
                                             "expression": "1 +", "field": None, "handlerNodeId": "start",
                                             "resultStatus": None, "hasCause": True, "causeCategory": "engine",
                                             "suppressedCount": 0, "response": "fail"}])),
        host={"recovery": script(resolution("fail"))},
        provenance=[src(E, "conditionEvaluationFailureReportsFailingExpression")]))
    # ---------------------------------------------------------------- every WorkflowError.Phase
    phases = {
        "input-resolution": (action_wf({"amount": "1 +"}, []), {"executors": {"test": script(result("completed", {}), expectedUnused=1)}},
                             dict(nodeId="action", field="amount", expression="1 +"), "engine", None),
        "output-validation": (action_wf({}, [inp("receipt")]), {"executors": {"test": script(result("completed", {}))}},
                              dict(nodeId="action", field="receipt"), None, None),
        "edge-condition": (edge_wf("bad-edge", "1 +"), {}, dict(nodeId="start", edgeId="bad-edge", expression="1 +"),
                           "engine", None),
        "output-mapping": (mapping_wf(), {}, dict(nodeId="event", field="amount", expression="event.amount + 1"),
                           "engine", {"amount": "bad"}),
        "execution": (action_wf({}, []), {"executors": {"test": script(throw("host unavailable"))}},
                      dict(nodeId="action"), "scripted", None),
        "executor-lookup": (action_wf({}, []), {"provider": {"test": script(throw("host unavailable"))}},
                            dict(nodeId="action"), "scripted", None),
        "edge-selection": (edge_wf("bad-edge", "false"), {}, dict(nodeId="start"), None, None),
        "result-validation": (action_wf({}, []), {"executors": {"test": script(malformed("nullResult"))}},
                              dict(nodeId="action", field="result"), None, None),
        "error-handler": (action_wf({}, []), {"executors": {"test": script(throw("host unavailable"))}},
                          dict(nodeId="action"), "scripted", None),
    }
    for phase, (workflow, host, identity, causeCategory, event) in phases.items():
        program = [cmd_start(workflow, {})]
        at = "start"
        if event is not None:
            program.append(cmd_complete("deliver", "event", output=event))
            at = "deliver"
        upper = phase.upper().replace("-", "_")
        ident = dict(identity)
        recov = dict(phase=phase if phase != "error-handler" else "execution", handlerNodeId=identity["nodeId"],
                     hasCause=causeCategory is not None, suppressedCount=0,
                     response="fail" if phase != "error-handler" else "throw")
        for key in ("edgeId", "expression", "field"):
            recov[key] = ident.get(key)
        recov["nodeId"] = ident["nodeId"]
        if causeCategory:
            recov["causeCategory"] = causeCategory
        if causeCategory == "scripted":
            recov["causeMessage"] = "host unavailable"
        idx = 0 if event is not None else 2 if phase.startswith("edge") else 4
        assertions = flat(
            status(at, "failed"), length(at, "/recoveryCalls", 1), rcall(at, 0, **recov),
            length(at, "/callbacks", idx + 1),
            has(at, f"/callbacks/{idx}", {"listener": "audit", "callback": "workflowFailed", "status": "failed"}),
            has(at, f"/callbacks/{idx}/error", dict(category="workflow-error", phase=phase, **ident)))
        cs.append(case(
            f"recovery.phase.{phase}",
            R, program, assertions,
            description=f"A {upper} WorkflowError reaches the handler and the failure listener with the same identity.",
            host=dict(host, recovery=script(resolution("fail")) if phase != "error-handler"
                      else script(throw("handler offline")), listeners=AUDIT),
            provenance=[src(SE, "structuredCallbackAndFailureListenerRetainIdentityAndCause")]))
    cs += more_cases()
    return cs


def more_cases():
    return []


def more_cases():
    cs = []
    PAY = {"executors": {"test": script(throw("payment unavailable"))}}
    malformed_rows = {
        "null-resolution": malformed("nullResolution"), "null-action": malformed("nullAction"),
        "missing-target": malformed("missingTarget"), "blank-target": resolution("transition", " "),
        "unknown-target": resolution("transition", "unknown"), "fail-with-target": resolution("fail", "end"),
        "retry-with-target": malformed("unexpectedTarget"), "throw": throw("handler offline"),
    }
    for name, response in malformed_rows.items():
        cs.append(case(
            f"recovery.malformed-handler.{name}-fails-with-original-diagnostic",
            R, [cmd_start(simple(), {})],
            flat(status("start", "failed"),
                 length("start", "/recoveryCalls", 1),
                 rcall("start", 0, phase="execution", nodeId="action", causeCategory="scripted",
                       causeMessage="payment unavailable", suppressedCount=0),
                 length("start", "/callbacks", 5),
                 has("start", "/callbacks/4/error", {"category": "workflow-error", "phase": "error-handler",
                                                     "nodeId": "action"}),
                 calls("start", 1)),
            description="An invalid or throwing recovery decision becomes one ERROR_HANDLER failure that retains the original diagnostic; the handler is not invoked recursively.",
            host=dict(PAY, recovery=script(response), listeners=AUDIT),
            provenance=[src(SE, "malformedHandlerResponsesFailWithOriginalDiagnostic")]))
    for path, (workflow, event, token) in {
            "edge-condition": (edge_wf("bad", "1 +"), None, "bad"),
            "edge-selection": (edge_wf("bad", "false"), None, "No matching outgoing edge"),
            "output-mapping": (mapping_wf(se="se", ee="ee"), {"amount": "bad"}, "amount")}.items():
        program = [cmd_start(workflow, {})]
        at = "start"
        if event:
            program.append(cmd_complete("deliver", "event", output=event))
            at = "deliver"
        cs.append(case(
            f"recovery.malformed-handler.null-resolution-on-{path}",
            R, program,
            flat(status(at, "failed"), length(at, "/recoveryCalls", 1), rcall(at, 0, phase=path, response="nullResolution"),
                 has(at, f"/callbacks/{0 if event else 2}/error", dict(
                     {"category": "workflow-error", "phase": "error-handler"},
                     **({"nodeId": "event", "field": "amount", "expression": "event.amount + 1"} if event else
                        {"nodeId": "start", "edgeId": "bad", "expression": "1 +"} if path == "edge-condition" else
                        {"nodeId": "start"})))),
            host={"recovery": script(malformed("nullResolution")), "listeners": AUDIT},
            provenance=[src(SE, "invalidRecoveryIsCheckedAcrossRoutingAndCompletionPaths")]))
    # ---------------------------------------------------------------- human-task input resolution on entry
    human_wf = wf([start(), human("sibling"), {"id": "human", "name": "Human", "type": "human-task",
                                               "config": {"inputs": {"amount": "1 +"}}, "position": POS},
                   human("repair"), end()],
                  [edge("start-sibling", "start", "sibling"), edge("start-human", "start", "human"),
                   edge("human-repair", "human", "repair"), edge("repair-end", "repair", "end"),
                   edge("sibling-end", "sibling", "end")])
    for rec, response, expected in [("fail", resolution("fail"), "failed"),
                                    ("retry", resolution("retry"), "failed"),
                                    ("transition", resolution("transition", "repair"), "waiting")]:
        program = [cmd_start(human_wf, {})]
        assertions = flat(status("start", expected),
                          rcall("start", 0, phase="input-resolution", nodeId="human", field="amount",
                                expression="1 +", handlerNodeId="human", resultStatus=None, causeCategory="engine"),
                          elem("start", "/state/activeBranches", {"branchId": "root.0", "nodeId": "sibling"}),
                          eq("start", "/state/history/1/nodeId", "sibling"),
                          eq("start", "/state/history/1/completed", False))
        if rec == "fail":
            assertions.append(length("start", "/recoveryCalls", 1))
        elif rec == "retry":
            assertions += [length("start", "/recoveryCalls", 99),
                           pattern("start", "/state/failureReason", "transition limit")]
        else:
            assertions += [length("start", "/recoveryCalls", 1)]
            program.append(cmd_info("repairInfo", "human-task", "repair"))
            assertions += [has("repairInfo", "/info", {"nodeId": "repair"}),
                           elem("start", "/state/history", {"nodeId": "repair", "branchId": "root.1", "edgeId": None,
                                                            "completed": False, "output": None, "title": "repair"})]
        cs.append(case(
            f"recovery.human-input.{rec}-on-entry-keeps-sibling-parked",
            R, program, assertions,
            description="Invalid human-task inputs are recoverable at entry; RETRY re-enters the node under the shared budget; the parked sibling is untouched.",
            host={"recovery": script(response, repeatLast=rec == "retry")},
            provenance=[src(SE, "invalidHumanInputsAreRecoverableOnEntryWithoutWakingSibling")]))
    # ---------------------------------------------------------------- FAILED external completion
    for outputKind, output in [("with-output", {"reason": "remote rejected"}), ("without-output", None)]:
        for rec in ["fail", "transition"]:
            at = "complete"
            assertions = flat(
                status("start", "waiting"), eq("start", "/recoveryCalls", []),
                eq(at, "/recoveryCalls", [{"phase": "execution", "nodeId": "action", "edgeId": None, "expression": None,
                                           "field": None, "handlerNodeId": "action", "resultStatus": "failed",
                                           "hasCause": False, "suppressedCount": 0, "response": rec}]),
                eq(at, "/state/context", {}))
            if rec == "transition":
                assertions += [status(at, "completed"), eq(at, "/state/currentNodeId", "end"),
                               eq(at, "/state/failureReason", None),
                               noelem(at, "/callbacks", {"callback": "workflowFailed"})]
            else:
                assertions += [status(at, "failed"), length(at, "/callbacks", 1),
                               has(at, "/callbacks/0/error", {"category": "workflow-error", "phase": "execution",
                                                             "nodeId": "action"})]
            cs.append(case(
                f"recovery.external-failed.{outputKind}-{rec}",
                R, [cmd_start(simple(), {}), cmd_complete("complete", "action", "failed", output)],
                assertions,
                description="A FAILED external completion reaches the handler once with the original result; failed output never merges.",
                host={"executors": {"test": script(result("pending"))}, "recovery": script(resolution(rec, "end") if rec == "transition" else resolution(rec)),
                      "listeners": AUDIT},
                provenance=[src(SE, "failedExternalCompletionPreservesRecoveryWhenOutputFormattingThrows")]))
    cs += async_output_cases()
    cs += budget_cases()
    return cs


def async_output_cases():
    cs = []
    invalid = result("completed", {"unrelated": "rejected"})
    workflow = wf([start(), action("action", "test", inputs={}, outputs=[out("answer", contextKey="savedAnswer")]),
                   human("sibling"), human("repair"), end()],
                  [edge("start-action", "start", "action"), edge("start-sibling", "start", "sibling"),
                   edge("action-repair", "action", "repair"), edge("repair-end", "repair", "end"),
                   edge("sibling-end", "sibling", "end")])
    rows = {  # mode: (executor responses, repeatLast, recovery script, status, executions in completion, recovery calls)
        "retry-pending": ([result("pending", {}), result("pending", {})], False, script(resolution("retry")), "waiting", 1, 1),
        "retry-success": ([result("pending", {}), result("completed", {"answer": "recovered"})], False,
                          script(resolution("retry")), "waiting", 1, 1),
        "transition": ([result("pending", {})], False, script(resolution("transition", "repair")), "waiting", 0, 1),
        "retry-exhausted": ([result("pending", {}), invalid], True, script(resolution("retry"), repeatLast=True),
                            "failed", 11, 12),
        "cycle": ([result("pending", {}), invalid], True, script(resolution("transition", "action"), repeatLast=True),
                  "failed", 100, 101),
        "throw": ([result("pending", {})], False, script(throw("handler exploded")), "failed", 0, 1),
    }
    for mode, (responses, repeat, recovery, st, execs, recs) in rows.items():
        program = [cmd_start(workflow, {}), cmd_complete("deliver", "action", output={"unrelated": "rejected"})]
        assertions = flat(
            status("start", "waiting"), status("deliver", st), calls("deliver", execs),
            length("deliver", "/recoveryCalls", recs),
            rcall("deliver", 0, phase="output-validation", nodeId="action", field="answer", handlerNodeId="action",
                  resultStatus="completed", hasCause=False),
            elem("deliver", "/state/activeBranches", {"branchId": "root.1", "nodeId": "sibling"}),
            eq("deliver", "/state/history/2/nodeId", "sibling"), eq("deliver", "/state/history/2/completed", False),
            eq("deliver", "/state/history/2/branchId", "root.1"))
        if st == "failed":
            reason = {"retry-exhausted": "retry limit", "cycle": "transition limit"}.get(mode)
            if mode != "throw":
                assertions.append(pattern("deliver", "/state/failureReason", reason))
            if mode == "throw":
                assertions.append(has("deliver", "/callbacks/0/error", {"category": "workflow-error",
                                                                     "phase": "error-handler", "nodeId": "action"}))
            assertions.append(eq("deliver", "/state/context", {}))
        else:
            assertions.append(eq("deliver", "/state/context", {"savedAnswer": "recovered"} if mode == "retry-success" else {}))
            program.append(cmd_info("sibling", "human-task", "sibling"))
            assertions.append(eq("sibling", "/info/nodeId", "sibling"))
            if mode == "retry-pending":
                program.append(cmd_info("action", "action", "action"))
                assertions += [eq("action", "/info/nodeId", "action"), length("deliver", "/state/history", 3),
                               eq("deliver", "/state/history/1/completed", False)]
            else:
                program.append(cmd_info("repair", "human-task", "repair"))
                assertions += [eq("repair", "/info/nodeId", "repair"), eq("deliver", "/state/history/1/completed", True),
                               eq("deliver", "/state/history/3/nodeId", "repair"),
                               eq("deliver", "/state/history/3/branchId", "root.0")]
        cs.append(case(
            f"recovery.external-output.{mode}-is-bounded-and-keeps-sibling-parked",
            R + ["parallel-v1"], program, assertions,
            description="Invalid COMPLETED output from an external completion uses the same bounded recovery as synchronous validation; nothing merges and the parked sibling is untouched.",
            host={"executors": {"test": script(*responses, repeatLast=repeat)}, "recovery": recovery,
                  **({"listeners": AUDIT} if mode == "throw" else {})},
            provenance=[src("AsyncActionNodeTest", "invalidAsyncOutputUsesBoundedRecoveryAndPreservesParkedSibling")]))
    return cs


def budget_cases():
    cs = []
    limit = "transition limit"
    # ---- recovery cycles
    for two in [False, True]:
        responses = ([resolution("transition", "b"), resolution("transition", "a")] * 50) if two else \
            [resolution("transition", "a")]
        cs.append(case(
            f"recovery.budget.{'two-action' if two else 'self'}-transition-cycle-exhausts-budget",
            R, [cmd_start(wf([start(), action("a", "fail"), action("b", "fail"), end()],
                             [edge("start-a", "start", "a"), edge("a-b", "a", "b"), edge("b-end", "b", "end")]), {})],
            flat(status("start", "failed"), pattern("start", "/state/failureReason", limit),
                 calls("start", 100), length("start", "/recoveryCalls", 100),
                 eq("start", "/state/history/100/nodeId", "b" if two else "a"), absent("start", "/state/history/101"),
                 noelem("start", "/state/history", {"branchId": "root.0"}),
                 rcall("start", 0, nodeId="a"), rcall("start", 1, nodeId="b" if two else "a"),
                 rcall("start", 2, nodeId="a"), rcall("start", 3, nodeId="b" if two else "a"),
                 rcall("start", 99, nodeId="b" if two else "a")),
            description="TRANSITION recovery cycles share the 100-unit driver budget: the first move plus 99 recovery entries.",
            host={"executors": {"fail": script(FAIL, repeatLast=True)},
                  "recovery": script(*responses, repeatLast=not two)},
            provenance=[src(E, "recoveryCyclesExhaustTransitionBudget")]))
    # ---- every recovery entry point uses the driver budget
    entry = {  # path: (executions, recovery calls, history length, first phase)
        "exception": (100, 100, 101, "execution"), "invalid-output": (100, 100, 101, "output-validation"),
        "async-transition": (100, 101, 102, "execution"), "async-retry": (100, 101, 101, "execution"),
        "merge-completed": (100, 101, 102, "output-mapping"), "merge-pending": (100, 101, 102, "output-mapping"),
        "edge-error": (99, 100, 100, "edge-condition"), "no-edge": (99, 100, 100, "edge-selection")}
    for path, (execs, recs, hist, phase) in entry.items():
        outs = [inp("required")] if path == "invalid-output" else []
        nodes = [start(), action("action", "test", inputs={}, outputs=outs), end()]
        edges = [edge("action-end", "action", "end")]
        if path.startswith("merge"):
            nodes.append(receive("event", "approved", match=[],
                                 outputs=[{"contextKey": "mapped", "expression": "event.amount + 1"}]))
            edges += [edge("start-event", "start", "event"), edge("event-action", "event", "action")]
        else:
            edges.append(edge("start-action", "start", "action", {"edge-error": "1 +", "no-edge": "false"}.get(path), 0))
        r = throw("execution failed") if path == "exception" else \
            result("completed", {}) if path == "invalid-output" else result("failed", {})
        program = [cmd_start(wf(nodes, edges), {})]
        at = "start"
        executors = [r]
        if path.startswith("async"):
            executors = [result("pending", {}), r]
            program.append(cmd_complete("deliver", "action", "failed", {}))
        if path.startswith("merge"):
            program.append(cmd_complete("deliver", "event", "pending" if path == "merge-pending" else "completed",
                                        {"amount": "not-a-number"}))
        if len(program) > 1:
            at = "deliver"
        recovery = [resolution("retry"), resolution("transition", "action")] if path == "async-retry" else \
            [resolution("transition", "action")]
        assertions = flat(status(at, "failed"), pattern(at, "/state/failureReason", limit), calls(at, execs),
                          length(at, "/recoveryCalls", recs), length(at, "/state/history", hist),
                          rcall(at, 0, phase=phase, response="retry" if path == "async-retry" else "transition"))
        if at == "deliver":
            assertions += [status("start", "waiting"), calls("start", 1 if path.startswith("async") else 0)]
        cs.append(case(
            f"recovery.budget.entry-point-{path}",
            R, program, assertions,
            description="Every recovery entry point (execution, validation, external delivery, external retry, mapping, edge errors) consumes the per-call driver budget.",
            host={"executors": {"test": script(*executors, repeatLast=True)}, "recovery": script(*recovery, repeatLast=True)},
            provenance=[src(E, "everyRecoveryEntryPointUsesTheDriverBudget")]))
    # ---- recovery entries and ordinary edges share one budget
    responses = [result("failed" if n <= 60 else "completed", {"done": n >= 120}) for n in range(1, 131)]
    cs.append(case(
        "recovery.budget.recovery-entries-and-edges-share-one-budget",
        R, [cmd_start(wf([start(), action("action", "test"), end()],
                         [edge("start-action", "start", "action"), edge("loop", "action", "action", "!context.done", 0),
                          edge("end", "action", "end", default=True)]), {})],
        flat(status("start", "failed"), pattern("start", "/state/failureReason", limit), calls("start", 100),
             length("start", "/recoveryCalls", 60), eq("start", "/state/context", {"done": False})),
        host={"executors": {"test": script(*responses, expectedUnused=30)},
              "recovery": script(resolution("transition", "action"), repeatLast=True)},
        provenance=[src(E, "recoveryAndOrdinaryEdgesShareOneBudget")]))
    # ---- fresh budget per external completion
    responses = [result("pending" if n % 60 == 0 else "failed", {}) for n in range(1, 121)]
    cs.append(case(
        "recovery.budget.each-external-completion-gets-a-fresh-budget",
        R, [cmd_start(simple(), {}), cmd_complete("second", "action", "failed", {}),
            cmd_complete("done", "action", "completed", {})],
        flat(status("start", "waiting"), calls("start", 60), length("start", "/recoveryCalls", 59),
             eq("start", "/state/history/60/completed", False), length("start", "/state/history", 61),
             status("second", "waiting"), calls("second", 60), length("second", "/recoveryCalls", 60),
             eq("second", "/state/history/120/completed", False), length("second", "/state/history", 121),
             status("done", "completed"), calls("done", 0)),
        host={"executors": {"test": script(*responses)},
              "recovery": script(resolution("transition", "action"), repeatLast=True)},
        provenance=[src(E, "eachExternalCompletionStartsAFreshRecoveryBudget")]))
    # ---- direct recovery targets park
    for kind in ["human-task", "wait", "receive-event", "action"]:
        executors = [FAIL] + ([result("pending", {})] if kind == "action" else [])
        cs.append(case(
            f"recovery.transition.direct-{kind}-target-parks",
            R, [cmd_start(wf([start(), action("action", "test"), target_node(kind), end()],
                             [edge("start-action", "start", "action"), edge("action-target", "action", "target"),
                              edge("target-end", "target", "end")]), {}),
                cmd_complete("complete", "target")],
            flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "target"),
                 branches("start", [("root", "target")]), visits("start", ["start", "action", "target"]),
                 eq("start", "/state/history/1/completed", True), eq("start", "/state/history/2/completed", False),
                 eq("start", "/state/history/2/edgeId", None), status("complete", "completed"),
                 eq("complete", "/state/history/3/edgeId", "target-end")),
            description="A TRANSITION target that blocks parks without fabricating a followed edge.",
            host={"executors": {"test": script(*executors)}, "recovery": script(resolution("transition", "target"))},
            provenance=[src(E, "directRecoveryTargetsParkUntilExternalCompletion")]))
    # ---- merge-error recovery chain
    for kind in ["human-task", "wait", "receive-event", "action", "end"]:
        nodes = [start(), receive("event", "approved", match=[],
                                  outputs=[{"contextKey": "mapped", "expression": "event.amount + 1"}]),
                 action("recovery", "test"), action("cleanup", "test"), target_node(kind)]
        edges = [edge("start-event", "start", "event"), edge("event-recovery", "event", "recovery"),
                 edge("recovery-cleanup", "recovery", "cleanup"), edge("cleanup-target", "cleanup", "target")]
        if kind != "end":
            nodes.append(end())
            edges.append(edge("target-end", "target", "end"))
        executors = [result("completed", {"recovery": True}), result("completed", {"cleanup": True})]
        if kind == "action":
            executors.append(result("pending", {"target": True}))
        program = [cmd_start(wf(nodes, edges), {}),
                   cmd_complete("deliver", "event", output={"amount": "not-a-number"})]
        context = {"recovery": True, "cleanup": True}
        if kind == "action":
            context["target"] = True
        assertions = flat(status("deliver", "completed" if kind == "end" else "waiting"),
                          eq("deliver", "/state/currentNodeId", "target"), eq("deliver", "/state/context", context),
                          visits("deliver", ["start", "event", "recovery", "cleanup", "target"]),
                          [eq("deliver", f"/state/history/{i}/branchId", "root") for i in range(5)],
                          eq("deliver", "/state/history/2/edgeId", None),
                          eq("deliver", "/state/history/4/edgeId", "cleanup-target"),
                          length("deliver", "/recoveryCalls", 1), rcall("deliver", 0, phase="output-mapping", nodeId="event"))
        if kind != "end":
            program.append(cmd_complete("complete", "target"))
            assertions += [eq("deliver", "/state/history/4/completed", False), status("complete", "completed")]
        cs.append(case(
            f"recovery.transition.mapping-error-chain-enters-{kind}-target",
            R, program, assertions,
            description="Output-mapping recovery TRANSITION runs a multi-step synchronous chain, then enters the final target.",
            host={"executors": {"test": script(*executors)}, "recovery": script(resolution("transition", "recovery"))},
            provenance=[src(E, "mergeErrorRecoveryRunsMultiStepChainThenEntersTarget")]))
    # ---- merge-error retry awaits another delivery
    for st in ["completed", "pending"]:
        workflow = wf([start(), receive("event", "approved", match=[],
                                        outputs=[{"contextKey": "mapped", "expression": "event.amount + 1"}]),
                       human("sibling"), end()],
                      [edge("start-event", "start", "event"), edge("start-sibling", "start", "sibling"),
                       edge("event-end", "event", "end"), edge("sibling-end", "sibling", "end")])
        cs.append(case(
            f"recovery.retry.mapping-error-{st}-awaits-another-delivery",
            R, [cmd_start(workflow, {"existing": True}), cmd_complete("retried", "event", st, {"amount": "not-a-number"}),
                cmd_complete("delivered", "event", output={"amount": 2}), cmd_complete("sibling", "sibling")],
            flat(status("retried", "waiting"), eq("retried", "/state/context", {"existing": True}),
                 visits("retried", ["start", "event", "sibling"]), eq("retried", "/state/history/1/completed", False),
                 branches("retried", [("root.0", "event"), ("root.1", "sibling")]),
                 length("retried", "/recoveryCalls", 1), rcall("retried", 0, phase="output-mapping", response="retry"),
                 status("delivered", "waiting"), eq("delivered", "/state/context", {"existing": True, "mapped": 3}),
                 eq("delivered", "/state/history/2/nodeId", "sibling"), eq("delivered", "/state/history/2/completed", False),
                 eq("delivered", "/recoveryCalls", []), status("sibling", "completed")),
            description="RETRY of an output-mapping error leaves the parked state untouched until another delivery; no partial merge.",
            host={"recovery": script(resolution("retry"))},
            provenance=[src(E, "mergeErrorRetryPreservesParkedStateUntilAnotherDelivery")]))
    # ---- latest edge error is retained when the budget runs out
    for condition, siblings, errors, failing in [("1 +", 99, 1, "a0"), ("false", 99, 1, "a0"), ("1 +", 98, 2, "a1"),
                                                ("false", 98, 2, "a1"), ("1 +", 2, 98, "a1"), ("false", 2, 98, "a1")]:
        nodes = [start(), end()]
        edges = []
        for i in range(siblings):
            nodes.append(action(f"a{i}", "test"))
            edges.append(edge(f"start-a{i}", "start", f"a{i}"))
            edges.append(edge(f"out-a{i}", f"a{i}", "end", condition if i < 2 else None, 0))
        slug = "edge-error" if condition == "1 +" else "no-matching-edge"
        cs.append(case(
            f"recovery.budget.latest-{slug}-retained-with-{siblings}-siblings",
            R, [cmd_start(wf(nodes, edges), {})],
            flat(status("start", "failed"), pattern("start", "/state/failureReason", "transition limit"),
                 calls("start", siblings), length("start", "/recoveryCalls", errors),
                 rcall("start", errors - 1, nodeId=failing,
                       phase="edge-condition" if condition == "1 +" else "edge-selection", response="retry")),
            description="Edge RETRYs queue behind runnable siblings and share the budget; the final failure carries the latest diagnostic; completed actions never re-run.",
            host={"executors": {"test": script(result("completed"), repeatLast=True)},
                  "recovery": script(resolution("retry"), repeatLast=True)},
            provenance=[src(SE, "budgetFailureRetainsLatestEdgeErrorWithRetriesBehindSiblings")]))
    return cs
