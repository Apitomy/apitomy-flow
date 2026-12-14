package io.apitomy.flow.tck;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Verifies that scripted hosts produce native engine results and report harness faults separately from
 * observed workflow failures.
 */
class ScriptedHostTest {

    private static final JsonMapper MAPPER = new JsonMapper();

    private static final String WORKFLOW = """
        {"id":"w","name":"W","version":1,
         "nodes":[
          {"id":"start","name":"Start","type":"start","config":{"inputs":[]},"position":{"x":0,"y":0}},
          {"id":"charge","name":"Charge","type":"action","config":{"actionType":"charge",
            "inputs":{"amount":"context.amount"},"outputs":[]},"position":{"x":1,"y":0}},
          {"id":"end","name":"End","type":"end","config":{},"position":{"x":2,"y":0}}],
         "edges":[{"id":"e1","source":"start","target":"charge"},{"id":"e2","source":"charge","target":"end"}]}
        """;

    /** Executes a single start command against the shared workflow with the given host JSON. */
    private static JsonNode run(String host) throws Exception {
        ObjectNode request = MAPPER.createObjectNode();
        request.put("protocolVersion", 1).put("requestId", "r").put("operation", "execute").put("caseId", "a.b");
        request.set("host", MAPPER.readTree(host));
        ObjectNode start = MAPPER.createObjectNode().put("id", "begin").put("op", "start").put("instanceId", "i");
        start.set("workflow", MAPPER.readTree(WORKFLOW));
        start.set("context", MAPPER.readTree("{\"amount\":7}"));
        request.set("program", MAPPER.createArrayNode().add(start));
        return new TckSession().execute(request);
    }

    private static JsonNode begin(JsonNode response) {
        return response.path("observations").get(0);
    }

    @Test
    void exhaustedScriptIsHarnessErrorEvenWhenEngineFailsTheInstance() throws Exception {
        JsonNode response = run("""
            {"executors":{"charge":{"responses":[{"kind":"throw","message":"boom"}]}},
             "recovery":{"responses":[{"kind":"resolution","action":"retry"}]}}""");
        assertEquals("failed", begin(response).path("state").path("status").asString());
        assertEquals("scriptExhausted", response.path("harnessErrors").get(0).path("kind").asString(),
            response.toString());
        assertEquals("begin", response.path("harnessErrors").get(0).path("commandId").asString());
    }

    @Test
    void retryReexecutesWithResolvedInputsAndRecordsDiagnostics() throws Exception {
        JsonNode response = run("""
            {"executors":{"charge":{"responses":[{"kind":"throw","message":"temporary failure"},
                                                 {"kind":"result","status":"completed","output":{"r":1}}]}},
             "recovery":{"responses":[{"kind":"resolution","action":"retry"}]}}""");
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observation = begin(response);
        assertEquals("completed", observation.path("state").path("status").asString());
        assertEquals(2, observation.path("executorCalls").size());
        assertEquals("throw", observation.path("executorCalls").get(0).path("response").asString());
        assertEquals(7, observation.path("executorCalls").get(1).path("inputs").path("amount").asInt());
        JsonNode recovery = observation.path("recoveryCalls").get(0);
        assertEquals("execution", recovery.path("phase").asString());
        assertEquals("charge", recovery.path("nodeId").asString());
        assertTrue(recovery.path("hasCause").asBoolean());
        assertEquals("scripted", recovery.path("causeCategory").asString());
        assertEquals("temporary failure", recovery.path("causeMessage").asString());
        assertEquals(0, recovery.path("suppressedCount").asInt());
        assertEquals("retry", recovery.path("response").asString());
    }

    @Test
    void unusedResponsesAreReportedUnlessExpected() throws Exception {
        String twoResponses = "{\"responses\":[{\"kind\":\"result\",\"status\":\"pending\"},"
            + "{\"kind\":\"result\",\"status\":\"completed\"}]%s}";
        JsonNode unexpected = run("{\"executors\":{\"charge\":" + twoResponses.formatted("") + "}}");
        assertEquals("unusedResponses", unexpected.path("harnessErrors").get(0).path("kind").asString());
        JsonNode expected = run("{\"executors\":{\"charge\":" + twoResponses.formatted(",\"expectedUnused\":1")
            + "}}");
        assertFalse(expected.has("harnessErrors"), expected.toString());
    }

    @Test
    void malformedNullResultEntersResultValidationRecovery() throws Exception {
        JsonNode response = run("""
            {"executors":{"charge":{"responses":[{"kind":"malformed","form":"nullResult"}]}},
             "recovery":{"responses":[{"kind":"resolution","action":"fail"}]}}""");
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observation = begin(response);
        assertEquals("failed", observation.path("state").path("status").asString());
        assertEquals("result-validation", observation.path("recoveryCalls").get(0).path("phase").asString());
    }

    @Test
    void missingProviderEntersExecutorLookupWithoutHandler() throws Exception {
        JsonNode response = run("{\"provider\":{\"charge\":{\"responses\":[{\"kind\":\"missing\"}]}},"
            + "\"listeners\":[{\"name\":\"audit\"}]}");
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observation = begin(response);
        assertEquals("failed", observation.path("state").path("status").asString());
        JsonNode failed = observation.path("callbacks").get(observation.path("callbacks").size() - 1);
        assertEquals("workflowFailed", failed.path("callback").asString());
        assertEquals("executor-lookup", failed.path("error").path("phase").asString());
    }

    @Test
    void throwingListenerIsIsolatedAndObserved() throws Exception {
        JsonNode response = run("""
            {"executors":{"charge":{"responses":[{"kind":"result","status":"completed"}]}},
             "listeners":[{"name":"noisy","throwOn":"nodeEntered"},{"name":"audit"}]}""");
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observation = begin(response);
        assertEquals("completed", observation.path("state").path("status").asString());
        JsonNode first = observation.path("callbacks").get(0);
        assertEquals("noisy", first.path("listener").asString());
        assertEquals("workflowStarted", first.path("callback").asString());
        boolean threw = false;
        for (JsonNode callback : observation.path("callbacks")) {
            threw |= callback.path("threw").asBoolean();
        }
        assertTrue(threw);
    }

    @Test
    void unknownExecutorFormIsInvalidScript() throws Exception {
        JsonNode response = run("{\"executors\":{\"charge\":{\"responses\":[{\"kind\":\"malformed\","
            + "\"form\":\"bogus\"}]}}}");
        assertEquals("invalidScript", response.path("harnessErrors").get(0).path("kind").asString(),
            response.toString());
        assertEquals("invalid", begin(response).path("executorCalls").get(0).path("response").asString());
    }

    @Test
    void unknownRecoveryFormIsInvalidScript() throws Exception {
        JsonNode response = run("""
            {"executors":{"charge":{"responses":[{"kind":"throw","message":"x"}]}},
             "recovery":{"responses":[{"kind":"malformed","form":"bogus"}]}}""");
        assertEquals("invalidScript", response.path("harnessErrors").get(0).path("kind").asString(),
            response.toString());
        assertEquals("invalid", begin(response).path("recoveryCalls").get(0).path("response").asString());
    }

    @Test
    void completeResultErrorIsUnsupported() throws Exception {
        ObjectNode request = (ObjectNode) MAPPER.readTree("""
            {"protocolVersion":1,"requestId":"r","operation":"execute","caseId":"a.b",
             "host":{"executors":{"charge":{"responses":[{"kind":"result","status":"pending"}]}}},
             "program":[{"id":"begin","op":"start","workflow":%s},
                        {"id":"done","op":"complete","result":{"status":"failed","error":"nope"}}]}"""
            .formatted(WORKFLOW));
        JsonNode response = new TckSession().execute(request);
        assertEquals("unsupportedCommand", response.path("harnessErrors").get(0).path("kind").asString());
        assertEquals("done", response.path("harnessErrors").get(0).path("commandId").asString());
    }

    @Test
    void validationProblemsCarryExplicitNullField() throws Exception {
        ObjectNode request = (ObjectNode) MAPPER.readTree("""
            {"protocolVersion":1,"requestId":"r","operation":"execute","caseId":"a.b","host":{},
             "program":[{"id":"v","op":"validate","workflow":{"id":"w","name":"W","nodes":[],"edges":[]}}]}""");
        JsonNode problem = new TckSession().execute(request).path("observations").get(0).path("problems").get(0);
        assertTrue(problem.has("field") && problem.path("field").isNull(), problem.toString());
    }

    @Test
    void parkActionsParksUnscriptedActionsAndRecordsResolvedInputs() throws Exception {
        ObjectNode request = MAPPER.createObjectNode();
        request.put("protocolVersion", 1).put("requestId", "r").put("operation", "execute").put("caseId", "a.b");
        request.set("host", MAPPER.createObjectNode());
        ObjectNode start = MAPPER.createObjectNode().put("id", "begin").put("op", "start").put("parkActions", true);
        start.set("workflow", MAPPER.readTree(WORKFLOW));
        start.set("context", MAPPER.readTree("{\"amount\":7}"));
        request.set("program", MAPPER.createArrayNode().add(start));
        JsonNode response = new TckSession().execute(request);
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observation = begin(response);
        assertEquals("waiting", observation.path("state").path("status").asString());
        JsonNode call = observation.path("executorCalls").get(0);
        assertEquals("charge", call.path("nodeId").asString());
        assertEquals(7, call.path("inputs").path("amount").asInt());
        assertEquals("result", call.path("response").asString());
    }
}
