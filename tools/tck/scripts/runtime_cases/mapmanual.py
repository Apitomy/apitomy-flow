"""Task 19 audit dispositions for sources not covered through ``g_*`` case provenance.

``MANUAL_SHARED`` maps a native test to existing corpus cases that assert the same behavior (reviewed
against the test body, not matched by name). ``MANUAL_MIXED`` records tests whose JSON-observable part is
shared (case IDs come from provenance or ``MANUAL_SHARED``) while a residual stays native, with the reason.
``MANUAL_NATIVE`` records tests with no JSON-observable engine behavior, with the reason.
"""
J = "engine-java/src/test/java/io/apitomy/flow/"
U = "ui/src/"
CE = J + "engine/ConditionEvaluatorTest.java#ConditionEvaluatorTest."
EL = U + "simulation/elEvaluator.test.ts#"

SIM = U + "simulation/simulate.test.ts#"

MANUAL_SHARED = {
    SIM + "startSimulation > applies start input defaults for inputs missing from the supplied context":
        ["lifecycle.start.optional-input-default-is-not-applied"],
    SIM + "node lifecycle > routes through a wait node without blocking":
        ["introspection.wait.runtime-parks-at-wait-node"],
    SIM + "node lifecycle > guards against infinite loops with MAX_TRANSITIONS":
        ["budget.resume.one-excess-transition-fails.simulation-run",
         "budget.resume.one-excess-transition-fails.simulation-step"],
    J + "validation/WorkflowValidatorTest.java#WorkflowValidatorTest.invalidEventTypeValue":
        ["events.validation.non-string-event-type-is-rejected"],
    U + "validation/validateWorkflow.test.ts#validateWorkflow > invalid event type value > INVALID_EVENT_TYPE_VALUE when eventType is a number":
        ["events.validation.non-string-event-type-is-rejected"],
}

NULL_SOURCE = ("A null expression source has no JSON command form (the expression command source is a string); "
               "the empty/blank rows are shared.")
MANUAL_MIXED = {
    CE + "resolveNullOrBlankReturnsNull": NULL_SOURCE,
    CE + "resolveWithEventBlankOrNullReturnsNull": NULL_SOURCE,
    EL + "resolveExpression — parity with ConditionEvaluatorTest > resolve null or blank returns null": NULL_SOURCE,
    EL + "isValidExpression > accepts valid expressions and blanks": NULL_SOURCE,
}

MANUAL_NATIVE = {
    SIM + "startSimulation > positions at the start node, ready to route":
        "Step-mode SimState before the first step (running at START, visitedNodeIds); runtimes advance on start, "
        "so this simulator state has no runtime counterpart.",
    SIM + "node lifecycle > skips a mapping entry with a non-string contextKey or expression instead of coercing it":
        "Simulator robustness when executing an invalid definition; Java/Python reject the same definition before "
        "start (shared: events.validation.non-string-mapping-expression-prevents-start).",
    CE + "nullConditionReturnsTrue": "Passes a Java null source to evaluate(); the expression command source is a "
                                     "JSON string, so a null source is a native API-boundary input.",
    EL + "evaluateCondition — parity with ConditionEvaluatorTest > null condition returns true":
        "Passes a JavaScript null source to evaluateCondition(); native API-boundary input (no JSON command form).",
}

# ---------------------------------------------------------------------------------------------- task 19 audit
M = J + "model/"
B = J + "validation/WorkflowBoundaryTest.java#WorkflowBoundaryTest."
WB = U + "utils/workflowBoundary.test.ts#workflow JSON boundary > "
TT = U + "simulation/textTemplate.test.ts#taskBody > "
RT = U + "validation/receiveEventTimeout.test.ts#"
HTT = U + "validation/humanTaskTimeout.test.ts#human-task timeout "
SC = U + "types/schema.contract.test.ts#version 1 shared wire contract > "
CF = U + "simulation/conformance.test.ts#"
PT = "shared parallel topology fixtures > ${fixture.name}: rejects before entry or completes balanced regions"


def _legacy_cases(fixtureSource, keep):
    """Cases generated from a legacy fixture file whose ID satisfies ``keep``."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[4] / "conformance" / "tck" / "v1"
    ids = []
    for entry in json.loads((root / "manifest.json").read_text())["caseFiles"]:
        for case in json.loads((root / entry["path"]).read_text())["cases"]:
            if any(p.startswith(fixtureSource + "#") for p in case.get("provenance", [])) and keep(case):
                ids.append(case["id"])
    return ids


def _has_validate(case):
    return any(command["op"] == "validate" for command in case["program"])


MANUAL_SHARED.update({
    # legacy fixture families (generated cases carry the fixture provenance)
    CF + "shared expression conformance > ${fixture.name}: condition and event mapping validation":
        _legacy_cases("conformance/expressions.json", _has_validate),
    CF + "shared routing and serialization conformance > <expr:fixture.name>":
        _legacy_cases("conformance/routing.json", lambda case: True),
    CF + "shared advancement budgets > ${fixture.name}: ${stepping ? 'step' : 'run'}":
        _legacy_cases("conformance/fork-budgets.json", lambda case: ".simulation-" in case["id"]),
    CF + "shared advancement budgets > ${fixture.name}: ${stepping ? 'step' : 'run'}~2":
        _legacy_cases("conformance/budgets.json", lambda case: ".simulation-" in case["id"]),
    U + "simulation/parallelTopology.test.ts#" + PT:
        _legacy_cases("conformance/parallel-topology.json", lambda case: case["id"].startswith("parallel.topology.")),
    J + "engine/ParallelTopologyTest.java#ParallelTopologyTest.rejectsBeforeSideEffectsOrCompletesBalancedRegions":
        _legacy_cases("conformance/parallel-topology.json", lambda case: case["id"].startswith("parallel.topology.")),
    SC + "rejects structurally invalid $type config": [f"validation.config.{i:02d}-{s}" for i, s in enumerate([
        "action-invalid-inputs-type", "start-invalid-inputs-type", "wait-invalid-wait-duration",
        "receive-event-invalid-match-type", "receive-event-invalid-lookback", "human-task-invalid-output-definition",
        "human-task-invalid-task-title", "human-task-invalid-task-body", "start-invalid-input-definition",
        "start-invalid-input-definition", "start-invalid-input-definition", "start-malformed-output-option",
        "start-malformed-output-option", "action-invalid-output-definition", "action-invalid-output-definition",
        "action-invalid-output-definition", "action-malformed-output-option", "action-malformed-output-option",
        "human-task-invalid-human-task-timeout"], 1)],
    # templates: body rendering is observed in recorded history bodies on all three profiles
    TT + "interpolates the body against the context": ["history.body.markdown-interpolation"],
    TT + "renders failing expressions empty": ["history.body.failure-is-empty", "history.body.null-result-is-empty"],
    TT + "falls back to the description when absent, blank or unparseable":
        ["history.body.absent-falls-back-to-description", "history.body.blank-falls-back-to-description",
         "history.body.unparseable-falls-back-to-description"],
    # receive-event timeouts
    RT + "receive-event timeout validation > accepts a positive timeout with exactly one timeout edge":
        ["events.timeout.valid-configuration-has-no-timeout-problems"],
    RT + "receive-event timeout validation > rejects invalid or non-positive timeout %s":
        [f"events.timeout.invalid-duration-{s}" for s in ("pt0s", "p0d", "negative-pt1m", "p1m", "soon")],
    RT + "receive-event timeout validation > requires exactly one timeout edge and a normal edge":
        ["events.timeout.validation-missing-timeout-edge", "events.timeout.validation-multiple-timeout-edges",
         "events.timeout.validation-missing-event-edge"],
    RT + "receive-event timeout validation > rejects timeout edges from nodes without a timeout":
        ["events.timeout.validation-timeout-edge-from-start"],
    RT + "receive-event timeout validation > shape-checks timeout and isTimeout types":
        ["events.timeout.non-string-timeout-is-a-shape-error", "validation.boundary.malformed-string-is-timeout"],
    RT + "receive-event timeout routing > is not a fork": ["events.timeout.receive-event-with-timeout-is-not-a-fork"],
    RT + "receive-event timeout routing > simulation follows the normal edge on event delivery":
        ["events.timeout.event-delivery-follows-normal-edge"],
    HTT + "validation > accepts a positive timeout with exactly one timeout edge":
        ["events.human-timeout.valid-configuration-has-no-timeout-problems"],
    HTT + "validation > rejects invalid or non-positive timeout %s":
        [f"events.human-timeout.invalid-duration-{s}" for s in ("pt0s", "p0d", "negative-pt1m", "p1m", "soon")],
    HTT + "validation > requires exactly one timeout edge and a normal edge":
        ["events.human-timeout.validation-missing-timeout-edge", "events.human-timeout.validation-multiple-timeout-edges",
         "events.human-timeout.validation-missing-normal-edge"],
    HTT + "validation > rejects timeout edges from nodes without a timeout":
        ["events.timeout.validation-timeout-edge-from-start"],
    HTT + "validation > shape-checks timeout and isTimeout types":
        ["events.human-timeout.non-string-timeout-is-a-shape-error", "validation.boundary.malformed-string-is-timeout"],
    HTT + "routing > is not a fork": ["events.human-timeout.human-task-with-timeout-is-not-a-fork"],
    HTT + "routing > simulation follows the normal edge on completion":
        ["events.human-timeout.completion-follows-normal-edge"],
    # model / serialization
    M + "EventLookbackTest.java#EventLookbackTest.nullDefaultsToRunStart":
        ["events.info.output-mappings-and-default-run-start-lookback"],
    M + "EventLookbackTest.java#EventLookbackTest.parsesKeywords":
        ["events.info.lookback-none", "events.info.output-mappings-and-default-run-start-lookback"],
    M + "EventLookbackTest.java#EventLookbackTest.parsesPositiveDuration": ["events.info.lookback-pt10m"],
    M + "OutputDefinitionTest.java#OutputDefinitionTest.effectiveContextKeyUsesOverrideWhenPresent":
        ["routing.simulate.action-output-context-key-override"],
    M + "NodeConfigTest.java#NodeConfigTest.sharedExampleKeepsEveryConfigAndOptionalPosition":
        ["definition.config.all-built-in-configs"],
    M + "NodeConfigTest.java#NodeConfigTest.adaptersPreserveWireNullsExtensionsAndDefaults":
        ["definition.config.all-built-in-configs"],
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.edgeWithoutPrimitiveFlagsDeserializesWithJackson3Defaults":
        ["definition.boundary.extensions-and-edge-defaults"],
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.instanceWireFormatIsStableAcrossJacksonVersions":
        ["interchange.wire.nanosecond-timestamps-are-preserved"],
    J + "changeset/ContentRevisionTest.java#ContentRevisionTest.stripLayoutDoesNotMutateInput":
        ["document-tools.revision.key-order-and-positions-do-not-matter"],
    U + "changeset/contentRevision.test.ts#canonicalJson > sorts keys, drops undefined properties and keeps array order":
        ["document-tools.revision.key-order-and-positions-do-not-matter"],
    U + "changeset/contentRevision.test.ts#stripLayout > removes node positions without mutating the input":
        ["document-tools.revision.key-order-and-positions-do-not-matter"],
    U + "changeset/applyChangeSet.test.ts#applyChangeSet > reports a human-readable reason":
        ["document-tools.change-set.removeedge-on-a-missing-edge"],
    U + "changeset/applyChangeSet.test.ts#applyChangeSetChecked > applies when the base revision matches and rejects as stale otherwise":
        ["document-tools.change-set.stale-base-revision"],
    SC + "accepts every built-in config and preserves nested extensions and explicit nulls through editing":
        ["definition.config.all-built-in-configs"],
    U + "utils/workflowIo.test.ts#parseWorkflow > rejects a non-object top level":
        ["validation.boundary.malformed-root-array", "validation.boundary.malformed-root-string"],
    U + "utils/workflowIo.test.ts#parseWorkflow > accepts a valid workflow with no error-severity problems":
        ["validation.rules.valid-workflow-has-no-errors"],
    U + "utils/workflowIo.test.ts#parseWorkflow > rejects a definition missing required structural fields":
        ["validation.boundary.malformed-root-empty-object"],
    U + "utils/workflowIo.test.ts#parseWorkflow > normalizes missing config and reports the missing action type":
        ["validation.rules.null-config-is-treated-as-empty"],
})

ADAPTER_NOTE = " The JSON-observable part is shared through the listed cases."
MANUAL_MIXED.update({
    B + "rejectsRawCollectionElementsWithoutClassCastExceptions":
        "The Java model accepts raw-typed collections holding non-node objects; that typing hazard has no JSON form. "
        "The JSON analogues (a string node entry, an empty edge object) are characterized per profile." + ADAPTER_NOTE,
    B + "rejectsNonFinitePositionAndBlankEndpoints":
        "NaN coordinates have no JSON form and stay native; the blank-endpoint row is shared." + ADAPTER_NOTE,
    WB + "lays out the legitimate ID %s safely":
        "Generated layout positions are browser import presentation; validating the legitimate IDs is shared." + ADAPTER_NOTE,
    WB + "preserves explicit positions and does not mutate input during validation":
        "Input non-mutation is a native ownership guarantee; position preservation is shared." + ADAPTER_NOTE,
    WB + "normalizes optional defaults, lays out missing positions, and preserves extensions through editing":
        "Canvas editing round trips and layout are browser presentation; edge defaults and extension "
        "preservation are shared." + ADAPTER_NOTE,
    M + "NodeConfigTest.java#NodeConfigTest.sharedExampleKeepsEveryConfigAndOptionalPosition":
        "Typed NodeConfig views (typedConfig, effectiveContextKey accessors) are Java API mechanics; validity and "
        "verbatim config preservation are shared." + ADAPTER_NOTE,
    M + "NodeConfigTest.java#NodeConfigTest.adaptersPreserveWireNullsExtensionsAndDefaults":
        "Typed record equality and unmodifiable views are Java mechanics; wire null/extension preservation is "
        "shared." + ADAPTER_NOTE,
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.edgeWithoutPrimitiveFlagsDeserializesWithJackson3Defaults":
        "Position/OutputDefinition record defaults are Jackson model details; omitted edge flags defaulting is "
        "shared." + ADAPTER_NOTE,
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.nullConfigDefaultsToEmptyMap":
        "The Java accessor never returning null is native; null config behaving as empty is shared." + ADAPTER_NOTE,
    SC + "accepts every built-in config and preserves nested extensions and explicit nulls through editing":
        "Ajv JSON Schema validation and canvas editing conversion are browser mechanics; validity and config "
        "preservation through a definition round trip are shared." + ADAPTER_NOTE,
    U + "changeset/contentRevision.test.ts#stripLayout > removes node positions without mutating the input":
        "Input non-mutation is a native ownership guarantee; layout exclusion from the revision is shared." + ADAPTER_NOTE,
    J + "changeset/ContentRevisionTest.java#ContentRevisionTest.stripLayoutDoesNotMutateInput":
        "Input non-mutation is a native ownership guarantee; layout exclusion from the revision is shared." + ADAPTER_NOTE,
    U + "changeset/contentRevision.test.ts#canonicalJson > sorts keys, drops undefined properties and keeps array order":
        "Dropping JavaScript undefined properties has no JSON form; key ordering is shared." + ADAPTER_NOTE,
    U + "changeset/applyChangeSet.test.ts#applyChangeSet > reports a human-readable reason":
        "Reason text is presentation; the rejection code and op index are shared." + ADAPTER_NOTE,
    U + "utils/workflowIo.test.ts#parseWorkflow > rejects a non-object top level":
        "The parseWorkflow fatal-error result shape is browser import UX; non-object roots are shared." + ADAPTER_NOTE,
    U + "utils/workflowIo.test.ts#parseWorkflow > accepts a valid workflow with no error-severity problems":
        "The parseWorkflow result shape is browser import UX; the validity outcome is shared." + ADAPTER_NOTE,
    U + "utils/workflowIo.test.ts#parseWorkflow > rejects a definition missing required structural fields":
        "The parseWorkflow result shape is browser import UX; the structural problems are shared." + ADAPTER_NOTE,
    U + "utils/workflowIo.test.ts#parseWorkflow > normalizes missing config and reports the missing action type":
        "Import normalization output is browser UX; null config validating as empty is shared." + ADAPTER_NOTE,
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.instanceWireFormatIsStableAcrossJacksonVersions":
        "Jackson-version pinning and record equality are Java mechanics; the lowercase status text is the "
        "unshared instanceStatusSerializesAsLowerCase remainder; exact instant text through the wire is shared."
        + ADAPTER_NOTE,
})

OWNERSHIP = ("Native ownership/aliasing guarantee (deep copies, detached Jackson trees, structural sharing or "
             "object identity) with no JSON-observable form (migration matrix section 3, JsonOwnershipTest).")
JAVA_API = "Java model/builder/constructor API mechanics, not engine behavior (migration matrix section 3)."
UI_PRESENTATION = ("Browser editor or presentation helper (migration matrix section 4); not shared engine "
                   "semantics.")
MANUAL_NATIVE.update({
    **{M + "JsonOwnershipTest.java#JsonOwnershipTest." + m: OWNERSHIP for m in [
        "constructorsOwnNestedMapsListsAndNulls", "directConstructionOwnsDefinitionAndInstanceCollections",
        "jacksonTreesAreDetachedOnInputAndEveryAccessorPath", "jacksonRoundTripsKeepFieldShapesNullsAndOwnedCollections",
        "opaqueExtensionObjectsRemainHostOwnedWithoutConversion", "binaryAndPojoTreeValuesDoNotLeakMutableJsonPayloads",
        "keyIterationDoesNotCopyTreeValuesOrAllowSnapshotMutation",
        "representativeLargePayloadIsSharedAcrossUnchangedAndMergingTransitions"]},
    J + "changeset/ChangeSetConformanceTest.java#ChangeSetConformanceTest.doesNotMutateInput": OWNERSHIP,
    U + "changeset/applyChangeSet.test.ts#applyChangeSet > does not mutate its input": OWNERSHIP,
    J + "changeset/ContentRevisionTest.java#ContentRevisionTest.recordOverloadMatchesJsonOverload":
        "Java typed-record versus JsonNode overload equivalence (matrix section 3: Jackson typed-record overload).",
    J + "engine/GraphReuseTest.java#GraphReuseTest.publishesOneAnalysisAcrossConcurrentCallersAndDoesNotKeyByWorkflowId":
        "Analysis cache identity and concurrent publication (matrix section 3: weak identity caches).",
    J + "engine/GraphReuseTest.java#GraphReuseTest.reusesAnalysisOnlyForTheSameImmutableDefinition":
        "Analysis cache reuse by object identity (matrix section 3: weak identity caches); revised-definition "
        "results are covered by the topology cases.",
    J + "engine/ParallelRegionsTest.java#ParallelRegionsTest.problemsListIsUnmodifiable": JAVA_API,
    J + "engine/ParallelRegionsTest.java#ParallelRegionsTest.incomingEdgeIdsSetIsUnmodifiable": JAVA_API,
    U + "simulation/parallelRegions.test.ts#analyzeParallelRegions > returns a fresh incoming-edge set each call (no shared mutable state)":
        "Fresh Set instance per call is a JavaScript object-identity mechanic (matrix section 4: WeakMap/object identity).",
    M + "EventLookbackTest.java#EventLookbackTest.constructorRejectsInconsistentState": JAVA_API,
    M + "OutputDefinitionTest.java#OutputDefinitionTest.fullMetadataConstructorDefaultsContextKeyToNull": JAVA_API,
    M + "ReceiveEventInfoTest.java#ReceiveEventInfoTest.legacyFourArgConstructorDefaultsOutputMappingsToEmptyList": JAVA_API,
    M + "ReceiveEventInfoTest.java#ReceiveEventInfoTest.fiveArgConstructorAndNullLookbackDefaultToRunStart": JAVA_API,
    M + "NodeConfigTest.java#NodeConfigTest.perKindViewsExposeSupportedFieldsWithoutCoercion": JAVA_API,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.builderTracksActiveBranchesAndJoinArrivals": JAVA_API,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.removeActiveBranchRemovesById": JAVA_API,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.toBuilderDeepCopiesBranchState": JAVA_API,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.legacyHistoryEntryConstructorDefaultsBranchIdToNull": JAVA_API,
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.workflowHelperMethods": JAVA_API,
    B + "rejectsNonStringDeclarationMappingAndOptionKeysBeforeAdaptation":
        "Non-string map keys (42, null) have no JSON form: JSON object keys are always strings.",
    WB + "rejects nonfinite coordinates from direct callers: %s": "NaN/Infinity coordinates have no JSON form.",
    U + "changeset/contentRevision.test.ts#canonicalJson > rejects non-finite numbers": "NaN has no JSON form.",
    U + "types/workflow.contract.test.ts#public typed workflow contract > accepts positionless nodes and recursive JSON host extensions":
        "TypeScript type-level contract (compile-time checks), not runtime behavior.",
    SC + "allows missing and null config/position while rejecting malformed coordinates":
        "Structural JSON Schema (workflow-v1.schema.json) validation with Ajv; the matrix keeps the wire schema "
        "separate from semantic validation.",
    U + "changeset/applyChangeSet.test.ts#applyChangeSet > places added nodes next to positioned neighbours":
        "Browser layout placement of added nodes (matrix section 4: layout heuristics).",
    **{U + "changeset/validationDelta.test.ts#" + t: "Validation-delta presentation for the UI (matrix section 4)." for t in [
        "validationDelta > reports problems introduced and fixed, ignoring message text",
        "validationDelta edge cases > treats a severity change as one problem fixed and one introduced",
        "validationDelta edge cases > distinguishes edge targets and handles empty lists"]},
    **{U + "utils/correlationKey.test.ts#withCorrelationKeyField > " + t: "Editor form-state helper (matrix section 4)." for t in [
        "adds a correlation key when a field is set", "updates one field and preserves the other",
        "removes the key when both fields become empty"]},
    **{U + "utils/humanTaskSummary.test.ts#humanTaskSummary > " + t: UI_PRESENTATION for t in [
        "shows the recorded title and the description", "falls back to the node name for history recorded without a title",
        "omits the title when the node was not visited, and a blank description", "returns null for other node types",
        "includes the body recorded on the visit as raw text",
        "omits the body when the visit recorded none or the node was not visited",
        "includes recorded assignees and omits an empty list"]},
    U + "utils/humanTaskSummary.test.ts#parkedAssignees > uses open visits of active nodes only, combining branches without repeats":
        UI_PRESENTATION,
    U + "utils/nodeDefinition.test.ts#getNodeDefinition > lists human-task assignees as names and expressions":
        UI_PRESENTATION,
    **{U + "utils/assignees.test.ts#" + t: UI_PRESENTATION for t in [
        "assignee entries > round-trips the name %s through a valid literal", "assignee entries > keeps an empty name blank",
        "assignee entries > does not treat other expressions as names", "assignee entries > reads double-quoted literals",
        "assignee entries > shows literals with escapes Jakarta EL rejects as expressions",
        "assignee entries > shows names without quotes and expressions as authored",
        "assignee entries > ignores malformed configuration",
        "loadAssigneeSuggestions > accepts lists, functions and promises",
        "loadAssigneeSuggestions > skips malformed suggestions",
        "loadAssigneeSuggestions > yields no suggestions when the provider fails"]},
    **{U + "utils/lookback.test.ts#lookback helpers > " + t: "UI lookback choices/labels (matrix section 4)." for t in [
        "classifies values into modes", "applies modes to config", "describes the default"]},
    **{U + "utils/nodeInputs.test.ts#nodeInputRows > " + t: "UI input-row display summaries (matrix section 4)." for t in [
        "lists declared start inputs with recorded values", "lists declared start inputs without values when not visited",
        "lists recorded inputs for other nodes, including null values", "returns no rows when nothing was recorded"]},
    U + "utils/workflowIo.layout.test.ts#import layout failure boundary > reports %s layout failure as a structured problem":
        "Browser import layout failure handling (matrix section 4: layout generation).",
    **{U + "utils/workflowIo.test.ts#" + t: "Browser file import/export presentation (matrix section 4)." for t in [
        "serializeWorkflow > pretty-prints and round-trips through parseWorkflow",
        "parseWorkflow > returns a structured import error when %s throws",
        "parseWorkflow > rejects malformed JSON with a fatal error",
        "parseWorkflow > withholds the workflow when validation reports errors, surfacing the problems",
        "parseWorkflow > rejects malformed-but-shaped input with a fatal error instead of throwing",
        "workflowFileName > slugifies the workflow id", "workflowFileName > falls back to a default when id and name are empty"]},
    **{RT + "receive-event timeout editing > " + t: "Canvas editing and diff behavior (matrix section 4)." for t in [
        "round-trips isTimeout through the canvas via the timeout handle", "connecting from the timeout handle creates a timeout edge",
        "diff reports isTimeout changes"]},
})

RAW_WIRE = ("The TCK observes runtime instances through normalized checkpoints; the raw instance wire is only "
            "exchanged between adapters (interchange) and never asserted field by field, so this wire-format "
            "assertion is not yet shared. A future export-observation command could migrate it.")
#: Native records whose behavior is JSON-observable and eligible for sharing but not yet migrated.
ELIGIBLE_UNSHARED = {
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.workflowInstanceRoundTrips": RAW_WIRE,
    M + "WorkflowSerializationTest.java#WorkflowSerializationTest.instanceStatusSerializesAsLowerCase": RAW_WIRE,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.serializesActiveBranchesToJson": RAW_WIRE,
    M + "WorkflowInstanceModelTest.java#WorkflowInstanceModelTest.deserializesLegacyJsonWithoutActiveBranches":
        "Legacy wire instances without activeBranches/joinArrivals import with empty collections (Java/Python). "
        "The import command only accepts wire produced by an export, so a hand-written legacy instance needs a "
        "new interchange fixture form; retained natively until then.",
}
MANUAL_NATIVE.update(ELIGIBLE_UNSHARED)
