"""Task 19 audit dispositions for sources not covered through ``g_*`` case provenance.

``MANUAL_SHARED`` maps a native test to existing corpus cases that assert the same behavior (reviewed
against the test body, not matched by name). ``MANUAL_MIXED`` records tests whose JSON-observable part is
shared (case IDs come from provenance or ``MANUAL_SHARED``) while a residual stays native, with the reason.
``MANUAL_NATIVE`` records tests with no JSON-observable engine behavior, with the reason.
"""
J = "engine/src/test/java/io/apitomy/flow/"
U = "ui/src/"
CE = J + "engine/ConditionEvaluatorTest.java#ConditionEvaluatorTest."
EL = U + "simulation/elEvaluator.test.ts#"

MANUAL_SHARED = {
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
    CE + "nullConditionReturnsTrue": "Passes a Java null source to evaluate(); the expression command source is a "
                                     "JSON string, so a null source is a native API-boundary input.",
    EL + "evaluateCondition — parity with ConditionEvaluatorTest > null condition returns true":
        "Passes a JavaScript null source to evaluateCondition(); native API-boundary input (no JSON command form).",
}
