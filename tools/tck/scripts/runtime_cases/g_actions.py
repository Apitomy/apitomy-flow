from lib import *

A = "AsyncActionNodeTest"
E = "WorkflowEngineErrorTest"
SE = "WorkflowEngineStructuredErrorTest"
K = "WorkflowEngineContextKeyTest"
H = ["runtime-host-v1"]
HR = ["runtime-host-v1", "runtime-recovery-v1"]
AUDIT = [{"name": "audit"}]


def simple(actionType="test", wid="wf-1", **kw):
    """TestWorkflows.simpleActionWorkflow: start -e1-> action -e2-> end."""
    return wf([start(), action("action", actionType, **kw), end()],
              [edge("e1", "start", "action"), edge("e2", "action", "end")], wid)


def action_wf(inputs=None, outputs=None):
    """StructuredErrorTest.actionWorkflow."""
    return linear(start(), action("action", "test", inputs=inputs, outputs=outputs), end())


def required_wf():
    return linear(start(), action("action", "test", inputs={},
                                  outputs=[out("answer", contextKey="savedAnswer")]), end())


def failed_callback(at, index, **error):
    return [has(at, f"/callbacks/{index}", {"listener": "audit", "callback": "workflowFailed", "status": "failed"}),
            has(at, f"/callbacks/{index}/error", dict(category="workflow-error", **error))]


INVALID_OUTPUTS = {"omitted": {"unrelated": "must-not-merge"}, "null": {"answer": None},
                   "context-key": {"savedAnswer": "wrong-key"}}


def cases():
    cs = []
    cs.append(case(
        "actions.input.absent-object-reads-as-null",
        HR, [cmd_start(simple(inputs={"by": "context.review.by", "first": "context.items[0].id"}), {})],
        flat(status("start", "completed"), calls("start", 1), no_recovery("start"),
             eq("start", "/executorCalls/0/inputs", {"by": None, "first": None})),
        description="Action inputs reading a field of an absent object resolve to null instead of entering recovery.",
        host={"executors": {"test": script(result("completed", {}))}},
        provenance=["engine-java/src/main/java/io/apitomy/flow/engine/NodeValueResolver.java:30 (resolveInputs)"]))
    # ------------------------------------------------------------------ pending/async results
    cs.append(case(
        "actions.pending.parks-and-merges-partial-output",
        H, [cmd_start(simple("agent-call"), {})],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "action"),
             branches("start", [("root", "action")]), eq("start", "/state/context", {"correlationId": "req-42"}),
             visits("start", ["start", "action"]), eq("start", "/state/history/1/completed", False),
             eq("start", "/state/history/1/output", None), calls("start", 1)),
        host={"executors": {"agent-call": script(result("pending", {"correlationId": "req-42"}))}},
        provenance=[src(A, "pendingResultPausesAtActionNode"), src(A, "pendingResultMergesOutputIntoContext")]))
    cs.append(case(
        "actions.pending.empty-output-parks",
        H, [cmd_start(simple("agent"), {})],
        flat(status("start", "waiting"), eq("start", "/state/context", {}), eq("start", "/state/failureReason", None)),
        host={"executors": {"agent": script(result("pending", {}))}},
        provenance=[src(A, "pendingWithEmptyOutputDoesNotFail")]))
    cs.append(case(
        "actions.pending.external-completion-resumes-to-end",
        H, [cmd_start(simple("agent-call"), {}), cmd_complete("complete", None, output={"agentResult": "done"})],
        flat(status("complete", "completed"), eq("complete", "/state/currentNodeId", "end"),
             eq("complete", "/state/context", {"correlationId": "req-42", "agentResult": "done"}),
             visits("complete", ["start", "action", "end"]), eq("complete", "/state/history/1/output", {"agentResult": "done"}),
             calls("complete", 0)),
        description="External completion does not re-execute the parked action.",
        host={"executors": {"agent-call": script(result("pending", {"correlationId": "req-42"}))}},
        provenance=[src(A, "completeCurrentNodeResumesFromPendingAction")]))
    cs.append(case(
        "actions.pending.then-synchronous-action-chains",
        H, [cmd_start(linear(start(), action("a1", "async-step"), action("a2", "sync-step"), end()), {}),
            cmd_complete("complete", None, output={"step1": "done"})],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "a1"), calls("start", 1),
             status("complete", "completed"), eq("complete", "/state/currentNodeId", "end"),
             eq("complete", "/state/context", {"correlationId": "req-42", "step1": "done", "executed": "sync-step"}),
             calls("complete", 1), has("complete", "/executorCalls/0", {"actionType": "sync-step", "nodeId": "a2"})),
        host={"executors": {"async-step": script(result("pending", {"correlationId": "req-42"})),
                            "sync-step": script(result("completed", {"executed": "sync-step"}))}},
        provenance=[src(A, "pendingActionThenSyncActionChains")]))
    cs.append(case(
        "actions.pending.redelivered-pending-reparks-and-merges",
        H, [cmd_start(simple("agent-call"), {}), cmd_complete("partial", None, "pending", {"progress": "50%"})],
        flat(status("partial", "waiting"), eq("partial", "/state/currentNodeId", "action"),
             eq("partial", "/state/context", {"correlationId": "req-42", "progress": "50%"}),
             visits("partial", ["start", "action"]), eq("partial", "/state/history/1/completed", False),
             calls("partial", 0)),
        host={"executors": {"agent-call": script(result("pending", {"correlationId": "req-42"}))}},
        provenance=[src(A, "pendingResultDeliveredToCompleteCurrentNodeReparks")]))
    cs.append(case(
        "actions.pending.partial-output-then-declared-output-alias",
        H, [cmd_start(required_wf(), {}), cmd_complete("partial", "action", "pending", {"progress": 50}),
            cmd_complete("complete", "action", output={"answer": "done"})],
        flat(status("partial", "waiting"), eq("partial", "/state/context", {"progress": 50}),
             visits("partial", ["start", "action"]), eq("partial", "/state/history/1/completed", False),
             branches("partial", [("root", "action")]),
             status("complete", "completed"), eq("complete", "/state/context", {"progress": 50, "savedAnswer": "done"}),
             eq("complete", "/state/history/1/output", {"savedAnswer": "done"})),
        description="PENDING partial output is accepted unvalidated; COMPLETED output is validated and stored under the context key alias only.",
        host={"executors": {"test": script(result("pending", {}))}},
        provenance=[src(A, "partialPendingOutputRemainsAllowedAndValidCompletionUsesDeclaredNames")]))
    # ------------------------------------------------------------------ required ACTION output
    for name, output in INVALID_OUTPUTS.items():
        cs.append(case(
            f"actions.required-output.{name}.synchronous-result-fails",
            H, [cmd_start(required_wf(), {})],
            flat(status("start", "failed"), eq("start", "/state/context", {}), eq("start", "/state/history/1/completed", False),
                 eq("start", "/state/history/1/output", None), noelem("start", "/callbacks", {"callback": "nodeCompleted"}),
                 failed_callback("start", 4, phase="output-validation", nodeId="action", field="answer")),
            description="Missing required output is rejected before alias mapping; nothing merges.",
            host={"executors": {"test": script(result("completed", output))}, "listeners": AUDIT},
            provenance=[src(A, "asyncRequiredOutputUsesSameValidationAsSync")]))
        cs.append(case(
            f"actions.required-output.{name}.external-completion-fails-without-merging",
            H, [cmd_start(required_wf(), {"answer": "old", "savedAnswer": "old"}),
                cmd_complete("complete", "action", output=output)],
            flat(status("start", "waiting"),
                 status("complete", "failed"), eq("complete", "/state/context", {"answer": "old", "savedAnswer": "old"}),
                 visits("complete", ["start", "action"]), eq("complete", "/state/history/1/completed", False),
                 length("complete", "/callbacks", 1),
                 failed_callback("complete", 0, phase="output-validation", nodeId="action", field="answer")),
            description="Existing context does not satisfy required completion output; context/history are unchanged and nodeCompleted is not fired.",
            host={"executors": {"test": script(result("pending", {}))}, "listeners": AUDIT},
            provenance=[src(A, "asyncRequiredOutputUsesSameValidationAsSync")]))
    for mode in ["synchronous", "external-completion"]:
        program = [cmd_start(action_wf({}, [inp("receipt")]), {})]
        at = "start"
        responses = [result("completed", {})]
        if mode != "synchronous":
            program.append(cmd_complete("complete", "action", output={}))
            at = "complete"
            responses = [result("pending", {})]
        cs.append(case(
            f"actions.required-output.{mode}-diagnostic-reaches-handler-and-final-state",
            HR, program,
            flat(status(at, "failed"), length(at, "/recoveryCalls", 1),
                 rcall(at, 0, phase="output-validation", nodeId="action", field="receipt", handlerNodeId="action",
                       resultStatus="completed", hasCause=False, response="fail")),
            host={"executors": {"test": script(*responses)}, "recovery": script(resolution("fail"))},
            provenance=[src(SE, "missingRequiredOutputReachesLegacyHandlerAndFinalState")]))
    # ------------------------------------------------------------------ FAILED results
    cs.append(case(
        "actions.failed-result.external-default-handler-fails",
        H, [cmd_start(simple("agent-call"), {}), cmd_complete("complete", None, "failed", {"error": "boom"})],
        flat(status("complete", "failed"), eq("complete", "/state/context", {}), eq("complete", "/recoveryCalls", []),
             length("complete", "/callbacks", 1), failed_callback("complete", 0, phase="execution", nodeId="action")),
        host={"executors": {"agent-call": script(result("pending", {}))}, "listeners": AUDIT},
        provenance=[src(A, "failedResultFailsWorkflowWithDefaultHandler")]))
    cs.append(case(
        "actions.failed-result.external-transition-to-error-end",
        HR, [cmd_start(wf([start(inputs=[]), action("action", "agent-call"), end(), end("error-end")],
                          [edge("e1", "start", "action"), edge("e2", "action", "end", "true", 1),
                           edge("e3", "action", "error-end", default=True)]), {}),
             cmd_complete("complete", None, "failed", {})],
        flat(status("complete", "completed"), eq("complete", "/state/currentNodeId", "error-end"),
             visits("complete", ["start", "action", "error-end"]), eq("complete", "/state/history/2/edgeId", None),
             length("complete", "/recoveryCalls", 1),
             rcall("complete", 0, phase="execution", nodeId="action", resultStatus="failed", hasCause=False,
                   response="transition")),
        host={"executors": {"agent-call": script(result("pending", {}))},
              "recovery": script(resolution("transition", "error-end"))},
        provenance=[src(A, "failedResultRoutesToErrorNodeViaTransition")]))
    cs.append(case(
        "actions.failed-result.external-retry-redispatches-action",
        HR, [cmd_start(simple("agent-call"), {}), cmd_complete("complete", None, "failed", {})],
        flat(status("complete", "waiting"), eq("complete", "/state/currentNodeId", "action"), calls("complete", 1),
             has("complete", "/executorCalls/0", {"nodeId": "action", "response": "result"}),
             length("complete", "/recoveryCalls", 1), rcall("complete", 0, phase="execution", response="retry"),
             visits("complete", ["start", "action"]), eq("complete", "/state/history/1/completed", False)),
        description="RETRY of a FAILED external completion re-dispatches the action, which parks again.",
        host={"executors": {"agent-call": script(result("pending", {}), repeatLast=True)},
              "recovery": script(resolution("retry"))},
        provenance=[src(A, "failedResultWithRetryReDispatchesAction")]))
    # ------------------------------------------------------------------ retries
    cs.append(case(
        "actions.retry.throw-then-success-pins-invocations-and-inputs",
        HR, [cmd_start(linear(start(), action("charge", "charge", inputs={"amount": "context.amount"},
                                               outputs=[out("receipt")]), end()), {"amount": 42})],
        flat(status("start", "completed"), eq("start", "/state/context", {"amount": 42, "receipt": "r-1"}),
             eq("start", "/executorCalls", [
                 {"actionType": "charge", "nodeId": "charge", "inputs": {"amount": 42}, "response": "throw"},
                 {"actionType": "charge", "nodeId": "charge", "inputs": {"amount": 42}, "response": "result"}]),
             eq("start", "/recoveryCalls", [
                 {"phase": "execution", "nodeId": "charge", "edgeId": None, "expression": None, "field": None,
                  "handlerNodeId": "charge", "resultStatus": None, "hasCause": True, "causeCategory": "scripted",
                  "causeMessage": "temporary failure", "suppressedCount": 0, "response": "retry"}]),
             visits("start", ["start", "charge", "end"]), eq("start", "/state/history/1/output", {"receipt": "r-1"}),
             eq("start", "/state/history/1/input", {"amount": 42}),
             eq("start", "/callbacks", [
                 {"listener": "audit", "callback": "workflowStarted", "status": "running"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "start"},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "start-charge"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "charge"},
                 {"listener": "audit", "callback": "nodeCompleted", "status": "running", "nodeId": "charge",
                  "resultStatus": "completed", "output": {"receipt": "r-1"}},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "charge-end"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "end"},
                 {"listener": "audit", "callback": "workflowCompleted", "status": "completed"}])),
        description="A local RETRY re-executes the same activation: two invocations with identical resolved inputs, one history visit, one nodeEntered/nodeCompleted.",
        host={"executors": {"charge": script(throw("temporary failure"),
                                             result("completed", {"receipt": "r-1"}))},
              "recovery": script(resolution("retry")), "listeners": AUDIT},
        provenance=[src(E, "retryReExecutesNode")]))
    cs.append(case(
        "actions.retry.two-failures-then-success",
        HR, [cmd_start(simple(), {})],
        flat(status("start", "completed"), calls("start", 3), length("start", "/recoveryCalls", 2),
             rcall("start", 0, phase="execution", resultStatus="failed", hasCause=False, response="retry"),
             rcall("start", 1, phase="execution", resultStatus="failed", hasCause=False, response="retry"),
             eq("start", "/state/context", {"done": True}), visits("start", ["start", "action", "end"])),
        host={"executors": {"test": script(result("failed", {}), result("failed", {}),
                                           result("completed", {"done": True}))},
              "recovery": script(resolution("retry"), repeatLast=True)},
        provenance=[src(E, "retryReExecutesNode")]))
    for kind, response in [("failed-result", result("failed", {})), ("exception", throw("always fails"))]:
        cs.append(case(
            f"actions.retry.eleventh-{kind}-exceeds-local-retry-limit",
            HR, [cmd_start(simple(), {})],
            flat(status("start", "failed"), pattern("start", "/state/failureReason", "retry limit"),
                 calls("start", 11), length("start", "/recoveryCalls", 11),
                 rcall("start", 10, phase="execution", nodeId="action", response="retry"),
                 visits("start", ["start", "action"]), eq("start", "/state/history/1/completed", False)),
            description="1 initial execution plus 10 retries; the 11th RETRY decision fails the workflow.",
            host={"executors": {"test": script(response, repeatLast=True)},
                  "recovery": script(resolution("retry"), repeatLast=True)},
            provenance=[src(E, "retryLimitExceededOnFailedResult" if kind == "failed-result"
                            else "retryLimitExceededOnException")]))
    cs.append(case(
        "actions.retry.tenth-retry-may-still-succeed",
        HR, [cmd_start(simple(), {})],
        flat(status("start", "completed"), calls("start", 11), length("start", "/recoveryCalls", 10),
             eq("start", "/state/context", {"done": True})),
        description="Exact local retry boundary: ten retries are allowed.",
        host={"executors": {"test": script(*([result("failed", {})] * 10), result("completed", {"done": True}))},
              "recovery": script(resolution("retry"), repeatLast=True)},
        provenance=[src(E, "retryLimitExceededOnFailedResult")]))
    for condition, phase in [("1 +", "edge-condition"), ("false", "edge-selection")]:
        slug = "edge-error" if condition == "1 +" else "no-matching-edge"
        extra = {"edgeId": "action-end", "expression": "1 +"} if condition == "1 +" else {"edgeId": None}
        cs.append(case(
            f"actions.retry.routing-retry-{slug}-never-re-executes-completed-action",
            HR, [cmd_start(wf([start(), action("action", "test"), end()],
                              [edge("start-action", "start", "action"),
                               edge("action-end", "action", "end", condition, 0)]), {})],
            flat(status("start", "failed"), pattern("start", "/state/failureReason", "transition limit"),
                 calls("start", 1), length("start", "/recoveryCalls", 99),
                 rcall("start", 0, phase=phase, nodeId="action", handlerNodeId="action", response="retry", **extra),
                 rcall("start", 98, phase=phase, nodeId="action", response="retry"),
                 visits("start", ["start", "action"]), eq("start", "/state/history/0/completed", True),
                 eq("start", "/state/history/1/completed", True), eq("start", "/state/context", {"executed": True})),
            description="Edge-only RETRY consumes the shared driver budget (initial move + 99 failed selections) without dispatching the completed action again.",
            host={"executors": {"test": script(result("completed", {"executed": True}))},
                  "recovery": script(resolution("retry"), repeatLast=True)},
            provenance=[src(E, "edgeOnlyRetryExhaustsTransitionBudget")]))
    # ------------------------------------------------------------------ inputs
    cs.append(case(
        "actions.inputs.missing-context-value-resolves-to-null",
        H, [cmd_start(action_wf({"optional": "context.missing"}, []), {})],
        flat(status("start", "completed"), eq("start", "/executorCalls/0/inputs", {"optional": None})),
        host={"executors": {"test": script(result("completed", {}))}},
        provenance=[src(SE, "legitimateNullInputIsNotAnExpressionFailure")]))
    cs.append(case(
        "actions.inputs.resolution-failure-precedes-executor-lookup",
        H, [cmd_start(action_wf({"amount": "1 +"}, []), {})],
        flat(status("start", "failed"), calls("start", 0), length("start", "/callbacks", 5),
             failed_callback("start", 4, phase="input-resolution", nodeId="action", field="amount", expression="1 +")),
        description="An unresolvable input fails before executor lookup; the executor is never invoked.",
        host={"executors": {"test": script(result("completed", {}), expectedUnused=1)}, "listeners": AUDIT},
        provenance=[src(SE, "invalidInputFailsBeforeExecutorSideEffects")]))
    cs.append(case(
        "actions.inputs.unsupported-syntax-is-a-resolution-failure",
        H, [cmd_start(action_wf({"name": "context.name.toUpperCase()"}, []), {"name": "n"})],
        flat(status("start", "failed"), calls("start", 0), length("start", "/callbacks", 5),
             failed_callback("start", 4, phase="input-resolution", nodeId="action", field="name",
                             expression="context.name.toUpperCase()")),
        description="An input expression outside the expression subset fails input resolution.",
        host={"executors": {"test": script(result("completed", {}), expectedUnused=1)}, "listeners": AUDIT}))
    cs.append(case(
        "actions.inputs.resolution-failure-precedes-provider-lookup",
        H, [cmd_start(action_wf({"amount": "1 +"}, []), {})],
        flat(status("start", "failed"), calls("start", 0)),
        description="A provider script that would throw is never consulted when input resolution fails first.",
        host={"provider": {"test": script(throw("registry offline"), expectedUnused=1)}},
        provenance=[src(SE, "invalidInputFailsBeforeExecutorSideEffects")]))
    for rec, st, n in [("retry", "failed", 11), ("transition", "completed", 1)]:
        cs.append(case(
            f"actions.inputs.{rec}-recovery-never-executes-invalid-inputs",
            HR, [cmd_start(action_wf({"amount": "1 +"}, []), {})],
            flat(status("start", st), calls("start", 0), length("start", "/recoveryCalls", n),
                 rcall("start", 0, phase="input-resolution", nodeId="action", field="amount", expression="1 +",
                       hasCause=True, causeCategory="engine")) +
            ([pattern("start", "/state/failureReason", "retry limit")] if rec == "retry" else
             [eq("start", "/state/currentNodeId", "end")]),
            host={"executors": {"test": script(result("completed", {}), expectedUnused=1)},
                  "recovery": script(resolution("retry"), repeatLast=True) if rec == "retry"
                  else script(resolution("transition", "end"))},
            provenance=[src(SE, "actionInputRecoveryIsBoundedAndNeverExecutesInvalidInputs")]))
    # ------------------------------------------------------------------ host extension failures
    ext = {
        "null-result": ({"executors": {"test": script(malformed("nullResult"))}}, "result-validation", False, "result"),
        "null-status": ({"executors": {"test": script(malformed("nullStatus"))}}, "result-validation", False, "status"),
        "provider-throw": ({"provider": {"test": script(throw("registry offline"))}}, "executor-lookup", True, None),
        "missing-executor": ({"provider": {"test": script({"kind": "missing"})}}, "executor-lookup", True, None),
        "executor-throw": ({"executors": {"test": script(throw("service offline"))}}, "execution", True, None),
        "non-string-output-key": ({"executors": {"test": script(malformed("nonStringOutputKey"))}},
                                  "result-validation", False, "output"),
    }
    for name, (host, phase, cause, field) in ext.items():
        host = dict(host, recovery=script(resolution("transition", "end")))
        cs.append(case(
            f"actions.extension.{name}-is-recoverable",
            HR, [cmd_start(simple(), {})],
            flat(status("start", "completed"), eq("start", "/state/currentNodeId", "end"),
                 eq("start", "/state/context", {}), length("start", "/recoveryCalls", 1),
                 rcall("start", 0, phase=phase, nodeId="action", handlerNodeId="action", hasCause=cause, field=field,
                       edgeId=None, expression=None, suppressedCount=0, response="transition"),
                 eq("start", "/state/history/1/output", None)),
            description="Malformed host extension behavior becomes a recoverable structured failure; no output leaks.",
            host=host,
            provenance=[src(SE, "invalidExtensionsBecomeRecoverableFailures")] if name != "non-string-output-key"
            else [src(SE, "malformedOutputKeysCannotLeakOrEscapeRecovery")]))
    cs.append(case(
        "actions.extension.non-string-output-key-fails-result-validation",
        H, [cmd_start(simple(), {})],
        flat(status("start", "failed"), eq("start", "/state/context", {}),
             failed_callback("start", 4, phase="result-validation", nodeId="action", field="output")),
        host={"executors": {"test": script(malformed("nonStringOutputKey"))}, "listeners": AUDIT},
        provenance=[src(SE, "malformedOutputKeysCannotLeakOrEscapeRecovery")]))
    # ------------------------------------------------------------------ context keys
    def keyed(contextKey=None):
        return linear(start(), action("action", "process", inputs={},
                                      outputs=[out("result", contextKey=contextKey)]), end(), wid="wf")
    cs.append(case(
        "actions.context-key.alias-replaces-declared-name",
        H, [cmd_start(keyed("orderResult"), {})],
        flat(status("start", "completed"), eq("start", "/state/context", {"orderResult": "42"}),
             eq("start", "/state/history/1/output", {"orderResult": "42"})),
        host={"executors": {"process": script(result("completed", {"result": "42"}))}},
        provenance=[src(K, "actionNodeSuccessMergesOutputUnderContextKeyOverride")]))
    cs.append(case(
        "actions.context-key.declared-name-without-alias",
        H, [cmd_start(keyed(), {})],
        flat(status("start", "completed"), eq("start", "/state/context", {"result": "42"})),
        host={"executors": {"process": script(result("completed", {"result": "42"}))}},
        provenance=[src(K, "actionNodeWithoutContextKeyMergesUnderDeclaredName")]))
    cs.append(case(
        "actions.context-key.same-type-actions-do-not-shadow",
        H, [cmd_start(linear(start(),
                             action("first", "process", inputs={}, outputs=[out("result", contextKey="firstResult")]),
                             action("second", "process", inputs={}, outputs=[out("result", contextKey="secondResult")]),
                             end(), wid="wf"), {})],
        flat(status("start", "completed"), eq("start", "/state/context", {"firstResult": "first", "secondResult": "second"}),
             has("start", "/executorCalls/0", {"nodeId": "first"}), has("start", "/executorCalls/1", {"nodeId": "second"})),
        host={"executors": {"process": script(result("completed", {"result": "first"}),
                                              result("completed", {"result": "second"}))}},
        provenance=[src(K, "twoActionsOfSameTypeDoNotShadowEachOtherWithDistinctContextKeys")]))
    cs.append(case(
        "actions.context-key.human-task-alias-replaces-declared-name",
        ["routing-pending-v1"],
        [cmd_start(linear(start(), human("task", description="Approve", inputs={},
                                         outputs=[out("approved", "boolean", contextKey="managerApproved")]),
                          end(), wid="wf"), {}),
         cmd_complete("complete", None, output={"approved": True})],
        flat(status("complete", "completed"), eq("complete", "/state/context", {"managerApproved": True}),
             eq("complete", "/state/history/1/output", {"managerApproved": True})),
        provenance=[src(K, "humanTaskCompletionMergesOutputUnderContextKeyOverride")]))
    return cs
