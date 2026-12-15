from lib import *

P = "WorkflowEngineParallelTest"
HP = ["runtime-host-v1", "parallel-v1"]
HRP = ["runtime-host-v1", "runtime-recovery-v1", "parallel-v1"]
SIBLINGS = ["human-task", "receive-event", "wait", "action"]


def echo(key, value):
    return script(result("completed", {key: value}))


def diamond(t1, t2, tj):
    return wf([start(), action("a1", t1), action("a2", t2), action("j", tj), end()],
              [edge("e1", "start", "a1"), edge("e2", "start", "a2"), edge("e3", "a1", "j"), edge("e4", "a2", "j"),
               edge("e5", "j", "end")], "wf-diamond")


def sibling_node(kind):
    return {"human-task": lambda: human("sibling"),
            "receive-event": lambda: receive("sibling", "approved", match=[],
                                             outputs=[{"contextKey": "approved", "expression": "event.approved"}]),
            "wait": lambda: wait("sibling", "PT1H"), "action": lambda: action("sibling", "pending")}[kind]()


def sibling_parked(at, index=2, exact=None):
    active = branches(at, exact) if exact else elem(at, "/state/activeBranches", {"branchId": "root.1", "nodeId": "sibling"})
    return [status(at, "waiting"), active,
            eq(at, f"/state/history/{index}/nodeId", "sibling"), eq(at, f"/state/history/{index}/branchId", "root.1"),
            eq(at, f"/state/history/{index}/completed", False), eq(at, f"/state/history/{index}/edgeId", "start-sibling")]


def completes_after_sibling(at):
    return [status(at, "completed"), has(at, "/state/context", {"joined": True, "approved": True}),
            eq(at, "/state/history/2/completed", True)]


def cases():
    cs = []
    cs.append(case(
        "parallel.runtime.fork-runs-both-branches-then-joins-once",
        HP, [cmd_start(diamond("t1", "t2", "tj"), {})],
        flat(status("start", "completed"), eq("start", "/state/context", {"left": 1, "right": 2, "joined": True}),
             visits("start", ["start", "a1", "a2", "j", "end"]), eq("start", "/state/history/1/branchId", "root.0"),
             eq("start", "/state/history/2/branchId", "root.1"), eq("start", "/state/history/3/branchId", "j#join"),
             eq("start", "/state/history/3/edgeId", "e4"), calls("start", 3),
             has("start", "/executorCalls/2", {"actionType": "tj", "nodeId": "j"}), eq("start", "/state/joinArrivals", {})),
        host={"executors": {"t1": echo("left", 1), "t2": echo("right", 2), "tj": echo("joined", True)}},
        provenance=[src(P, "forkRunsBothBranchesThenJoinsOnce"), src(P, "historyIsBranchAttributed")]))
    cs.append(case(
        "parallel.runtime.join-waits-for-parked-branch",
        HP, [cmd_start(wf([start(), human("task"), action("a2", "t2"), action("j", "tj"), end()],
                          [edge("e1", "start", "task"), edge("e2", "start", "a2"), edge("e3", "task", "j"),
                           edge("e4", "a2", "j"), edge("e5", "j", "end")]), {}),
             cmd_complete("complete", None, output={"approved": True})],
        flat(status("start", "waiting"), eq("start", "/state/context", {"right": 2}), eq("start", "/state/currentNodeId", "task"),
             branches("start", [("root.0", "task")]), eq("start", "/state/joinArrivals", {"j": ["e4"]}), calls("start", 1),
             status("complete", "completed"), eq("complete", "/state/context", {"right": 2, "approved": True, "joined": True}),
             calls("complete", 1)),
        host={"executors": {"t2": echo("right", 2), "tj": echo("joined", True)}},
        provenance=[src(P, "joinWaitsForBothBranches")]))
    cs.append(case(
        "parallel.runtime.branch-failure-fails-whole-instance",
        HRP, [cmd_start(diamond("t1", "t2", "tj"), {})],
        flat(status("start", "failed"), eq("start", "/state/context", {"left": 1}), eq("start", "/state/joinArrivals", {}),
             calls("start", 2), length("start", "/recoveryCalls", 1),
             rcall("start", 0, phase="execution", nodeId="a2", resultStatus="failed", response="fail")),
        host={"executors": {"t1": echo("left", 1), "t2": script(result("failed", {})),
                            "tj": script(result("completed", {}), expectedUnused=1)},
              "recovery": script(resolution("fail"))},
        description="Fork children are entered before any continuation, so the failing second child stops the instance before the first child's join arrival.",
        provenance=[src(P, "branchFailureFailsWholeInstance")]))
    cs.append(case(
        "parallel.runtime.resuming-one-branch-leaves-sibling-waiting",
        HP, [cmd_start(wf([start(), human("t1"), human("t2"), action("j", "tj"), end()],
                          [edge("e1", "start", "t1"), edge("e2", "start", "t2"), edge("e3", "t1", "j"),
                           edge("e4", "t2", "j"), edge("e5", "j", "end")]), {}),
             cmd_complete("afterT1", "t1", output={"a": 1}), cmd_complete("done", "t2", output={"b": 2})],
        flat(status("start", "waiting"), branches("start", [("root.0", "t1"), ("root.1", "t2")]),
             status("afterT1", "waiting"), eq("afterT1", "/state/context", {"a": 1}), branches("afterT1", [("root.1", "t2")]),
             eq("afterT1", "/state/joinArrivals", {"j": ["e3"]}), calls("afterT1", 0),
             status("done", "completed"), eq("done", "/state/context", {"a": 1, "b": 2, "joined": True}), calls("done", 1)),
        host={"executors": {"tj": echo("joined", True)}},
        provenance=[src(P, "resumingOneBranchLeavesSiblingWaiting")]))
    # ---------------------------------------------------------------- async retry with parked sibling
    for kind in SIBLINGS:
        workflow = wf([start(), action("left", "left"), sibling_node(kind), action("join", "join"), end()],
                      [edge("start-left", "start", "left"), edge("start-sibling", "start", "sibling"),
                       edge("left-join", "left", "join"), edge("sibling-join", "sibling", "join"),
                       edge("join-end", "join", "end")])
        executors = {"left": script(result("pending", {}), result("completed", {"leftResult": True})),
                     "join": echo("joined", True)}
        if kind == "action":
            executors["pending"] = script(result("pending", {}))
        cs.append(case(
            f"parallel.recovery.async-retry-success-leaves-{kind}-sibling-parked",
            HRP, [cmd_start(workflow, {}), cmd_complete("recovered", "left", "failed", {}),
                  cmd_complete("done", "sibling", output={"approved": True})],
            flat(status("start", "waiting"), length("start", "/state/activeBranches", 2),
                 sibling_parked("recovered"), eq("recovered", "/state/currentNodeId", "sibling"),
                 eq("recovered", "/state/joinArrivals", {"join": ["left-join"]}),
                 eq("recovered", "/state/history/1/completed", True), calls("recovered", 1),
                 has("recovered", "/executorCalls/0", {"nodeId": "left"}), length("recovered", "/recoveryCalls", 1),
                 rcall("recovered", 0, phase="execution", nodeId="left", resultStatus="failed", response="retry"),
                 completes_after_sibling("done"), eq("done", "/state/history/3/nodeId", "join"),
                 length("done", "/state/history", 5)),
            description="RETRY of a FAILED external completion re-dispatches only that branch; the parked sibling's activation is untouched.",
            host={"executors": executors, "recovery": script(resolution("retry"))},
            provenance=[src(P, "successfulAsyncRetryLeavesSiblingParked")]))
    # ---------------------------------------------------------------- recovery queues preserve parked branches
    for path in ["transition", "retry-transition", "edge-error", "no-matching-edge"]:
        for blocking in [False, True]:
            for kind in SIBLINGS:
                condition = {"edge-error": "1 +", "no-matching-edge": "false"}.get(path)
                edge_recovery = condition is not None
                workflow = wf([start(), action("left", "left"), sibling_node(kind),
                               human("recovery") if blocking else action("recovery", "recover"),
                               action("join", "join"), end()],
                              [edge("start-left", "start", "left"), edge("start-sibling", "start", "sibling"),
                               edge("left-recovery", "left", "recovery", condition, 0),
                               edge("recovery-join", "recovery", "join"), edge("sibling-join", "sibling", "join"),
                               edge("join-end", "join", "end")])
                left = [result("pending", {})] + ([result("failed", {})] if path == "retry-transition" else [])
                executors = {"left": script(*left), "join": echo("joined", True)}
                if not blocking:
                    executors["recover"] = echo("recovered", True)
                if kind == "action":
                    executors["pending"] = script(result("pending", {}))
                recovery = ([resolution("retry")] if path == "retry-transition" else []) + \
                    [resolution("transition", "recovery")]
                phase = {"edge-error": "edge-condition", "no-matching-edge": "edge-selection"}.get(path, "execution")
                program = [cmd_start(workflow, {}),
                           cmd_complete("recovered", "left", "completed" if edge_recovery else "failed", {})]
                at = "recovered"
                assertions = flat(
                    status("start", "waiting"),
                    sibling_parked("recovered", exact=[("root.1", "sibling"), ("root.0", "recovery")] if blocking else None),
                    eq("recovered", "/state/history/1/completed", True),
                    eq("recovered", "/state/history/3/nodeId", "recovery"),
                    eq("recovered", "/state/history/3/branchId", "root.0"),
                    eq("recovered", "/state/history/3/edgeId", None),
                    length("recovered", "/recoveryCalls", len(recovery)),
                    rcall("recovered", 0, phase=phase, nodeId="left"),
                    calls("recovered", (1 if path == "retry-transition" else 0) + (0 if blocking else 1)))
                if blocking:
                    assertions += [eq("recovered", "/state/currentNodeId", None),
                                   eq("recovered", "/state/history/3/completed", False),
                                   eq("recovered", "/state/joinArrivals", {})]
                    program.append(cmd_complete("repaired", "recovery", output={"recovered": True}))
                    at = "repaired"
                    assertions += sibling_parked("repaired")
                assertions += [eq(at, "/state/currentNodeId", "sibling"),
                               eq(at, "/state/joinArrivals", {"join": ["recovery-join"]}),
                               has(at, "/state/context", {"recovered": True})]
                program.append(cmd_complete("done", "sibling", output={"approved": True}))
                assertions += completes_after_sibling("done")
                assertions.append(eq("done", "/state/history/4/nodeId", "join"))
                assertions.append(length("done", "/state/history", 6))
                cs.append(case(
                    f"parallel.recovery.{path}-{'blocking' if blocking else 'synchronous'}-recovery-keeps-{kind}-sibling",
                    HRP, program, assertions,
                    description="Recovery entered from an external completion runs on the failing branch; the parked sibling keeps its activation until completed.",
                    host={"executors": executors, "recovery": script(*recovery)},
                    provenance=[src(P, "recoveryQueuesPreserveParkedBranches")]))
    for condition in ["1 +", "false"]:
        slug = "edge-error" if condition == "1 +" else "no-matching-edge"
        workflow = wf([start(), action("left", "left"), action("right", "right"), human("sibling"),
                       action("recovery", "recover"), action("join", "join"), end()],
                      [edge("start-left", "start", "left"), edge("start-right", "start", "right"),
                       edge("start-sibling", "start", "sibling"), edge("left-recovery", "left", "recovery", condition, 0),
                       edge("right-join", "right", "join"), edge("recovery-join", "recovery", "join"),
                       edge("sibling-join", "sibling", "join"), edge("join-end", "join", "end")])
        cs.append(case(
            f"parallel.recovery.{slug}-keeps-already-runnable-siblings",
            HRP, [cmd_start(workflow, {}), cmd_complete("done", "sibling", output={"approved": True})],
            flat(status("start", "waiting"), branches("start", [("root.2", "sibling")]),
                 eq("start", "/state/currentNodeId", "sibling"),
                 eq("start", "/state/joinArrivals", {"join": ["right-join", "recovery-join"]}),
                 eq("start", "/state/context", {"leftResult": True, "rightResult": True, "recovered": True}),
                 eq("start", "/executorCalls", [
                     {"actionType": "left", "nodeId": "left", "inputs": {}, "response": "result"},
                     {"actionType": "right", "nodeId": "right", "inputs": {}, "response": "result"},
                     {"actionType": "recover", "nodeId": "recovery", "inputs": {}, "response": "result"}]),
                 status("done", "completed"), has("done", "/state/context", {"joined": True, "approved": True})),
            description="Edge recovery on one branch neither drops nor re-runs already-runnable siblings.",
            host={"executors": {"left": echo("leftResult", True), "right": echo("rightResult", True),
                                "recover": echo("recovered", True), "join": echo("joined", True)},
                  "recovery": script(resolution("transition", "recovery"))},
            provenance=[src(P, "edgeRecoveryKeepsAlreadyRunnableSiblings")]))
    cs.append(case(
        "parallel.recovery.transition-to-end-stops-fork-before-later-sibling-executes",
        HRP, [cmd_start(wf([start(), action("left", "fail"), action("right", "sibling"), action("join", "join"), end(),
                            end("error-end")],
                           [edge("start-left", "start", "left"), edge("start-right", "start", "right"),
                            edge("left-join", "left", "join"), edge("right-join", "right", "join"),
                            edge("join-end", "join", "end", "true", 0), edge("join-error", "join", "error-end", default=True)]), {})],
        flat(status("start", "completed"), eq("start", "/state/currentNodeId", "error-end"),
             visits("start", ["start", "left", "error-end"]), eq("start", "/state/history/1/branchId", "root.0"),
             eq("start", "/state/history/2/branchId", "root.0"), eq("start", "/state/activeBranches", []), calls("start", 1)),
        host={"executors": {"fail": script(result("failed", {})), "sibling": script(result("completed", {}), expectedUnused=1),
                            "join": script(result("completed", {}), expectedUnused=1)},
              "recovery": script(resolution("transition", "error-end"))},
        provenance=[src(P, "recoveryToEndStopsForkBeforeLaterSiblingExecutes")]))
    shared = wf([start(), human("sibling"), action("left", "left"), action("right", "right"), action("join", "join"), end()],
                [edge("start-sibling", "start", "sibling"), edge("start-left", "start", "left"),
                 edge("start-right", "start", "right"), edge("sibling-join", "sibling", "join"),
                 edge("left-join", "left", "join"), edge("right-join", "right", "join"), edge("join-end", "join", "end")])
    cs.append(case(
        "parallel.recovery.budget-is-shared-across-parallel-branches",
        HRP, [cmd_start(shared, {})],
        flat(status("start", "failed"), pattern("start", "/state/failureReason", "transition limit"),
             length("start", "/recoveryCalls", 98), rcall("start", 58, nodeId="left"), rcall("start", 59, nodeId="right"),
             rcall("start", 97, nodeId="right"), calls("start", 99),
             elem("start", "/state/activeBranches", {"branchId": "root.0", "nodeId": "sibling"}),
             eq("start", "/state/history/1/nodeId", "sibling"), eq("start", "/state/history/1/completed", False),
             noelem("start", "/state/history", {"nodeId": "left", "branchId": "root.0"}),
             eq("start", "/state/context", {"left": True})),
        description="Left recovers after 59 re-entries, right is cut off after 39 attempts: one 100-unit budget covers the fork moves, every recovery entry and the parked sibling.",
        host={"executors": {"left": script(*([result("failed", {"left": True})] * 59), result("completed", {"left": True})),
                            "right": script(*([result("failed", {"right": True})] * 39)),
                            "join": script(result("completed", {}), expectedUnused=1)},
              "recovery": script(*([resolution("transition", "left")] * 59 + [resolution("transition", "right")] * 39))},
        provenance=[src(P, "recoveryBudgetIsSharedAcrossParallelBranches")]))
    cs.append(case(
        "parallel.recovery.transition-targets-the-failing-fork-child",
        HRP, [cmd_start(wf([start(), action("a1", "t1"), action("a2", "t2"), action("j", "tj"), action("recovery", "recover"),
                            end(), end("error-end")],
                           [edge("e1", "start", "a1"), edge("e2", "start", "a2"), edge("e3", "a1", "j"), edge("e4", "a2", "j"),
                            edge("e5", "j", "end"), edge("e6", "recovery", "error-end")]), {})],
        flat(status("start", "completed"), eq("start", "/state/currentNodeId", "error-end"),
             has("start", "/state/context", {"recovered": True}),
             visits("start", ["start", "a1", "a2", "recovery", "error-end"]),
             eq("start", "/state/history/2/completed", True), eq("start", "/state/history/2/branchId", "root.1"),
             eq("start", "/state/history/3/branchId", "root.1"), eq("start", "/state/history/3/edgeId", None),
             eq("start", "/state/activeBranches", []),
             rcall("start", 0, phase="execution", nodeId="a2", causeMessage="a2 exploded", response="transition")),
        host={"executors": {"t1": echo("left", 1), "t2": script(throw("a2 exploded")),
                            "tj": script(result("completed", {}), expectedUnused=1), "recover": echo("recovered", True)},
              "recovery": script(resolution("transition", "recovery"))},
        provenance=[src(P, "transitionRecoveryTargetsFailingBranchInsideParallelRegion")]))
    cs.append(case(
        "parallel.events.concurrent-receive-events-are-branch-addressable",
        HP + ["runtime-events-v1"],
        [cmd_start(wf([start(), receive("evtA", "TypeA"), receive("evtB", "TypeB"), action("j", "tj"), end()],
                      [edge("e1", "start", "evtA"), edge("e2", "start", "evtB"), edge("e3", "evtA", "j"),
                       edge("e4", "evtB", "j"), edge("e5", "j", "end")]), {}),
         cmd_match("matchA", {"type": "TypeA"}, "evtA"), cmd_match("matchB", {"type": "TypeA"}, "evtB"),
         cmd_match("matchAny", {"type": "TypeA"}), cmd_info("infoA", "receive-event", "evtA"),
         cmd_info("infoB", "receive-event", "evtB"), cmd_complete("afterA", "evtA", output={"a": 1})],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", None),
             branches("start", [("root.0", "evtA"), ("root.1", "evtB")]),
             eq("matchA", "/matched", True), eq("matchB", "/matched", False), eq("matchAny", "/matched", True),
             has("infoA", "/info", {"nodeId": "evtA", "eventType": "TypeA"}),
             has("infoB", "/info", {"nodeId": "evtB", "eventType": "TypeB"}),
             status("afterA", "waiting"), eq("afterA", "/state/currentNodeId", "evtB"), eq("afterA", "/state/context", {}),
             eq("afterA", "/state/joinArrivals", {"j": ["e3"]}), calls("afterA", 0)),
        host={"executors": {"tj": script(result("completed", {}), expectedUnused=1)}},
        provenance=[src(P, "concurrentReceiveEventsAreBranchAddressable")]))
    nested = wf([start(), action("A", "a"), action("B", "b"), action("A1", "a1"), action("A2", "a2"),
                 action("innerJoin", "ij"), action("outerJoin", "oj"), end()],
                [edge("e1", "start", "A"), edge("e2", "start", "B"), edge("e3", "A", "A1"), edge("e4", "A", "A2"),
                 edge("e5", "A1", "innerJoin"), edge("e6", "A2", "innerJoin"), edge("e7", "innerJoin", "outerJoin"),
                 edge("e8", "B", "outerJoin"), edge("e9", "outerJoin", "end")], "wf-nested")
    cs.append(case(
        "parallel.runtime.nested-fork-join-fires-each-join-once",
        HP, [cmd_start(nested, {})],
        flat(status("start", "completed"),
             eq("start", "/state/context", {"ranA": True, "ranB": True, "ranA1": True, "ranA2": True,
                                            "innerJoined": True, "outerJoined": True}),
             calls("start", 6), has("start", "/executorCalls/4", {"nodeId": "innerJoin"}),
             has("start", "/executorCalls/5", {"nodeId": "outerJoin"}),
             visits("start", ["start", "A", "B", "A1", "A2", "innerJoin", "outerJoin", "end"])),
        host={"executors": {"a": echo("ranA", True), "b": echo("ranB", True), "a1": echo("ranA1", True),
                            "a2": echo("ranA2", True), "ij": echo("innerJoined", True), "oj": echo("outerJoined", True)}},
        provenance=[src(P, "nestedForkJoinCompletesOnce")]))
    cs.append(case(
        "parallel.runtime.fork-into-pending-actions-parks-both",
        HP, [cmd_start(diamond("t1", "t2", "tj"), {})],
        flat(status("start", "waiting"), branches("start", [("root.0", "a1"), ("root.1", "a2")]),
             eq("start", "/state/currentNodeId", None), calls("start", 2)),
        host={"executors": {"t1": script(result("pending", {})), "t2": script(result("pending", {})),
                            "tj": script(result("completed", {}), expectedUnused=1)}},
        provenance=[src(P, "forkIntoPendingActionNodesActivatesBothBranches")]))
    cs.append(case(
        "parallel.runtime.one-pending-and-one-completing-branch",
        HP, [cmd_start(diamond("t1", "t2", "tj"), {})],
        flat(status("start", "waiting"), branches("start", [("root.1", "a2")]), eq("start", "/state/currentNodeId", "a2"),
             eq("start", "/state/context", {"left": 1}), eq("start", "/state/joinArrivals", {"j": ["e3"]})),
        host={"executors": {"t1": echo("left", 1), "t2": script(result("pending", {})),
                            "tj": script(result("completed", {}), expectedUnused=1)}},
        provenance=[src(P, "forkWithOnePendingAndOneCompletingBranchLeavesOnlyThePendingOneParked")]))
    cs.append(case(
        "parallel.runtime.convenience-completion-rejects-multiple-branches",
        HP, [cmd_start(wf([start(), human("h1"), human("h2"), action("j", "tj"), end()],
                          [edge("e1", "start", "h1"), edge("e2", "start", "h2"), edge("e3", "h1", "j"),
                           edge("e4", "h2", "j"), edge("e5", "j", "end")]), {}),
             cmd_complete("convenience", None, output={"left": 1}),
             cmd_complete("explicit", "h2", output={"right": 2}),
             cmd_complete("last", "h1", output={"left": 1})],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", None),
             branches("start", [("root.0", "h1"), ("root.1", "h2")]),
             has("convenience", "/error", {"category": "invalid-call"}), absent("convenience", "/state"),
             calls("convenience", 0),
             status("explicit", "waiting"), eq("explicit", "/state/currentNodeId", "h1"),
             branches("explicit", [("root.0", "h1")]), eq("explicit", "/state/context", {"right": 2}),
             eq("explicit", "/state/joinArrivals", {"j": ["e4"]}), calls("explicit", 0),
             status("last", "completed"), eq("last", "/state/context", {"right": 2, "left": 1, "joined": True}),
             eq("last", "/state/joinArrivals", {}), calls("last", 1)),
        host={"executors": {"tj": echo("joined", True)}},
        description="Convenience completion is rejected while several branches are parked; explicit node completion advances one branch.",
        provenance=["engine-java/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java#WorkflowEngine.completeCurrentNode"]))
    return cs
