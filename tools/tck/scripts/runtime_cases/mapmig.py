"""Update migration-map.json dispositions for runtime sources covered by authored cases."""
import json, sys
import importlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from flow_tck.legacy import dump_json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4] / "conformance" / "tck" / "v1"
E = "engine-java/src/test/java/io/apitomy/flow/engine/"

def sid(cls, m):
    return f"{E}{cls}.java#{cls}.{m}"

# Mixed sources: JSON-observable parts shared via caseIds; the listed residual stays native.
MIXED = {
    sid("WorkflowEngineStructuredErrorTest", "budgetFailureRetainsLatestEdgeErrorWithRetriesBehindSiblings"):
        "Counts, ordering, latest phase/node and diagnostic are shared; assertSame of the notified WorkflowError object and the ConditionEvaluationException cause type stay native (object identity).",
    sid("WorkflowEngineStructuredErrorTest", "structuredCallbackAndFailureListenerRetainIdentityAndCause"):
        "Every phase, identity field and listener notification is shared; assertSame of the handler and listener WorkflowError objects and of the host cause object stay native (object identity).",
    sid("WorkflowEngineStructuredErrorTest", "failedExternalCompletionPreservesRecoveryWhenOutputFormattingThrows"):
        "normal/null output rows with fail/transition are shared; the throwing toString() host value, legacy handleNodeError dispatch through DefaultErrorHandler and Java Map text in the diagnostic message stay native.",
    sid("WorkflowEngineStructuredErrorTest", "malformedOutputKeysCannotLeakOrEscapeRecovery"):
        "The numeric-key row is shared (nonStringOutputKey); a null map key has no JSON form and stays native.",
    sid("ReceiveEventTimeoutTest", "timeoutAfterEventDeliveryIsNoOp"):
        "The unchanged state and absence of callbacks are shared; same-reference return (assertSame) stays native.",
    sid("ReceiveEventTimeoutTest", "timeoutForNonParkedOrUnknownNodeIsNoOp"):
        "The unchanged state and absence of callbacks are shared; same-reference return (assertSame) stays native.",
    sid("ReceiveEventTimeoutTest", "timeoutForNonReceiveEventParkedNodeIsNoOp"):
        "The unchanged parked state is shared; same-reference return (assertSame) stays native.",
}
NATIVE = {
    sid("WorkflowEngineCompleteTest", "inputInstanceNotMutated"):
        "Caller-held instance immutability is a native object-ownership guarantee; JSON checkpoints cannot observe mutation of a previous Java object.",
    sid("WorkflowEngineEligibilityTest", "activeMembershipAlsoRequiresLatestHistoryForThatBranchToBeOpen"):
        "Builds inconsistent instances with toBuilder (closed latest entry, foreign branch, forced statuses) that no public operation sequence can produce; kept as a native guard.",
    sid("WorkflowEngineOwnershipTest", "initialAndCompletionPayloadsCannotChangeReturnedSnapshots"):
        "Mutates caller-owned maps after the call; aliasing/ownership is a native object guarantee with no JSON-observable form.",
    sid("WorkflowEngineOwnershipTest", "executorAndListenersCannotMutateEachOthersSnapshots"):
        "Executors/listeners mutate Jackson ObjectNode trees in place; cross-callback aliasing is a native object guarantee.",
    sid("WorkflowEngineStructuredErrorTest", "nestedCauseMessageSurvivesFinalStateAndHandlerFailure"):
        "Requires a nested Java cause chain and suppressed-exception object identity; scripted throws carry one message only.",
    sid("WorkflowEngineStructuredErrorTest", "executorThrownStructuredErrorStillIdentifiesExecutingNode"):
        "The host throws a Java WorkflowError object; preserving it as the cause by identity is native.",
    sid("WorkflowEngineStructuredErrorTest", "malformedExternalCompletionIsRecoverableAndDoesNotMergeOutput"):
        "Delivers a null NodeResult / null status to completeNode; the complete command always carries a status, so this API-boundary input is native.",
    sid("WorkflowEngineStructuredErrorTest", "malformedHumanCompletionRetryAwaitsAnotherDelivery"):
        "Delivers a null NodeResult to completeNode and checks the same-instance return; native API boundary.",
    sid("WorkflowEngineStructuredErrorTest", "listenerRegistrationIsSnapshottedAndRejectsNullEntries"):
        "Constructor-time list snapshot and null-entry rejection are Java API mechanics.",
    sid("WorkflowEngineStructuredErrorTest", "malformedRegistrationsAreRejectedBeforeExecution"):
        "NodeExecutorProvider.fromList registration validation is a Java SPI construction concern.",
    sid("WorkflowEngineStructuredErrorTest", "duplicateExecutorsAreRejectedInsteadOfOverwriting"):
        "NodeExecutorProvider.fromList duplicate detection is a Java SPI construction concern.",
    sid("HumanTaskTimeoutTest", "constructorsWithoutTimeoutDefaultItToNull"):
        "Exercises Java HumanTaskInfo convenience constructors, not engine behavior.",
    sid("WorkflowEngineHumanTaskTitleTest", "legacyConstructorUsesNodeNameAsTitle"):
        "Exercises a Java HumanTaskInfo convenience constructor, not engine behavior.",
    sid("WorkflowEngineHumanTaskBodyTest", "legacyConstructorsUseDescriptionAsBody"):
        "Exercises Java HumanTaskInfo convenience constructors, not engine behavior.",
    sid("WorkflowEngineHumanTaskAssigneesTest", "legacyConstructorsHaveNoAssignees"):
        "Exercises Java HumanTaskInfo/HistoryEntry convenience constructors, not engine behavior.",
    sid("WorkflowEngineHumanTaskAssigneesTest", "readsJacksonScalarsAndDropsJacksonNullsAndJavaArrays"):
        "Puts Jackson nodes and a Java array in the context; JSON adapters cannot construct either.",
    sid("WorkflowEngineHumanTaskAssigneesTest", "recordsOwnTheirAssignees"):
        "Mutates a caller-owned list after construction; aliasing/ownership is a native object guarantee.",
}

from mapmanual import ELIGIBLE_UNSHARED, MANUAL_MIXED, MANUAL_NATIVE, MANUAL_SHARED

ADAPTER_REASON = ("Native TCK adapter harness test: verifies the Java adapter protocol loop, request isolation and "
                  "scripted-host plumbing, not engine semantics.")
MIXED.update(MANUAL_MIXED)
NATIVE.update(MANUAL_NATIVE)

MODULES = ["g_lifecycle", "g_loan", "g_actions", "g_recovery", "g_events", "g_info", "g_history", "g_parallel", "g_recovery_targets", "g_expressions", "g_templates", "g_validation", "g_conditions", "g_simulate", "g_boundary", "g_misc", "g_documents", "g_regions"]


def main():
    path = ROOT / "migration-map.json"
    data = json.loads(path.read_text())
    covered = {}
    for m in MODULES:
        for c in importlib.import_module(m).cases():
            for p in c.get("provenance", []):
                if "/src/main/" in p or p.startswith("conformance/"):
                    continue  # production-source or corpus provenance (no native test to migrate)
                covered.setdefault(p, []).append(c["id"])
    for source, caseIds in MANUAL_SHARED.items():
        for caseId in caseIds:
            if caseId not in covered.setdefault(source, []):
                covered[source].append(caseId)
    # Insert records for native tests added since the last inventory (drafted like task 01), keeping order.
    from flow_tck.inventory import draft_migration_records, inventory_sources
    repo = ROOT.parents[2]
    known = {r["sourceId"] for r in data["records"]}
    for record in draft_migration_records([src for src in inventory_sources(repo) if src.sourceId not in known], repo):
        if "/flow/tck/" in record["sourceFile"]:
            record.update(disposition="native", reason=ADAPTER_REASON)
        data["records"].append(record)
    before = sum(r["disposition"] == "pending" for r in data["records"])
    seen = set()
    for r in data["records"]:
        s = r["sourceId"]
        if s in covered:
            seen.add(s)
            ids = covered[s]
            r["caseIds"] = ids
            stems = []
            for i in ids:
                stem = i[:-5] if i.endswith(".info") else i
                if stem not in stems:
                    stems.append(stem)
            r["behaviorIds"] = stems
            if s in MIXED:
                r["disposition"] = "native"
                r["reason"] = MIXED[s]
            else:
                r["disposition"] = "shared"
                r.pop("reason", None)
        elif s in NATIVE:
            seen.add(s)
            r["disposition"] = "native"
            r["reason"] = NATIVE[s]
            r["caseIds"] = []
            r["behaviorIds"] = []
            if s in ELIGIBLE_UNSHARED:
                r["jsonObservable"] = True
    missing = set(covered) | set(NATIVE)
    missing -= seen
    assert not missing, missing
    after = sum(r["disposition"] == "pending" for r in data["records"])
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n")
    print("pending before", before, "after", after)


if __name__ == "__main__":
    main()
