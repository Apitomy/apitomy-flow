from lib import *

S = "WorkflowEngineStartTest"
C = "WorkflowEngineCompleteTest"


def human_wf():
    # TestWorkflows.simpleHumanTaskWorkflow
    return wf([start(), human("task"), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")], "wf-2")


def echo(actionType):
    return script(result("completed", {"executed": actionType}))


def cases():
    cs = []
    cs.append(case(
        "lifecycle.start.human-task-parks-with-caller-instance-id",
        ["routing-pending-v1"],
        [cmd_start(human_wf(), {}, instanceId="my-custom-id")],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "task"),
             branches("start", [("root", "task")]), eq("start", "/state/context", {}),
             visits("start", ["start", "task"]),
             eq("start", "/state/history/0/edgeId", None), eq("start", "/state/history/0/completed", True),
             eq("start", "/state/history/1/edgeId", "e1"), eq("start", "/state/history/1/completed", False)),
        description="Start parks at the first human task; the task visit records the followed edge.",
        provenance=[src(S, "startSimpleWorkflowReachesHumanTask"), src(S, "startWorkflowWithCallerProvidedId"),
                    src(S, "historyRecordsEdgeInfo")],
        variants=[variant(RUNTIME, "runtime-instance-identity",
                          [eq("start", "/state/instanceId", "my-custom-id"),
                           eq("start", "/state/workflowId", "wf-2")])]))
    cs.append(case(
        "lifecycle.start.chains-synchronous-actions-to-end",
        ["runtime-host-v1"],
        [cmd_start(wf([start(), action("a1", "step1"), action("a2", "step2"), end()],
                      [edge("e1", "start", "a1"), edge("e2", "a1", "a2"), edge("e3", "a2", "end")]), {})],
        flat(status("start", "completed"), eq("start", "/state/currentNodeId", "end"),
             eq("start", "/state/activeBranches", []), eq("start", "/state/context", {"executed": "step2"}),
             visits("start", ["start", "a1", "a2", "end"]),
             eq("start", "/state/history/1/output", {"executed": "step1"}),
             eq("start", "/state/history/2/output", {"executed": "step2"}),
             calls("start", 2), has("start", "/executorCalls/0", {"actionType": "step1", "nodeId": "a1", "inputs": {}}),
             has("start", "/executorCalls/1", {"actionType": "step2", "nodeId": "a2", "inputs": {}})),
        host={"executors": {"step1": echo("step1"), "step2": echo("step2")}},
        provenance=[src(S, "startWorkflowChainsActionNodes")]))
    for branch in ["left", "right"]:
        cs.append(case(
            f"lifecycle.start.conditional-edge-selects-{branch}",
            ["runtime-host-v1"],
            [cmd_start(wf([start(inputs=[inp("branch")]), action("left", "left"), action("right", "right"), end()],
                          [edge("e1", "start", "left", "context.branch == 'left'", 1),
                           edge("e2", "start", "right", default=True),
                           edge("e3", "left", "end"), edge("e4", "right", "end")]), {"branch": branch})],
            flat(status("start", "completed"), eq("start", "/state/context", {"branch": branch, "executed": branch}),
                 visits("start", ["start", branch, "end"]),
                 eq("start", "/state/history/1/edgeId", "e1" if branch == "left" else "e2"),
                 calls("start", 1), has("start", "/executorCalls/0", {"nodeId": branch})),
            host={"executors": {branch: echo(branch)}},
            provenance=[src(S, "startWorkflowWithConditionalEdges")]))
    cs.append(case(
        "lifecycle.start.invalid-definition-is-rejected",
        ["runtime-host-v1"],
        [cmd_start(wf([action("orphan", "test")], []), {})],
        flat(has("start", "/error", {"category": "validation"}), absent("start", "/state"),
             calls("start", 0), eq("start", "/callbacks", []),
             elem("start", "/problems", {"code": "NO_START_NODE", "severity": "error", "nodeId": None,
                                         "edgeId": None, "field": None})),
        host={"listeners": [{"name": "audit"}]},
        provenance=[src(S, "startWorkflowValidatesDefinition")]))
    cs.append(case(
        "lifecycle.start.missing-required-input-is-rejected",
        ["runtime-host-v1"],
        [cmd_start(wf([start(inputs=[inp("required")]), end()], [edge("e1", "start", "end")]), {})],
        flat(has("start", "/error", {"category": "invalid-argument"}), absent("start", "/state"),
             eq("start", "/callbacks", [])),
        host={"listeners": [{"name": "audit"}]},
        provenance=[src(S, "startWorkflowValidatesRequiredInputs")]))
    cs.append(case(
        "lifecycle.start.optional-input-default-is-not-applied",
        ["routing-pending-v1"],
        [cmd_start(wf([start(inputs=[dict(inp("region", required=False), defaultValue="eu")]), human("task"), end()],
                      [edge("e1", "start", "task"), edge("e2", "task", "end")]), {})],
        flat(status("start", "waiting"), branches("start", [("root", "task")])),
        description="Runtimes validate required start inputs but never apply defaults; the browser applies them.",
        provenance=[src(S, "startWorkflowValidatesRequiredInputs")],
        variants=[variant(RUNTIME, "browser-start-input-defaults", [eq("start", "/state/context", {})]),
                  variant(BROWSER, "browser-start-input-defaults",
                          [eq("start", "/state/context", {"region": "eu"})])]))
    cs.append(case(
        "lifecycle.callbacks.start-to-end-order-and-snapshot-status",
        ["runtime-host-v1"],
        [cmd_start(wf([start(), action("action", "test"), end()],
                      [edge("e1", "start", "action"), edge("e2", "action", "end")], "wf-1"), {})],
        [status("start", "completed"),
         eq("start", "/callbacks", [
             {"listener": "audit", "callback": "workflowStarted", "status": "running"},
             {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "start"},
             {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "e1"},
             {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "action"},
             {"listener": "audit", "callback": "nodeCompleted", "status": "running", "nodeId": "action",
              "resultStatus": "completed", "output": {"executed": "test"}},
             {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "e2"},
             {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "end"},
             {"listener": "audit", "callback": "workflowCompleted", "status": "completed"}])],
        description="Exact callback order; each callback observes the instance status at dispatch time.",
        host={"executors": {"test": echo("test")}, "listeners": [{"name": "audit"}]},
        provenance=[src(S, "startWorkflowFiresEvents")]))
    cs.append(case(
        "lifecycle.callbacks.throwing-listener-does-not-stop-later-listeners",
        ["runtime-host-v1"],
        [cmd_start(wf([start(), action("action", "test"), end()],
                      [edge("e1", "start", "action"), edge("e2", "action", "end")]))],
        flat(status("start", "completed"), eq("start", "/state/failureReason", None),
             eq("start", "/callbacks", [
                 {"listener": "first", "callback": "workflowStarted", "status": "running"},
                 {"listener": "second", "callback": "workflowStarted", "status": "running"},
                 {"listener": "first", "callback": "nodeEntered", "status": "running", "nodeId": "start", "threw": True},
                 {"listener": "second", "callback": "nodeEntered", "status": "running", "nodeId": "start"},
                 {"listener": "first", "callback": "edgeFollowed", "status": "running", "edgeId": "e1"},
                 {"listener": "second", "callback": "edgeFollowed", "status": "running", "edgeId": "e1"},
                 {"listener": "first", "callback": "nodeEntered", "status": "running", "nodeId": "action", "threw": True},
                 {"listener": "second", "callback": "nodeEntered", "status": "running", "nodeId": "action"},
                 {"listener": "first", "callback": "nodeCompleted", "status": "running", "nodeId": "action",
                  "resultStatus": "completed", "output": {}},
                 {"listener": "second", "callback": "nodeCompleted", "status": "running", "nodeId": "action",
                  "resultStatus": "completed", "output": {}},
                 {"listener": "first", "callback": "edgeFollowed", "status": "running", "edgeId": "e2"},
                 {"listener": "second", "callback": "edgeFollowed", "status": "running", "edgeId": "e2"},
                 {"listener": "first", "callback": "nodeEntered", "status": "running", "nodeId": "end", "threw": True},
                 {"listener": "second", "callback": "nodeEntered", "status": "running", "nodeId": "end"},
                 {"listener": "first", "callback": "workflowCompleted", "status": "completed"},
                 {"listener": "second", "callback": "workflowCompleted", "status": "completed"}])),
        description="A listener throwing on every nodeEntered neither suppresses the next listener nor stops execution.",
        host={"executors": {"test": script(result("completed", {}))},
              "listeners": [{"name": "first", "throwOn": "nodeEntered"}, {"name": "second"}]},
        provenance=[src("WorkflowEngineStructuredErrorTest", "throwingListenersDoNotStopLaterListenersOrExecution")]))
    cs.append(case(
        "lifecycle.start.self-loop-exhausts-transition-limit",
        ["runtime-host-v1"],
        [cmd_start(wf([start(), action("a", "loop"), end()],
                      [edge("e1", "start", "a"), edge("e2", "a", "a", "context.again", 0),
                       edge("e3", "a", "end", default=True)]), {})],
        flat(status("start", "failed"), pattern("start", "/state/failureReason", "transition limit"),
             calls("start", 100), length("start", "/state/history", 101),
             eq("start", "/state/history/100/nodeId", "a"), branches("start", [("root", "a")])),
        host={"executors": {"loop": script(result("completed", {"again": True}), repeatLast=True)}},
        provenance=[src(S, "safetyLimitPreventsInfiniteLoops")]))
    # ---- completion
    cs.append(case(
        "lifecycle.complete.human-task-advances-to-end",
        ["routing-pending-v1"],
        [cmd_start(human_wf(), {}), cmd_complete("complete", None, output={"approved": True})],
        flat(status("complete", "completed"), eq("complete", "/state/currentNodeId", "end"),
             eq("complete", "/state/activeBranches", []), eq("complete", "/state/context", {"approved": True}),
             visits("complete", ["start", "task", "end"]), eq("complete", "/state/history/1/completed", True),
             eq("complete", "/state/history/1/output", {"approved": True}),
             eq("complete", "/state/history/2/edgeId", "e2")),
        provenance=[src(C, "completeHumanTaskAdvancesToEnd")]))
    cs.append(case(
        "lifecycle.complete.human-task-then-synchronous-action",
        ["runtime-host-v1"],
        [cmd_start(wf([start(), human("task"), action("process", "process"), end()],
                      [edge("e1", "start", "task"), edge("e2", "task", "process"), edge("e3", "process", "end")]), {}),
         cmd_complete("complete", None, output={"input": "data"})],
        flat(calls("start", 0), status("complete", "completed"),
             eq("complete", "/state/context", {"input": "data", "processed": True}),
             visits("complete", ["start", "task", "process", "end"]), calls("complete", 1),
             has("complete", "/executorCalls/0", {"nodeId": "process", "inputs": {}})),
        host={"executors": {"process": script(result("completed", {"processed": True}))}},
        provenance=[src(C, "completeNodeChainsActions")]))
    cs.append(case(
        "lifecycle.complete.terminal-instance-is-an-invalid-call",
        ["runtime-host-v1"],
        [cmd_start(human_wf(), {}), cmd_complete("complete", None), cmd_complete("again", None),
         cmd_complete("againByNode", "task")],
        flat(status("complete", "completed"), has("again", "/error", {"category": "invalid-call"}),
             absent("again", "/state"), has("againByNode", "/error", {"category": "invalid-call"}),
             eq("again", "/callbacks", [])),
        host={"listeners": [{"name": "audit"}]},
        provenance=[src(C, "completeNonWaitingThrows")]))
    cs.append(case(
        "lifecycle.cancel.waiting-instance-notifies-listener",
        ["runtime-host-v1"],
        [cmd_start(human_wf(), {}), {"id": "cancel", "op": "cancel"}],
        flat(status("cancel", "cancelled"), eq("cancel", "/state/failureReason", None),
             eq("cancel", "/callbacks", [{"listener": "audit", "callback": "workflowCancelled",
                                          "status": "cancelled"}])),
        host={"listeners": [{"name": "audit"}]},
        provenance=[src(C, "cancelWaitingWorkflow")]))
    cs.append(case(
        "lifecycle.cancel.terminal-instance-is-a-no-op",
        ["runtime-host-v1"],
        [cmd_start(human_wf(), {}), cmd_complete("complete", None), {"id": "cancel", "op": "cancel"}],
        flat(status("cancel", "completed"), eq("cancel", "/state/currentNodeId", "end"),
             visits("cancel", ["start", "task", "end"]), eq("cancel", "/callbacks", [])),
        host={"listeners": [{"name": "audit"}]},
        provenance=[src(C, "cancelTerminalWorkflowIsNoOp")]))
    cs.append(case(
        "lifecycle.complete.literal-inputs-pass-through-and-strings-resolve",
        ["runtime-host-v1"],
        [cmd_start(linear(start(), action("action", "capture", inputs={
            "mapInput": {"key": "value"}, "listInput": ["a", "b"], "numberInput": 42, "boolInput": True,
            "stringExpr": "context.foo"}), end(), wid="wf"), {"foo": "bar"})],
        flat(status("start", "completed"), calls("start", 1),
             eq("start", "/executorCalls/0/inputs", {"mapInput": {"key": "value"}, "listInput": ["a", "b"],
                                                    "numberInput": 42, "boolInput": True, "stringExpr": "bar"})),
        host={"executors": {"capture": script(result("completed", {}))}},
        provenance=[src(C, "nonStringInputValuesPassedThroughUnchanged")]))
    return cs
