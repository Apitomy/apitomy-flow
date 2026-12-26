from lib import *
from g_actions import AUDIT

EC = "WorkflowEngineEventCorrelationTest"
CK = "WorkflowEngineCorrelationKeyTest"
OM = "WorkflowEngineReceiveEventOutputMappingsTest"
TO = "ReceiveEventTimeoutTest"
HT = "HumanTaskTimeoutTest"
EV = ["runtime-events-v1"]
EVR = ["runtime-events-v1", "runtime-recovery-v1"]
START_WARNING = {"code": "MISSING_START_INPUTS", "severity": "warning", "nodeId": "start", "edgeId": None, "field": None}


def problem(code, nodeId, severity="error", edgeId=None):
    return {"code": code, "severity": severity, "nodeId": nodeId, "edgeId": edgeId, "field": None}


def recv_wf(eventType, match=None, wid="w", **config):
    node = receive("wait", eventType, **({"match": match} if match is not None else {}), **config)
    return wf([start(), node, end()], [edge("e1", "start", "wait"), edge("e2", "wait", "end")], wid)


def keyed(key, match=()):
    config = {"match": list(match)}
    if key is not None:
        config["correlationKey"] = key
    return wf([start(), receive("wait", "order-shipped", **config), end()],
              [edge("e1", "start", "wait"), edge("e2", "wait", "end")])


def key(subscription, event):
    return {"subscriptionKey": subscription, "eventKey": event}


def shipped(orderId, region):
    return {"type": "order-shipped", "data": {"orderId": orderId, "region": region}}


def timeout_wf(timeout="PT1H"):
    return wf([start(), receive("recv", "payment", timeout=timeout), end("done"), end("expired")],
              [edge("e1", "start", "recv"), edge("e2", "recv", "done"), edge("t1", "recv", "expired", timeout=True)])


def task(nodeId="task", **config):
    return human(nodeId, description="d", outputs=[], **config)


def task_timeout_wf(timeout="PT1H"):
    return wf([start(), task(timeout=timeout), end("done"), end("expired")],
              [edge("e1", "start", "task"), edge("e2", "task", "done"), edge("t1", "task", "expired", timeout=True)])


def cmd_task_timeout(cid, nodeId="task"):
    return {"id": cid, "op": "timeout", "kind": "human-task", "nodeId": nodeId}


def mapping_wf(mappings, eventType="order.created"):
    return wf([start(), receive("wait", eventType, match=[], outputs=mappings), end()],
              [edge("e1", "start", "wait"), edge("e2", "wait", "end")], "wf")


def cases():
    cs = []
    # ---------------------------------------------------------------- matching
    cs.append(case(
        "events.match.by-event-type",
        EV, [cmd_start(recv_wf("pr-merged"), {}), cmd_match("same", {"type": "pr-merged"}),
             cmd_match("other", {"type": "pr-opened"}), cmd_match("extra", {"type": "pr-merged", "extra": "data"})],
        [status("start", "waiting"), eq("same", "/matched", True), eq("other", "/matched", False),
         eq("extra", "/matched", True)],
        provenance=[src(EC, "matchesEventByType"), src(EC, "matchesEventWithEmptyMatchListMatchesAnyOfType")]))
    cs.append(case(
        "events.match.expressions-compare-event-and-context",
        EV, [cmd_start(recv_wf("pr-merged", ["event.repository == context.repo", "event.pr_number == context.prNum"]),
                       {"repo": "apitomy/axiom", "prNum": 42}),
             cmd_match("match", {"type": "pr-merged", "repository": "apitomy/axiom", "pr_number": 42}),
             cmd_match("mismatch", {"type": "pr-merged", "repository": "other/repo", "pr_number": 42})],
        [eq("match", "/matched", True), eq("mismatch", "/matched", False)],
        provenance=[src(EC, "matchesEventWithELExpressions")]))
    cs.append(case(
        "events.match.nested-event-data",
        EV, [cmd_start(recv_wf("pr-merged", ["event.pull_request.number == context.prNum"]), {"prNum": 99}),
             cmd_match("match", {"type": "pr-merged", "pull_request": {"number": 99}}),
             cmd_match("mismatch", {"type": "pr-merged", "pull_request": {"number": 100}})],
        [eq("match", "/matched", True), eq("mismatch", "/matched", False)],
        provenance=[src(EC, "matchesEventWithNestedEventData")]))
    cs.append(case(
        "events.match.false-once-not-waiting",
        EV, [cmd_start(recv_wf("test"), {}), cmd_complete("complete", None), cmd_match("match", {"type": "test"}),
             cmd_match("matchNode", {"type": "test"}, "wait")],
        [status("complete", "completed"), eq("match", "/matched", False), eq("matchNode", "/matched", False)],
        provenance=[src(EC, "matchesEventReturnsFalseForNonWaiting")]))
    cs.append(case(
        "events.match.false-for-non-receive-event-node",
        EV, [cmd_start(wf([start(), human("task"), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")]), {}),
             cmd_match("match", {"type": "any"}), cmd_match("matchNode", {"type": "any"}, "task")],
        [eq("match", "/matched", False), eq("matchNode", "/matched", False)],
        provenance=[src(EC, "matchesEventReturnsFalseForNonReceiveEventNode")]))
    cs.append(case(
        "events.mapping.none-declared-does-not-merge-event-payload",
        ["routing-pending-v1"],
        [cmd_start(recv_wf("notify"), {"existing": "keep"}),
         cmd_complete("complete", None, output={"message": "hello", "sender": "system"})],
        [status("complete", "completed"), eq("complete", "/state/context", {"existing": "keep"})],
        description="Without output mappings a delivered event writes nothing to context.",
        provenance=[src(EC, "completeReceiveEventWithoutOutputsDoesNotMergeEventPayload"),
                    src(OM, "completingWithNoMappingsWritesNothingToContext")]))
    cs.append(case(
        "events.validation.non-string-event-type-is-rejected",
        ["validation-v1"],
        [{"id": "validate", "op": "validate", "workflow": recv_wf(42)}],
        [eq("validate", "/problems", [problem("INVALID_EVENT_TYPE_VALUE", "wait")])],
        provenance=[src(EC, "rejectsNonStringEventTypeBeforeStarting")]))
    cs.append(case(
        "events.validation.non-string-event-type-prevents-start",
        EV, [cmd_start(recv_wf(42), {})],
        [has("start", "/error", {"category": "validation"}), absent("start", "/state"),
         elem("start", "/problems", problem("INVALID_EVENT_TYPE_VALUE", "wait"))],
        provenance=[src(EC, "rejectsNonStringEventTypeBeforeStarting")]))
    # ---------------------------------------------------------------- correlation keys
    cs.append(case(
        "events.key.subscription-key-is-evaluated-against-context",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId")), {"orderId": "o-1"}),
             cmd_info("info", "receive-event")],
        [eq("info", "/info/subscriptionKey", "o-1")],
        provenance=[src(CK, "exposesEvaluatedSubscriptionKey")]))
    cs.append(case(
        "events.key.absent-correlation-key-yields-null-keys",
        EV, [cmd_start(keyed(None), {"orderId": "o-1"}), cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-1", "eu")}],
        [eq("info", "/info/subscriptionKey", None), eq("eventKey", "/key", None)],
        provenance=[src(CK, "subscriptionKeyIsNullWithoutCorrelationKey")]))
    cs.append(case(
        "events.key.event-key-is-evaluated-for-a-node",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId")), {"orderId": "o-1"}),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-7", "eu")},
             {"id": "missing", "op": "eventKey", "nodeId": "missing", "event": shipped("o-7", "eu")}],
        [eq("eventKey", "/key", "o-7"), eq("missing", "/key", None)],
        provenance=[src(CK, "evaluatesEventKey")]))
    cs.append(case(
        "events.key.composite-keys-by-concatenation",
        EV, [cmd_start(keyed(key("context.orderId += ':' += context.region",
                                 "event.data.orderId += ':' += event.data.region")), {"orderId": "o-1", "region": "eu"}),
             cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-1", "eu")},
             cmd_match("same", shipped("o-1", "eu")), cmd_match("other", shipped("o-1", "us"))],
        [eq("info", "/info/subscriptionKey", "o-1:eu"), eq("eventKey", "/key", "o-1:eu"),
         eq("same", "/matched", True), eq("other", "/matched", False)],
        provenance=[src(CK, "supportsCompositeKeysViaConcatenation")]))
    cs.append(case(
        "events.key.matching-requires-equal-keys",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId")), {"orderId": "o-1"}),
             cmd_match("same", shipped("o-1", "eu")), cmd_match("other", shipped("o-2", "eu")),
             cmd_match("keyless", {"type": "order-shipped"})],
        [eq("same", "/matched", True), eq("other", "/matched", False), eq("keyless", "/matched", False)],
        provenance=[src(CK, "matchesEventRequiresEqualKeys")]))
    cs.append(case(
        "events.key.match-expressions-still-filter",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId"), ["event.data.region == 'eu'"]),
                       {"orderId": "o-1"}),
             cmd_match("eu", shipped("o-1", "eu")), cmd_match("us", shipped("o-1", "us"))],
        [eq("eu", "/matched", True), eq("us", "/matched", False)],
        provenance=[src(CK, "matchExpressionsStillApplyAsExtraFilter")]))
    cs.append(case(
        "events.key.null-keys-never-match",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.missing")), {}), cmd_info("info", "receive-event"),
             cmd_match("match", shipped("o-1", "eu"))],
        [eq("info", "/info/subscriptionKey", None), eq("match", "/matched", False)],
        provenance=[src(CK, "nullSubscriptionKeyNeverMatches")]))
    cs.append(case(
        "events.key.failing-key-expression-yields-null-and-no-match",
        EV, [cmd_start(keyed(key("'k-' += context.orderId", "'k-' += event.data.missing")), {"orderId": "o-1"}),
             cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-1", "eu")},
             cmd_match("match", shipped("o-1", "eu"))],
        [eq("info", "/info/subscriptionKey", "k-o-1"), eq("eventKey", "/key", None), eq("match", "/matched", False)],
        description="A correlation key expression that fails at evaluation yields a null key and never matches.",
        provenance=[src(CK, "evaluatesEventKey"), src(CK, "nullSubscriptionKeyNeverMatches")]))
    cs.append(case(
        "events.key.integer-keys-normalize-to-text",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId")), {"orderId": 7}),
             cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped(7, "eu")},
             cmd_match("number", shipped(7, "eu")), cmd_match("text", shipped("7", "eu")),
             cmd_match("other", shipped(8, "eu"))],
        [eq("info", "/info/subscriptionKey", "7"), eq("eventKey", "/key", "7"), eq("number", "/matched", True),
         eq("text", "/matched", True), eq("other", "/matched", False)],
        description="Scalar keys compare by their text form, so an integer key equals the same digits as a string.",
        provenance=[src(CK, "matchesEventRequiresEqualKeys")]))
    big = 1234567890123456789
    cs.append(case(
        "events.key.large-integer-keys-are-exact",
        EV, [cmd_start(keyed(key("context.orderId", "event.data.orderId")), {"orderId": big}),
             cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped(big + 1, "eu")},
             {"id": "above64Bits", "op": "eventKey", "nodeId": "wait", "event": shipped(2**64 + 1, "eu")},
             cmd_match("same", shipped(big, "eu")), cmd_match("text", shipped(str(big), "eu")),
             cmd_match("other", shipped(big + 1, "eu"))],
        [eq("info", "/info/subscriptionKey", str(big)), eq("eventKey", "/key", str(big + 1)),
         eq("above64Bits", "/key", str(2**64 + 1)), eq("same", "/matched", True),
         eq("text", "/matched", True), eq("other", "/matched", False)],
        description="Integers above 2^53 keep every digit in a key, so two IDs that round to the same binary64 "
                    "number do not match.",
        provenance=[src(CK, "matchesEventRequiresEqualKeys")]))
    cs.append(case(
        "events.match.large-integers-compare-exactly",
        EV, [cmd_start(recv_wf("order", ["event.id == context.id", "!(event.id < context.id)",
                                         "event.id >= context.id", f"event.id == {big}"]), {"id": big}),
             cmd_match("same", {"type": "order", "id": big}), cmd_match("text", {"type": "order", "id": str(big)}),
             cmd_match("other", {"type": "order", "id": big + 1}),
             cmd_match("otherText", {"type": "order", "id": str(big + 1)})],
        [eq("same", "/matched", True), eq("text", "/matched", True), eq("other", "/matched", False),
         eq("otherText", "/matched", False)],
        description="Integers above 2^53 compare exactly with each other, with whole-number text and with literals.",
        provenance=[src(EC, "matchesEventWithELExpressions")]))
    cs.append(case(
        "events.key.event-key-cannot-read-context",
        EV, [cmd_start(keyed(key("context.orderId", "context.orderId")), {"orderId": "o-1"}),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-1", "eu")},
             cmd_match("match", shipped("o-1", "eu"))],
        [eq("eventKey", "/key", None), eq("match", "/matched", False)],
        description="The event key is evaluated with an empty context: only the event is in scope.",
        provenance=[src(CK, "evaluatesEventKey")]))
    cs.append(case(
        "events.match.non-string-event-type-never-matches",
        EV, [cmd_start(recv_wf("1"), {}), cmd_match("number", {"type": 1}), cmd_match("text", {"type": "1"}),
             cmd_match("missing", {"other": "1"})],
        [eq("number", "/matched", False), eq("text", "/matched", True), eq("missing", "/matched", False)],
        description="The event type must be a string equal to the configured type; no coercion is applied.",
        provenance=[src(EC, "matchesEventByType")]))
    cs.append(case(
        "events.match.numeric-text",
        EV, [cmd_start(recv_wf("order", ["event.amount >= 100"]), {}),
             cmd_match("over", {"type": "order", "amount": "149.95"}),
             cmd_match("under", {"type": "order", "amount": "99.95"})],
        [eq("over", "/matched", True), eq("under", "/matched", False)],
        description="A match expression compares decimal text with a whole number as numbers.",
        provenance=[src(EC, "matchesEventWithELExpressions")]))
    cs.append(case(
        "events.match.absent-object-reads-as-null",
        EV, [cmd_start(recv_wf("pr", ["event.pull_request.merged != true"]), {}), cmd_match("absent", {"type": "pr"}),
             cmd_match("null", {"type": "pr", "pull_request": None}),
             cmd_match("open", {"type": "pr", "pull_request": {"merged": False}}),
             cmd_match("merged", {"type": "pr", "pull_request": {"merged": True}})],
        [eq("absent", "/matched", True), eq("null", "/matched", True), eq("open", "/matched", True),
         eq("merged", "/matched", False)],
        description="A match expression reading a field of an absent or null event object compares null.",
        provenance=[src(EC, "matchesEventWithELExpressions")]))
    cs.append(case(
        "events.mapping.absent-object-reads-as-null",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "city", "expression": "event.address.city"}]), {}),
         cmd_complete("complete", None, output={"type": "order.created"})],
        [status("complete", "completed"), eq("complete", "/state/context", {"city": None})],
        description="An output mapping reading a field of an absent event object writes null.",
        provenance=["engine-java/src/main/java/io/apitomy/flow/engine/NodeValueResolver.java:135 (output mappings)"]))
    cs.append(case(
        "events.match.empty-and-length",
        EV, [cmd_start(recv_wf("t", ["empty event.findings", "event.labels.length == 1"]), {}),
             cmd_match("match", {"type": "t", "findings": [], "labels": ["a"]}),
             cmd_match("findings", {"type": "t", "findings": [1], "labels": ["a"]}),
             cmd_match("labels", {"type": "t", "findings": [], "labels": []})],
        [eq("match", "/matched", True), eq("findings", "/matched", False), eq("labels", "/matched", False)],
        description="Match expressions can test the size of event arrays."))
    cs.append(case(
        "events.match.failing-match-expression-is-no-match",
        EV, [cmd_start(recv_wf("t", ["('a' += event.missing) == 'a'"]), {}), cmd_match("match", {"type": "t"})],
        [eq("match", "/matched", False)],
        description="A match expression that fails at evaluation makes the event a non-match.",
        provenance=[src(EC, "matchesEventWithELExpressions")]))
    cs.append(case(
        "events.match.unsupported-syntax-is-no-match",
        EV, [cmd_start(recv_wf("t", ["event.name.length() > 0"]), {}), cmd_match("match", {"type": "t", "name": "n"})],
        [status("start", "waiting"), eq("match", "/matched", False)],
        description="A match expression outside the expression subset fails like any other match expression."))
    cs.append(case(
        "events.key.unsupported-syntax-yields-null-and-no-match",
        EV, [cmd_start(keyed(key("context.orderId.trim()", "event.data.orderId.trim()")), {"orderId": "o-1"}),
             cmd_info("info", "receive-event"),
             {"id": "eventKey", "op": "eventKey", "nodeId": "wait", "event": shipped("o-1", "eu")},
             cmd_match("match", shipped("o-1", "eu"))],
        [eq("info", "/info/subscriptionKey", None), eq("eventKey", "/key", None), eq("match", "/matched", False)],
        description="Correlation key expressions outside the expression subset yield null keys."))
    for name, k, problems, method in [
            ("missing-event-expression", key("context.orderId", None),
             [problem("MISSING_CORRELATION_KEY_EXPRESSION", "wait"), START_WARNING], "validatorRequiresBothExpressions"),
            ("unparseable-expression", key("context.orderId ==", "event.data.orderId"),
             [problem("INVALID_CORRELATION_KEY_EXPRESSION", "wait"), START_WARNING], "validatorRejectsUnparseableExpressions"),
            ("valid-key", key("context.orderId", "event.data.orderId"), [START_WARNING], "validatorAcceptsValidKey"),
            ("non-object-key", "context.orderId", [problem("INVALID_CORRELATION_KEY", "wait")], "shapeRejectsNonObjectKey")]:
        workflow = keyed(k)
        if name == "missing-event-expression":
            workflow["nodes"][1]["config"]["correlationKey"] = {"subscriptionKey": "context.orderId"}
        cs.append(case(
            f"events.validation.correlation-key-{name}",
            ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": workflow}],
            [eq("validate", "/problems", problems)],
            provenance=[src(CK, method)]))
    # ---------------------------------------------------------------- lookback / info metadata
    cs.append(case(
        "events.info.output-mappings-and-default-run-start-lookback",
        EV, [cmd_start(mapping_wf([{"contextKey": "orderId", "expression": "event.payload.id"}]), {}),
             cmd_info("info", "receive-event")],
        [eq("info", "/info", {"nodeId": "wait", "nodeName": "wait", "eventType": "order.created",
                              "matchExpressions": [], "outputMappings": [{"contextKey": "orderId",
                                                                          "expression": "event.payload.id"}],
                              "lookback": {"mode": "run-start", "duration": None}, "subscriptionKey": None,
                              "timeout": None})],
        provenance=[src(OM, "getReceiveEventInfoParsesOutputMappings")]))
    cs.append(case(
        "events.info.no-output-mappings",
        EV, [cmd_start(recv_wf("order.created"), {}), cmd_info("info", "receive-event")],
        [eq("info", "/info/outputMappings", []), eq("info", "/info/lookback", {"mode": "run-start", "duration": None})],
        provenance=[src(OM, "getReceiveEventInfoReturnsEmptyOutputMappingsWhenNoneDeclared")]))
    for lookback, expected, method in [("PT10M", {"mode": "duration", "duration": "PT10M"},
                                        "getReceiveEventInfoExposesParsedLookback"),
                                       ("none", {"mode": "none", "duration": None}, "getReceiveEventInfoExposesNoneLookback")]:
        cs.append(case(
            f"events.info.lookback-{lookback.lower()}",
            EV, [cmd_start(recv_wf("order.created", lookback=lookback), {}), cmd_info("info", "receive-event")],
            [eq("info", "/info/lookback", expected)],
            provenance=[src(OM, method)]))
    # ---------------------------------------------------------------- output mappings at delivery
    cs.append(case(
        "events.mapping.event-expression-stores-whole-payload",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "event", "expression": "event"}]), {}),
         cmd_complete("complete", "wait", output={"orderId": "ord-42"})],
        [eq("complete", "/state/context", {"event": {"orderId": "ord-42"}})],
        provenance=[src(OM, "eventToEventMappingStoresWholePayloadUnderEvent")]))
    cs.append(case(
        "events.mapping.only-mapped-keys-are-stored",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "orderId", "expression": "event.payload.id"}]), {}),
         cmd_complete("complete", "wait", output={"payload": {"id": "ord-42"}, "storeId": "s1"})],
        [status("complete", "completed"), eq("complete", "/state/context", {"orderId": "ord-42"}),
         eq("complete", "/state/history/1/output", {"orderId": "ord-42"})],
        provenance=[src(OM, "completingWithMappingsStoresOnlyMappedContextKeys")]))
    cs.append(case(
        "events.mapping.expression-reads-existing-context",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "region", "expression": "context.defaultRegion"}]),
                   {"defaultRegion": "us-east"}),
         cmd_complete("complete", "wait", output={"orderId": "ord-42"})],
        [eq("complete", "/state/context", {"defaultRegion": "us-east", "region": "us-east"})],
        provenance=[src(OM, "mappingExpressionCanReferenceExistingContext")]))
    cs.append(case(
        "events.mapping.same-type-nodes-use-distinct-keys",
        ["routing-pending-v1"],
        [cmd_start(wf([start(), receive("first", "order.created", match=[], outputs=[{"contextKey": "firstOrderId", "expression": "event.id"}]),
                       receive("second", "order.created", match=[], outputs=[{"contextKey": "secondOrderId", "expression": "event.id"}]), end()],
                      [edge("e1", "start", "first"), edge("e2", "first", "second"), edge("e3", "second", "end")], "wf"), {}),
         cmd_complete("first", "first", output={"id": "A"}), cmd_complete("second", "second", output={"id": "B"})],
        [eq("first", "/state/context", {"firstOrderId": "A"}),
         eq("second", "/state/context", {"firstOrderId": "A", "secondOrderId": "B"})],
        provenance=[src(OM, "twoReceiveEventNodesOfTheSameTypeDoNotCollideWithDistinctContextKeys")]))
    cs.append(case(
        "events.mapping.null-result-is-stored",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "orderId", "expression": "event.id"}]), {}),
         cmd_complete("complete", "wait", output={"other": "x"})],
        [status("complete", "completed"), eq("complete", "/state/context", {"orderId": None})],
        provenance=[src(OM, "mappingExpressionResolvingToNullIsStoredInContextWithoutCrashing")]))
    cs.append(case(
        "events.mapping.all-mappings-read-pre-merge-context",
        ["routing-pending-v1"],
        [cmd_start(mapping_wf([{"contextKey": "total", "expression": "event.amount + context.total"},
                               {"contextKey": "previous", "expression": "context.total"}]), {"total": 10}),
         cmd_complete("complete", "wait", output={"amount": 5})],
        [eq("complete", "/state/context", {"total": 15, "previous": 10})],
        description="A later mapping sees the context as it was before this delivery, not an earlier mapping's result."))
    cs.append(case(
        "events.mapping.later-error-leaves-no-partial-merge",
        EVR, [cmd_start(mapping_wf([{"contextKey": "first", "expression": "event.id"},
                                    {"contextKey": "total", "expression": "event.amount + 1"}]), {"existing": True}),
              cmd_complete("complete", "wait", output={"id": "A", "amount": "not-a-number"})],
        flat(status("complete", "failed"), eq("complete", "/state/context", {"existing": True}),
             eq("complete", "/state/history/1/completed", False), eq("complete", "/state/history/1/output", None),
             length("complete", "/recoveryCalls", 1),
             rcall("complete", 0, phase="output-mapping", nodeId="wait", field="total", expression="event.amount + 1",
                   handlerNodeId="wait", resultStatus="completed", hasCause=True, causeCategory="engine", response="fail")),
        description="Mapping is atomic: an error in a later mapping merges nothing and reaches the handler once.",
        host={"recovery": script(resolution("fail"))},
        provenance=[src(OM, "mappingEvaluationFailureRoutesThroughErrorHandlerInsteadOfThrowing")]))
    cs.append(case(
        "events.validation.non-string-mapping-expression-prevents-start",
        EV, [cmd_start(mapping_wf([{"contextKey": "answer", "expression": 42}]), {})],
        [has("start", "/error", {"category": "validation"}), absent("start", "/state"),
         elem("start", "/problems", problem("MISSING_OUTPUT_EXPRESSION", "wait"))],
        provenance=[src(OM, "rejectsNonStringMappingExpressionBeforeStarting")]))
    cs += timeout_cases()
    cs += human_timeout_cases()
    cs += fork_timeout_cases()
    return cs


PROBLEMS = {
    "missing-timeout-edge": [problem("MISSING_TIMEOUT_EDGE", "recv"), START_WARNING],
    "multiple-timeout-edges": [problem("MULTIPLE_TIMEOUT_EDGES", "recv"), START_WARNING],
    "missing-event-edge": [problem("MISSING_EVENT_EDGE", "recv"), START_WARNING],
    "timeout-edge-without-timeout": [problem("INVALID_TIMEOUT_EDGE", None, edgeId="t1"), START_WARNING],
    "timeout-edge-from-start": [problem("INVALID_TIMEOUT_EDGE", None, edgeId="t1"), START_WARNING],
}


def timeout_cases():
    cs = []
    paid = {"paid": True}
    cs.append(case(
        "events.timeout.info-exposes-configured-timeout",
        EV, [cmd_start(timeout_wf(), {}), cmd_info("info", "receive-event", "recv")],
        [eq("info", "/info/timeout", "PT1H"), eq("info", "/info/nodeId", "recv")],
        provenance=[src(TO, "receiveEventInfoExposesTimeout")]))
    cs.append(case(
        "events.timeout.info-timeout-null-when-unconfigured",
        EV, [cmd_start(wf([start(), receive("recv", "payment"), end()], [edge("e1", "start", "recv"), edge("e2", "recv", "end")]), {}),
             cmd_info("info", "receive-event", "recv")],
        [eq("info", "/info/timeout", None)],
        provenance=[src(TO, "receiveEventInfoTimeoutIsNullWhenNotConfigured")]))
    cs.append(case(
        "events.timeout.event-delivery-follows-normal-edge",
        ["routing-pending-v1"],
        [cmd_start(timeout_wf(), {}), cmd_complete("deliver", "recv", output=paid)],
        flat(status("deliver", "completed"), eq("deliver", "/state/currentNodeId", "done"),
             visits("deliver", ["start", "recv", "done"]), eq("deliver", "/state/history/2/edgeId", "e2")),
        provenance=[src(TO, "eventDeliveryFollowsNormalEdgeNotTimeoutEdge")]))
    cs.append(case(
        "events.timeout.timeout-follows-timeout-edge",
        EV + ["runtime-host-v1"],
        [cmd_start(timeout_wf(), {}), {"id": "timeout", "op": "timeout", "nodeId": "recv"}],
        flat(status("timeout", "completed"), eq("timeout", "/state/currentNodeId", "expired"),
             eq("timeout", "/state/context", {}), visits("timeout", ["start", "recv", "expired"]),
             eq("timeout", "/state/history/1/completed", True), eq("timeout", "/state/history/2/edgeId", "t1"),
             eq("start", "/callbacks", [
                 {"listener": "audit", "callback": "workflowStarted", "status": "running"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "start"},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "e1"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "recv"}]),
             eq("timeout", "/state/history/1/output", {}),
             eq("timeout", "/callbacks", [
                 {"listener": "audit", "callback": "nodeCompleted", "status": "running", "nodeId": "recv",
                  "resultStatus": "completed", "output": {}},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "t1"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "expired"},
                 {"listener": "audit", "callback": "workflowCompleted", "status": "completed"}])),
        description="A timeout completes the parked activation with an empty result (nodeCompleted fires), then follows only the timeout edge; nothing is merged.",
        host={"listeners": AUDIT},
        provenance=[src(TO, "timeoutFollowsTimeoutEdge")]))
    cs.append(case(
        "events.timeout.stale-timeout-after-delivery-is-a-no-op",
        EV + ["runtime-host-v1"],
        [cmd_start(timeout_wf(), {}), cmd_complete("deliver", "recv", output=paid),
         {"id": "timeout", "op": "timeout", "nodeId": "recv"}],
        flat(status("timeout", "completed"), eq("timeout", "/state/currentNodeId", "done"),
             visits("timeout", ["start", "recv", "done"]), eq("timeout", "/callbacks", [])),
        host={"listeners": AUDIT},
        provenance=[src(TO, "timeoutAfterEventDeliveryIsNoOp")]))
    cs.append(case(
        "events.timeout.non-parked-unknown-or-cancelled-node-is-a-no-op",
        EV + ["runtime-host-v1"],
        [cmd_start(timeout_wf(), {}), {"id": "done", "op": "timeout", "nodeId": "done"},
         {"id": "missing", "op": "timeout", "nodeId": "missing"}, {"id": "cancel", "op": "cancel"},
         {"id": "cancelled", "op": "timeout", "nodeId": "recv"}],
        flat(status("done", "waiting"), branches("done", [("root", "recv")]), visits("done", ["start", "recv"]),
             eq("done", "/callbacks", []),
             status("missing", "waiting"), branches("missing", [("root", "recv")]), eq("missing", "/callbacks", []),
             status("cancelled", "cancelled"), visits("cancelled", ["start", "recv"]), eq("cancelled", "/callbacks", [])),
        host={"listeners": AUDIT},
        provenance=[src(TO, "timeoutForNonParkedOrUnknownNodeIsNoOp")]))
    cs.append(case(
        "events.timeout.parked-wait-node-is-a-no-op",
        EV, [cmd_start(wf([start(), wait("delay", "PT1M"), end()], [edge("e1", "start", "delay"), edge("e2", "delay", "end")]), {}),
             {"id": "timeout", "op": "timeout", "nodeId": "delay"}],
        flat(status("timeout", "waiting"), branches("timeout", [("root", "delay")]), visits("timeout", ["start", "delay"]),
             eq("timeout", "/state/history/1/completed", False)),
        provenance=[src(TO, "timeoutForNonReceiveEventParkedNodeIsNoOp")]))
    cs.append(case(
        "events.timeout.parked-node-without-timeout-edge-is-an-invalid-call",
        EV, [cmd_start(wf([start(), receive("recv", "payment"), end()], [edge("e1", "start", "recv"), edge("e2", "recv", "end")]), {}),
             {"id": "timeout", "op": "timeout", "nodeId": "recv"}],
        [has("timeout", "/error", {"category": "invalid-call"}), absent("timeout", "/state")],
        provenance=[src(TO, "timeoutOnParkedNodeWithoutTimeoutEdgeThrows")]))
    par = wf([start(), receive("recv", "payment", timeout="PT5M"), wait("delay", "PT1M"), human("onTime"), human("late"),
              action("merge", "noop"), action("join", "noop"), end()],
             [edge("f1", "start", "recv"), edge("f2", "start", "delay"), edge("r1", "recv", "onTime"),
              edge("rt", "recv", "late", timeout=True), edge("o1", "onTime", "merge"), edge("l1", "late", "merge"),
              edge("m1", "merge", "join"), edge("d1", "delay", "join"), edge("j1", "join", "end")])
    cs.append(case(
        "events.timeout.parallel-branch-timeout-leaves-sibling-parked",
        EV + ["runtime-host-v1", "parallel-v1"],
        [cmd_start(par, {}), cmd_info("info", "receive-event"),
         {"id": "timeout", "op": "timeout", "nodeId": "recv"}, cmd_info("recvInfo", "receive-event", "recv"),
         {"id": "stale", "op": "timeout", "nodeId": "recv"},
         cmd_complete("late", "late", output=paid), cmd_complete("delay", "delay", output=paid)],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", None),
             branches("start", [("root.0", "recv"), ("root.1", "delay")]), eq("info", "/info/timeout", "PT5M"),
             status("timeout", "waiting"), branches("timeout", [("root.1", "delay"), ("root.0", "late")]),
             eq("recvInfo", "/info", None), status("stale", "waiting"),
             branches("stale", [("root.1", "delay"), ("root.0", "late")]), calls("stale", 0),
             status("late", "waiting"), eq("late", "/state/joinArrivals", {"join": ["m1"]}), calls("late", 1),
             status("delay", "completed"), noelem("delay", "/state/history", {"nodeId": "onTime"}),
             eq("delay", "/state/joinArrivals", {})),
        host={"executors": {"noop": script(result("completed", {}), repeatLast=True)}},
        provenance=[src(TO, "timeoutInsideParallelBranchLeavesSiblingParked")]))
    con = wf([start(), receive("a", "evA", timeout="PT1M"),
              receive("b", "evB", timeout="PT2M", outputs=[{"contextKey": "paid", "expression": "event.paid"}]),
              action("aMerge", "noop"), action("bMerge", "noop"), action("join", "noop"), end()],
             [edge("f1", "start", "a"), edge("f2", "start", "b"), edge("a1", "a", "aMerge"),
              edge("at", "a", "aMerge", timeout=True), edge("b1", "b", "bMerge"), edge("bt", "b", "bMerge", timeout=True),
              edge("am", "aMerge", "join"), edge("bm", "bMerge", "join"), edge("j1", "join", "end")])
    cs.append(case(
        "events.timeout.concurrent-timeouts-are-independent",
        EV + ["runtime-host-v1", "parallel-v1"],
        [cmd_start(con, {}),
         {"id": "timeoutA", "op": "timeout", "nodeId": "a"}, cmd_info("infoB", "receive-event", "b"),
         cmd_complete("deliverB", "b", output=paid)],
        flat(status("start", "waiting"), status("timeoutA", "waiting"),
             branches("timeoutA", [("root.1", "b")]), eq("timeoutA", "/state/joinArrivals", {"join": ["am"]}),
             eq("timeoutA", "/state/history/2/edgeId", "f2"), eq("infoB", "/info/timeout", "PT2M"),
             status("deliverB", "completed"), eq("deliverB", "/state/context", {"paid": True})),
        host={"executors": {"noop": script(result("completed", {}), repeatLast=True)}},
        provenance=[src(TO, "timeoutsOnConcurrentReceiveEventsAreIndependent")]))
    loop = wf([start(), receive("recv", "payment", timeout="PT10M"), human("retry"), end("done")],
              [edge("e1", "start", "recv"), edge("e2", "recv", "done"), edge("t1", "recv", "retry", timeout=True),
               edge("e3", "retry", "recv")])
    program = [cmd_start(loop, {})]
    assertions = [status("start", "waiting")]
    for p in range(3):
        program += [cmd_info(f"info{p}", "receive-event", "recv"), {"id": f"timeout{p}", "op": "timeout", "nodeId": "recv"},
                    {"id": f"stale{p}", "op": "timeout", "nodeId": "recv"}, cmd_complete(f"retry{p}", "retry")]
        assertions += [eq(f"info{p}", "/info/nodeId", "recv"), eq(f"timeout{p}", "/state/currentNodeId", "retry"),
                       eq(f"stale{p}", "/state/currentNodeId", "retry"),
                       length(f"stale{p}", "/state/history", 3 + 2 * p), eq(f"retry{p}", "/state/currentNodeId", "recv")]
    program.append(cmd_complete("deliver", "recv", output=paid))
    assertions += flat(status("deliver", "completed"),
                       visits("deliver", ["start", "recv", "retry", "recv", "retry", "recv", "retry", "recv", "done"]),
                       eq("deliver", "/state/history/2/edgeId", "t1"), eq("deliver", "/state/history/3/edgeId", "e3"),
                       eq("deliver", "/state/history/8/edgeId", "e2"))
    cs.append(case(
        "events.timeout.loop-re-entry-times-out-only-the-current-activation",
        EV, program, assertions,
        description="Each loop visit to the receive-event node is a new activation; a stale timer while the branch is elsewhere is a no-op.",
        provenance=[src(TO, "timeoutInsideLoopOnlyAffectsCurrentActivation")]))
    cs.append(case(
        "events.timeout.stale-delivery-after-timeout-is-an-invalid-call",
        EV, [cmd_start(loop, {}), {"id": "timeout", "op": "timeout", "nodeId": "recv"},
             cmd_complete("stale", "recv", output=paid), cmd_match("match", {"type": "payment"}, "recv")],
        [eq("timeout", "/state/currentNodeId", "retry"), has("stale", "/error", {"category": "invalid-call"}),
         absent("stale", "/state"), eq("match", "/matched", False)],
        description="Once a timeout has moved the branch on, a late event delivery for that node is rejected and no longer matches."))
    # ---------------------------------------------------------------- validation / topology / wire
    cs.append(case(
        "events.timeout.valid-configuration-has-no-timeout-problems",
        ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": timeout_wf()}],
        [eq("validate", "/problems", [START_WARNING])],
        provenance=[src(TO, "validWorkflowHasNoTimeoutProblems")]))
    for bad in ["PT0S", "P0D", "-PT1M", "P1M", "soon"]:
        cs.append(case(
            f"events.timeout.invalid-duration-{bad.lower().replace('-', 'negative-')}",
            ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": timeout_wf(bad)}],
            [eq("validate", "/problems", [problem("INVALID_RECEIVE_EVENT_TIMEOUT", "recv"), START_WARNING])],
            provenance=[src(TO, "invalidAndNonPositiveTimeoutsAreRejected")]))
    nonstring = wf([start(), receive("recv", "payment", timeout=5), end("done")],
                   [edge("e1", "start", "recv"), edge("e2", "recv", "done")])
    cs.append(case(
        "events.timeout.non-string-timeout-is-a-shape-error",
        ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": nonstring}],
        [elem("validate", "/problems", problem("INVALID_RECEIVE_EVENT_TIMEOUT", "recv"))],
        provenance=[src(TO, "nonStringTimeoutIsAShapeError")]))
    missing = wf([start(), receive("recv", "payment", timeout="PT1H"), end("done")],
                 [edge("e1", "start", "recv"), edge("e2", "recv", "done")])
    multiple = wf([start(), receive("recv", "payment", timeout="PT1H"), end("done"), end("a"), end("b")],
                  [edge("e1", "start", "recv"), edge("e2", "recv", "done"), edge("t1", "recv", "a", timeout=True),
                   edge("t2", "recv", "b", timeout=True)])
    only = wf([start(), receive("recv", "payment", timeout="PT1H"), end("a")],
              [edge("e1", "start", "recv"), edge("t1", "recv", "a", timeout=True)])
    no_timeout = wf([start(), receive("recv", "payment"), end("done"), end("a")],
                    [edge("e1", "start", "recv"), edge("e2", "recv", "done"), edge("t1", "recv", "a", timeout=True)])
    from_start = wf([start(), end("done"), end("a")],
                    [edge("e1", "start", "done"), edge("t1", "start", "a", timeout=True)])
    for name, workflow, code, method in [
            ("missing-timeout-edge", missing, "MISSING_TIMEOUT_EDGE", "timeoutRequiresExactlyOneTimeoutEdge"),
            ("multiple-timeout-edges", multiple, "MULTIPLE_TIMEOUT_EDGES", "timeoutRequiresExactlyOneTimeoutEdge"),
            ("missing-event-edge", only, "MISSING_EVENT_EDGE", "timeoutRequiresExactlyOneTimeoutEdge"),
            ("timeout-edge-without-timeout", no_timeout, "INVALID_TIMEOUT_EDGE", "timeoutEdgeFromInvalidSourceIsRejected"),
            ("timeout-edge-from-start", from_start, "INVALID_TIMEOUT_EDGE", "timeoutEdgeFromInvalidSourceIsRejected")]:
        cs.append(case(
            f"events.timeout.validation-{name}",
            ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": workflow}],
            [eq("validate", "/problems", PROBLEMS[name])],
            provenance=[src(TO, method)]))
    cs.append(case(
        "events.timeout.receive-event-with-timeout-is-not-a-fork",
        ["parallel-v1"], [{"id": "topology", "op": "topology", "workflow": timeout_wf()}],
        [eq("topology", "/topology", {"forks": [], "joins": [], "joinArrivals": {}, "problems": []})],
        provenance=[src(TO, "receiveEventWithTimeoutIsNotTreatedAsFork")]))
    cs.append(case(
        "events.timeout.timeout-edge-round-trips",
        ["definition-v1"], [{"id": "roundTrip", "op": "definitionRoundTrip", "workflow": timeout_wf()}],
        [eq("roundTrip", "/document/edges/2/isTimeout", True), absent("roundTrip", "/document/edges/0/isTimeout"),
         eq("roundTrip", "/document/nodes/1/config/timeout", "PT1H")],
        provenance=[src(TO, "timeoutEdgeRoundTripsThroughJson")]))
    return cs


def fork_timeout_cases():
    """Timeout edges of forks that leave the fork's region are valid and complete normally."""
    cs = []
    region = [human(i) for i in ("a", "b", "inner")]
    inner = [edge("fa", "f", "a"), edge("fb", "f", "b", priority=1), edge("ai", "a", "inner"), edge("bi", "b", "inner")]
    timed = {"human-task": task("f", timeout="PT1H"), "receive-event": receive("f", "paid", timeout="PT1H")}
    for kind, fork in timed.items():
        past = wf([start(), fork, *region, human("after"), end()],
                  [edge("s", "start", "f"), *inner, edge("t", "f", "after", timeout=True), edge("ia", "inner", "after"),
                   edge("ae", "after", "end")])
        cs.append(case(
            f"events.fork-timeout.{kind}-timeout-past-the-join-completes",
            EV + ["parallel-v1"],
            [cmd_start(past, {}), {"id": "timeout", "op": "timeout", "kind": kind, "nodeId": "f"},
             cmd_complete("after", "after")],
            flat(branches("timeout", [("root", "after")]), eq("timeout", "/state/joinArrivals", {}),
                 status("after", "completed"), visits("after", ["start", "f", "after", "end"]))))
        nested = wf([start(), human("outer"), fork, *region, human("merge"), human("sibling"), human("join"), end()],
                    [edge("s", "start", "outer"), edge("of", "outer", "f"), edge("os", "outer", "sibling", priority=1),
                     *inner, edge("t", "f", "merge", timeout=True), edge("im", "inner", "merge"),
                     edge("mj", "merge", "join"), edge("sj", "sibling", "join"), edge("je", "join", "end")])
        cs.append(case(
            f"events.fork-timeout.nested-{kind}-timeout-into-the-outer-branch-completes",
            EV + ["parallel-v1"],
            [cmd_start(nested, {}), cmd_complete("outer", "outer"),
             {"id": "timeout", "op": "timeout", "kind": kind, "nodeId": "f"}, cmd_complete("merge", "merge"),
             cmd_complete("sibling", "sibling"), cmd_complete("join", "join")],
            flat(status("timeout", "waiting"), eq("merge", "/state/joinArrivals", {"join": ["mj"]}),
                 eq("sibling", "/state/currentNodeId", "join"), eq("sibling", "/state/joinArrivals", {}),
                 status("join", "completed"), noelem("join", "/state/history", {"nodeId": "inner"})),
            description="An inner fork's timeout edge may rejoin the enclosing branch: the outer join still gets one arrival per branch."))
    return cs


def human_timeout_cases():
    """Human-task timeouts: same host contract as receive-event timeouts, through the human-task call."""
    cs = []
    approved = {"approved": True}
    cs.append(case(
        "events.human-timeout.info-exposes-configured-timeout",
        EV, [cmd_start(task_timeout_wf("P1D"), {}), cmd_info("info", "human-task", "task")],
        [eq("info", "/info/timeout", "PT24H"), eq("info", "/info/nodeId", "task")],
        provenance=[src(HT, "humanTaskInfoExposesTimeout")]))
    untimed = wf([start(), task(), end()], [edge("e1", "start", "task"), edge("e2", "task", "end")])
    cs.append(case(
        "events.human-timeout.info-timeout-null-when-unconfigured",
        EV, [cmd_start(untimed, {}), cmd_info("info", "human-task", "task")],
        [eq("info", "/info/timeout", None)],
        provenance=[src(HT, "humanTaskInfoTimeoutIsNullWhenNotConfigured")]))
    cs.append(case(
        "events.human-timeout.completion-follows-normal-edge",
        ["routing-pending-v1"],
        [cmd_start(task_timeout_wf(), {}), cmd_complete("complete", "task", output=approved)],
        flat(status("complete", "completed"), eq("complete", "/state/currentNodeId", "done"),
             visits("complete", ["start", "task", "done"]), eq("complete", "/state/history/2/edgeId", "e2")),
        provenance=[src(HT, "completionFollowsNormalEdge")]))
    cs.append(case(
        "events.human-timeout.timeout-before-completion-follows-timeout-edge",
        EV + ["runtime-host-v1"],
        [cmd_start(task_timeout_wf(), {"id": 7}), cmd_task_timeout("timeout"),
         cmd_complete("late", "task", output=approved)],
        flat(status("timeout", "completed"), eq("timeout", "/state/currentNodeId", "expired"),
             eq("timeout", "/state/context", {"id": 7}), visits("timeout", ["start", "task", "expired"]),
             eq("timeout", "/state/history/1/completed", True), eq("timeout", "/state/history/1/output", {}),
             eq("timeout", "/state/history/2/edgeId", "t1"),
             eq("timeout", "/callbacks", [
                 {"listener": "audit", "callback": "nodeCompleted", "status": "running", "nodeId": "task",
                  "resultStatus": "completed", "output": {}},
                 {"listener": "audit", "callback": "edgeFollowed", "status": "running", "edgeId": "t1"},
                 {"listener": "audit", "callback": "nodeEntered", "status": "running", "nodeId": "expired"},
                 {"listener": "audit", "callback": "workflowCompleted", "status": "completed"}]),
             has("late", "/error", {"category": "invalid-call"}), absent("late", "/state")),
        description="A timeout completes the parked task with an empty result and follows only the timeout edge; an answer arriving afterwards is rejected.",
        host={"listeners": AUDIT},
        provenance=[src(HT, "timeoutFollowsTimeoutEdge")]))
    cs.append(case(
        "events.human-timeout.timeout-after-completion-is-a-no-op",
        EV + ["runtime-host-v1"],
        [cmd_start(task_timeout_wf(), {}), cmd_complete("complete", "task", output=approved), cmd_task_timeout("timeout")],
        flat(status("timeout", "completed"), eq("timeout", "/state/currentNodeId", "done"),
             visits("timeout", ["start", "task", "done"]), eq("timeout", "/callbacks", [])),
        host={"listeners": AUDIT},
        provenance=[src(HT, "timeoutOnNodeThatIsNotAParkedHumanTaskReturnsTheSameInstance")]))
    cs.append(case(
        "events.human-timeout.ineligible-node-or-call-is-a-no-op",
        EV + ["runtime-host-v1"],
        [cmd_start(task_timeout_wf(), {}), cmd_task_timeout("done", "done"), cmd_task_timeout("missing", "missing"),
         {"id": "eventCall", "op": "timeout", "kind": "receive-event", "nodeId": "task"},
         {"id": "cancel", "op": "cancel"}, cmd_task_timeout("cancelled")],
        flat(*[flat(status(cid, "waiting"), branches(cid, [("root", "task")]), visits(cid, ["start", "task"]),
                    eq(cid, "/callbacks", [])) for cid in ("done", "missing", "eventCall")],
             status("cancelled", "cancelled"), visits("cancelled", ["start", "task"]), eq("cancelled", "/callbacks", [])),
        description="Unknown, unparked and cancelled nodes are ignored, and the receive-event call never times out a human task.",
        host={"listeners": AUDIT},
        provenance=[src(HT, "timeoutOnNodeThatIsNotAParkedHumanTaskReturnsTheSameInstance")]))
    cs.append(case(
        "events.human-timeout.parked-receive-event-is-a-no-op",
        EV, [cmd_start(timeout_wf(), {}), cmd_task_timeout("timeout", "recv")],
        flat(status("timeout", "waiting"), branches("timeout", [("root", "recv")]), visits("timeout", ["start", "recv"])),
        provenance=[src(HT, "humanTaskTimeoutOnReceiveEventReturnsTheSameInstance")]))
    cs.append(case(
        "events.human-timeout.parked-task-without-timeout-edge-is-an-invalid-call",
        EV, [cmd_start(untimed, {}), cmd_task_timeout("timeout")],
        [has("timeout", "/error", {"category": "invalid-call"}), absent("timeout", "/state")],
        provenance=[src(HT, "timeoutOnParkedTaskWithoutTimeoutEdgeThrows")]))
    par = wf([start(), task(timeout="PT5M"), wait("delay"), wait("onTime"), wait("late"), wait("merge"),
              wait("join"), end()],
             [edge("f1", "start", "task"), edge("f2", "start", "delay"), edge("r1", "task", "onTime"),
              edge("rt", "task", "late", timeout=True), edge("o1", "onTime", "merge"), edge("l1", "late", "merge"),
              edge("m1", "merge", "join"), edge("d1", "delay", "join"), edge("j1", "join", "end")])
    cs.append(case(
        "events.human-timeout.parallel-branch-timeout-leaves-sibling-parked",
        EV + ["parallel-v1"],
        [cmd_start(par, {}), cmd_info("info", "human-task"), cmd_task_timeout("timeout"),
         cmd_info("taskInfo", "human-task", "task"), cmd_task_timeout("stale"),
         cmd_complete("late", "late"), cmd_complete("merge", "merge"), cmd_complete("delay", "delay"),
         cmd_complete("join", "join")],
        flat(status("start", "waiting"), branches("start", [("root.0", "task"), ("root.1", "delay")]),
             eq("info", "/info/timeout", "PT5M"),
             status("timeout", "waiting"), branches("timeout", [("root.1", "delay"), ("root.0", "late")]),
             eq("taskInfo", "/info", None),
             status("stale", "waiting"), branches("stale", [("root.1", "delay"), ("root.0", "late")]),
             eq("merge", "/state/joinArrivals", {"join": ["m1"]}), eq("delay", "/state/currentNodeId", "join"),
             status("join", "completed"), noelem("join", "/state/history", {"nodeId": "onTime"})),
        provenance=[src(HT, "timeoutInsideParallelBranchLeavesSiblingParked")]))
    loop = wf([start(), task(timeout="PT10M"), task("remind"), end("done")],
              [edge("e1", "start", "task"), edge("e2", "task", "done"), edge("t1", "task", "remind", timeout=True),
               edge("e3", "remind", "task")])
    cs.append(case(
        "events.human-timeout.re-entered-task-can-time-out-again",
        EV, [cmd_start(loop, {}), cmd_task_timeout("first"), cmd_task_timeout("stale"),
             cmd_complete("reminded", "remind"), cmd_task_timeout("second")],
        flat(eq("first", "/state/currentNodeId", "remind"), eq("stale", "/state/currentNodeId", "remind"),
             length("stale", "/state/history", 3), eq("reminded", "/state/currentNodeId", "task"),
             visits("second", ["start", "task", "remind", "task", "remind"])),
        description="Only the open activation can time out; a stale timer between activations is ignored."))
    # ---------------------------------------------------------------- validation / topology / wire
    cs.append(case(
        "events.human-timeout.valid-configuration-has-no-timeout-problems",
        ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": task_timeout_wf()}],
        [eq("validate", "/problems", [START_WARNING])],
        provenance=[src(HT, "invalidAndNonPositiveTimeoutsAreRejected")]))
    for bad in ["PT0S", "P0D", "-PT1M", "P1M", "soon"]:
        cs.append(case(
            f"events.human-timeout.invalid-duration-{bad.lower().replace('-', 'negative-')}",
            ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": task_timeout_wf(bad)}],
            [eq("validate", "/problems", [problem("INVALID_HUMAN_TASK_TIMEOUT", "task"), START_WARNING])],
            provenance=[src(HT, "invalidAndNonPositiveTimeoutsAreRejected")]))
    normal, late = edge("e2", "task", "done"), edge("t1", "task", "a", timeout=True)
    enter = edge("e1", "start", "task")
    cs.append(case(
        "events.human-timeout.non-string-timeout-is-a-shape-error",
        ["validation-v1"], [{"id": "validate", "op": "validate",
                             "workflow": wf([start(), task(timeout=5), end("done")], [enter, normal])}],
        [elem("validate", "/problems", problem("INVALID_HUMAN_TASK_TIMEOUT", "task"))],
        provenance=[src(HT, "nonStringTimeoutIsAShapeError")]))
    timed = task(timeout="PT1H")
    for name, workflow, expected in [
            ("missing-timeout-edge", wf([start(), timed, end("done")], [enter, normal]),
             problem("MISSING_TIMEOUT_EDGE", "task")),
            ("multiple-timeout-edges", wf([start(), timed, end("done"), end("a"), end("b")],
                                          [enter, normal, late, edge("t2", "task", "b", timeout=True)]),
             problem("MULTIPLE_TIMEOUT_EDGES", "task")),
            ("missing-normal-edge", wf([start(), timed, end("a")], [enter, late]), problem("MISSING_EVENT_EDGE", "task")),
            ("timeout-edge-without-timeout", wf([start(), task(), end("done"), end("a")], [enter, normal, late]),
             problem("INVALID_TIMEOUT_EDGE", None, edgeId="t1"))]:
        cs.append(case(
            f"events.human-timeout.validation-{name}",
            ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": workflow}],
            [eq("validate", "/problems", [expected, START_WARNING])],
            provenance=[src(HT, "timeoutEdgeRulesApplyToHumanTasks")]))
    cs.append(case(
        "events.human-timeout.human-task-with-timeout-is-not-a-fork",
        ["parallel-v1"], [{"id": "topology", "op": "topology", "workflow": task_timeout_wf()}],
        [eq("topology", "/topology", {"forks": [], "joins": [], "joinArrivals": {}, "problems": []})],
        provenance=[src(HT, "humanTaskWithTimeoutIsNotTreatedAsFork")]))
    cs.append(case(
        "events.human-timeout.timeout-round-trips",
        ["definition-v1"], [{"id": "roundTrip", "op": "definitionRoundTrip", "workflow": task_timeout_wf()}],
        [eq("roundTrip", "/document/edges/2/isTimeout", True), eq("roundTrip", "/document/nodes/1/config/timeout", "PT1H")]))
    return cs
