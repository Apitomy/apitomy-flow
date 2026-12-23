"""Recovery TRANSITION targets while a parallel region is unfinished: rejected re-entry, accepted detours."""
from lib import *
from g_actions import failed_callback, AUDIT

RP = ["runtime-host-v1", "runtime-recovery-v1", "parallel-v1"]
PROV = ["engine-java/src/main/java/io/apitomy/flow/engine/RecoveryTargets.java#RecoveryTargets.isAllowed"]
T = "WorkflowEngineParallelTest"


def link(*path):
    """Edges named source-target along a path of node IDs."""
    return [edge(f"{a}-{b}", a, b) for a, b in zip(path, path[1:])]


def humans(*nodeIds):
    return [human(n) for n in nodeIds]


def region():
    """prep -> F -> {A1 -> A2, B} -> J -> after -> end, plus two repair nodes that only lead to an end."""
    return wf([start(), *humans("prep", "F", "A1", "A2", "B", "J", "after", "repair", "repair2"), end(), end("error-end")],
              link("start", "prep", "F", "A1", "A2", "J", "after", "end") + link("F", "B", "J")
              + link("repair", "error-end") + link("repair2", "error-end"))


def nested():
    """F -> {P -> FI -> {X, Y} -> JI -> M, C} -> J -> end: an inner region inside one branch of an outer one."""
    return wf([start(), *humans("F", "P", "FI", "X", "Y", "JI", "M", "C", "J", "repair"), end(), end("error-end")],
              link("start", "F", "P", "FI", "X", "JI", "M", "J", "end") + link("FI", "Y", "JI") + link("F", "C", "J")
              + link("repair", "error-end"))


def looped():
    """prep -> F -> {A, B} -> J -> review -> end, where review may send the whole region around again."""
    return wf([start(), *humans("prep", "F", "A", "B", "J", "review"), end()],
              link("start", "prep", "F", "A", "J", "review") + link("F", "B", "J")
              + [edge("again", "review", "prep", "context.again == true"), edge("done", "review", "end", default=True)])


def steps(*nodeIds):
    """Complete parked nodes in order; each command ID is the lower-case node ID."""
    return [cmd_complete(n.lower(), n) for n in nodeIds]


def rejected(at, nodeId, arrivals, count=1, phase="execution"):
    """The invalid decision fails the instance once and leaves the join accounting untouched."""
    return [status(at, "failed"), eq(at, "/state/joinArrivals", arrivals), length(at, "/recoveryCalls", 1),
            rcall(at, 0, phase=phase, nodeId=nodeId, response="transition"),
            length(at, "/callbacks", count),
            failed_callback(at, count - 1, phase="error-handler", nodeId=nodeId)]


def recovers(*targets):
    return {"recovery": script(*[resolution("transition", t) for t in targets])}


def cases():
    cs = []

    def add(slug, program, assertions, description, host, provenance=PROV):
        cs.append(case("parallel.recovery-target." + slug, RP, program, flat(*assertions), description=description,
                       host=host, provenance=provenance))

    def reject(slug, workflow, before, failing, target, arrivals, description, provenance=PROV):
        add(slug + "-is-rejected", [cmd_start(workflow, {}), *steps(*before), cmd_complete("failed", failing, "failed", {})],
            rejected("failed", failing, arrivals), description, dict(recovers(target), listeners=AUDIT), provenance)

    # ---------------------------------------------------------------- one region
    B_DONE = {"J": ["B-J"]}
    native = PROV + [src(T, "transitionCannotReenterUnfinishedRegion")]
    for slug, target, why in [
        ("before-the-fork", "prep", "Restarting the region would reuse the sibling's recorded arrival."),
        ("the-fork", "F", "Forking again would reuse the sibling's recorded arrival."),
        ("the-join", "J", "The join must not run without every branch arriving."),
        ("a-sibling-arm", "B", "The sibling would run and arrive twice."),
    ]:
        reject(slug + "-after-sibling-arrival", region(), ["prep", "F", "B"], "A1", target, B_DONE, why, native)
        reject(slug + "-with-parked-sibling", region(), ["prep", "F"], "A1", target, {}, why, native)
    reject("path-looping-back-to-the-fork", looped(), ["prep", "F", "B"], "A", "review", B_DONE,
           "A target after the join is invalid when a loop leads from it back into the unfinished region.")
    add("queued-sibling-counts-as-unfinished-region",
        [cmd_start(wf([start(), human("prep"), action("A", "a"), action("B", "b"), action("J", "j"), end()],
                      link("start", "prep", "A", "J", "end") + link("prep", "B", "J")), {}),
         cmd_complete("fork", "prep")],
        [rejected("fork", "A", {}, count=4), calls("fork", 1)],
        "A fails before its sibling is entered; the sibling is only queued, but the region has already started.",
        dict(recovers("prep"), listeners=AUDIT,
             executors={"a": script(result("failed", {})), "b": script(result("completed", {}), expectedUnused=1),
                        "j": script(result("completed", {}), expectedUnused=1)}))
    routing = region()
    for e in routing["edges"]:
        if e["id"] == "A2-J":
            e["condition"] = "context.ready == true"
    add("routing-failure-before-the-fork-is-rejected",
        [cmd_start(routing, {"ready": False}), *steps("prep", "F", "B", "A1"), cmd_complete("failed", "A2")],
        rejected("failed", "A2", B_DONE, count=2, phase="edge-selection"),
        "Routing failures of a branch obey the same rule as node failures.", dict(recovers("prep"), listeners=AUDIT))

    inputs = region()
    next(n for n in inputs["nodes"] if n["id"] == "A2")["config"] = {"inputs": {"bad": "context.name.first"}}
    add("input-resolution-failure-before-the-fork-is-rejected",
        [cmd_start(inputs, {"name": "Ann"}), *steps("prep", "F", "B"), cmd_complete("failed", "A1")],
        rejected("failed", "A2", B_DONE, count=4, phase="input-resolution"),
        "A human task whose inputs cannot be resolved on entry obeys the same rule.", dict(recovers("prep"), listeners=AUDIT))
    outputs = region()
    outputs["nodes"] = [receive("A1", "t", outputs=[{"contextKey": "x", "expression": "event.name.first"}])
                        if n["id"] == "A1" else n for n in outputs["nodes"]]
    add("output-mapping-failure-before-the-fork-is-rejected",
        [cmd_start(outputs, {}), *steps("prep", "F", "B"),
         cmd_complete("failed", "A1", output={"type": "t", "name": "Ann"})],
        rejected("failed", "A1", B_DONE, phase="output-mapping"),
        "So does an event whose output mapping fails.", dict(recovers("prep"), listeners=AUDIT))

    add("own-arm-restart-joins-once",
        [cmd_start(region(), {}), *steps("prep", "F", "B", "A1"), cmd_complete("failed", "A2", "failed", {}),
         cmd_complete("again1", "A1"), cmd_complete("again2", "A2"), *steps("J", "after")],
        [status("failed", "waiting"), branches("failed", [("root.0", "A1")]), eq("failed", "/state/joinArrivals", B_DONE),
         branches("again1", [("root.0", "A2")]), branches("again2", [("J#join", "J")]),
         eq("again2", "/state/joinArrivals", {}), status("after", "completed"),
         visits("after", ["start", "prep", "F", "A1", "B", "A2", "A1", "A2", "J", "after", "end"])],
        "Going back within the failing branch's own arm keeps the arrival contract.", recovers("A1"),
        PROV + [src(T, "transitionWithinOwnArmOrToRepairIsAccepted")])
    add("repair-to-end-with-parked-sibling",
        [cmd_start(region(), {}), *steps("prep", "F"), cmd_complete("failed", "A1", "failed", {}), *steps("repair")],
        [branches("failed", [("root.1", "B"), ("root.0", "repair")]), eq("failed", "/state/joinArrivals", {}),
         status("repair", "completed"), eq("repair", "/state/currentNodeId", "error-end")],
        "A node with no path back into the region is a valid detour; its end completes the instance.", recovers("repair"),
        PROV + [src(T, "transitionWithinOwnArmOrToRepairIsAccepted")])
    add("after-the-join-abandons-the-region",
        [cmd_start(region(), {}), *steps("prep", "F"), cmd_complete("failed", "A1", "failed", {}), *steps("B", "after")],
        [branches("failed", [("root.1", "B"), ("root.0", "after")]),
         branches("b", [("root.0", "after")]), eq("b", "/state/joinArrivals", B_DONE),
         noelem("b", "/state/history", {"nodeId": "J"}), status("after", "completed")],
        "Skipping past the join gives up the region: the join can no longer fire, so later nodes still run once.",
        recovers("after"))
    add("two-detours-stay-apart",
        [cmd_start(region(), {}), *steps("prep", "F"), cmd_complete("first", "A1", "failed", {}),
         cmd_complete("second", "B", "failed", {})],
        [status("second", "waiting"), branches("second", [("root.0", "repair"), ("root.1", "repair2")])],
        "Two branches may leave the region along separate paths.", recovers("repair", "repair2"))
    add("two-detours-to-the-same-node-are-rejected",
        [cmd_start(region(), {}), *steps("prep", "F"), cmd_complete("first", "A1", "failed", {}),
         cmd_complete("second", "B", "failed", {})],
        [branches("first", [("root.1", "B"), ("root.0", "repair")]), rejected("second", "B", {})],
        "Two branches parked on one node could not be completed separately.",
        dict(recovers("repair", "repair"), listeners=AUDIT))
    add("detour-cannot-return-to-the-region",
        [cmd_start(region(), {}), *steps("prep", "F"), cmd_complete("first", "A1", "failed", {}),
         cmd_complete("second", "repair", "failed", {})],
        [rejected("second", "repair", {})], "A branch that left an unfinished region cannot re-enter it.",
        dict(recovers("repair", "prep"), listeners=AUDIT))

    # ---------------------------------------------------------------- nested regions
    for slug, target in [("outer-arm-before-inner-fork", "P"), ("inner-fork", "FI"), ("inner-join", "JI"),
                         ("outer-arm-after-inner-join", "M"), ("outer-sibling-arm", "C"), ("outer-join", "J"),
                         ("outer-fork", "F")]:
        reject("nested-" + slug, nested(), ["F", "P", "FI"], "X", target, {},
               "A failure in an inner arm may not move anywhere else inside the enclosing regions.")
    add("nested-inner-region-restarts-after-its-join",
        [cmd_start(nested(), {}), *steps("F", "P", "FI", "X", "Y"), cmd_complete("failed", "JI", "failed", {}),
         cmd_complete("fi2", "FI"), cmd_complete("x2", "X"), cmd_complete("y2", "Y"), cmd_complete("ji2", "JI"),
         *steps("M", "C", "J")],
        [branches("failed", [("root.1", "C"), ("JI#join", "FI")]), eq("failed", "/state/joinArrivals", {}),
         eq("x2", "/state/joinArrivals", {"JI": ["X-JI"]}), elem("x2", "/state/activeBranches", {"branchId": "JI#join.1", "nodeId": "Y"}),
         status("j", "completed"), eq("j", "/state/joinArrivals", {})],
        "Once the inner join fired, its region is finished and may restart inside the outer arm.", recovers("FI"))

    # ---------------------------------------------------------------- no unfinished region
    add("finished-region-restarts",
        [cmd_start(region(), {}), *steps("prep", "F", "A1", "B", "A2"), cmd_complete("failed", "J", "failed", {}),
         cmd_complete("prep2", "prep"), cmd_complete("f2", "F"), cmd_complete("b2", "B"), cmd_complete("a12", "A1"),
         cmd_complete("a22", "A2")],
        [branches("failed", [("J#join", "prep")]), eq("b2", "/state/joinArrivals", B_DONE),
         branches("a22", [("J#join", "J")]), eq("a22", "/state/joinArrivals", {})],
        "With no unfinished region a target before the fork stays valid, and the join waits for both branches again.",
        recovers("prep"), PROV + [src(T, "transitionFromFinishedJoinRestartsRegion")])
    return cs
