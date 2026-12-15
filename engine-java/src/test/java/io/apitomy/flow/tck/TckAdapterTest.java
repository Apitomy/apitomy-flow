package io.apitomy.flow.tck;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Exercises the Java TCK adapter over its JSON Lines protocol, both in-process and as a launched JVM.
 */
class TckAdapterTest {

    private static final JsonMapper MAPPER = new JsonMapper();

    private static final String DESCRIBE = """
        {"protocolVersion":1,"requestId":"describe","operation":"describe"}""";

    private static final String LINEAR_PENDING = """
        {"protocolVersion":1,"requestId":"linear","operation":"execute","caseId":"lifecycle.linear-pending",
         "host":{"executors":{"charge":{"responses":[{"kind":"result","status":"pending"}]}},
                 "listeners":[{"name":"audit"}]},
         "program":[
          {"id":"begin","op":"start","instanceId":"i-1","context":{"amount":5},"workflow":{
            "id":"linear","name":"Linear","version":1,
            "nodes":[
              {"id":"start","name":"Start","type":"start","config":{"inputs":[]},"position":{"x":0,"y":0}},
              {"id":"charge","name":"Charge","type":"action","config":{"actionType":"charge",
                "inputs":{"amount":"context.amount"},"outputs":[]},"position":{"x":1,"y":0}},
              {"id":"end","name":"End","type":"end","config":{},"position":{"x":2,"y":0}}],
            "edges":[
              {"id":"e1","source":"start","target":"charge"},
              {"id":"e2","source":"charge","target":"end"}]}},
          {"id":"finish","op":"complete","nodeId":"charge","result":{"status":"completed","output":{"ok":true}}}]}
        """.replace("\n", "");

    private static final String EXPRESSION = """
        {"protocolVersion":1,"requestId":"expr","operation":"execute","caseId":"expression.common.addition",
         "host":{},"program":[{"id":"evaluate","op":"expression","source":"context.amount + 2",
         "context":{"amount":"40"}}]}""".replace("\n", "");

    /** Runs request lines through an in-process protocol loop and returns the parsed response lines. */
    private static List<JsonNode> serve(String... requests) throws Exception {
        String input = String.join("\n", requests) + "\n";
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (Writer writer = new OutputStreamWriter(out, StandardCharsets.UTF_8)) {
            new TckProtocol().serve(new BufferedReader(new InputStreamReader(
                new ByteArrayInputStream(input.getBytes(StandardCharsets.UTF_8)), StandardCharsets.UTF_8)), writer);
        }
        List<JsonNode> responses = new ArrayList<>();
        for (String line : out.toString(StandardCharsets.UTF_8).split("\n")) {
            if (!line.isEmpty()) {
                responses.add(MAPPER.readTree(line));
            }
        }
        return responses;
    }

    @Test
    void describeThenRuntimeThenExpressionShareOneProcessWithoutLeaks() throws Exception {
        List<JsonNode> responses = serve(DESCRIBE, LINEAR_PENDING, EXPRESSION);
        assertEquals(3, responses.size());

        JsonNode describe = responses.get(0);
        assertEquals("describe", describe.path("requestId").asString());
        assertEquals("java-runtime-v1", describe.path("profile").asString());
        assertEquals("apitomy-flow-java", describe.path("implementation").asString());
        assertTrue(describe.path("capabilities").toString().contains("runtime-host-v1"));
        assertFalse(describe.path("capabilities").toString().contains("expression-subset-v1"));

        JsonNode linear = responses.get(1);
        assertEquals("linear", linear.path("requestId").asString());
        assertFalse(linear.has("harnessErrors"), linear.toString());
        JsonNode begin = linear.path("observations").get(0);
        assertEquals("begin", begin.path("commandId").asString());
        assertEquals("waiting", begin.path("state").path("status").asString());
        assertEquals("charge", begin.path("state").path("currentNodeId").asString());
        assertEquals(MAPPER.readTree("[{\"branchId\":\"root\",\"nodeId\":\"charge\"}]"),
            begin.path("state").path("activeBranches"));
        assertEquals(1, begin.path("executorCalls").size());
        assertEquals(MAPPER.readTree("{\"amount\":5}"), begin.path("executorCalls").get(0).path("inputs"));
        assertEquals("workflowStarted", begin.path("callbacks").get(0).path("callback").asString());
        JsonNode finish = linear.path("observations").get(1);
        assertEquals("completed", finish.path("state").path("status").asString());
        assertEquals(0, finish.path("executorCalls").size());
        assertEquals(true, finish.path("state").path("context").path("ok").asBoolean());

        JsonNode expression = responses.get(2);
        assertEquals("expr", expression.path("requestId").asString());
        JsonNode evaluate = expression.path("observations").get(0);
        assertEquals("supported", evaluate.path("classification").asString());
        assertEquals(MAPPER.readTree("{\"kind\":\"json\",\"value\":42}"), evaluate.path("value"));
        assertFalse(evaluate.path("condition").asBoolean());
        assertFalse(evaluate.has("executorCalls"), "no runtime state may leak into a later request");
        assertFalse(expression.has("harnessErrors"));
    }

    @Test
    void infoObservationsUseTheLanguageNeutralLookbackSpelling() throws Exception {
        String request = """
            {"protocolVersion":1,"requestId":"info","operation":"execute","caseId":"introspection.lookback",
             "host":{},"program":[
              {"id":"begin","op":"start","workflow":{"id":"w","name":"W","nodes":[
                {"id":"start","name":"Start","type":"start","config":{},"position":{"x":0,"y":0}},
                {"id":"r","name":"R","type":"receive-event","config":{"eventType":"paid"},"position":{"x":1,"y":0}},
                {"id":"d","name":"D","type":"receive-event","config":{"eventType":"paid","lookback":"PT10M"},
                 "position":{"x":2,"y":0}},
                {"id":"end","name":"End","type":"end","config":{},"position":{"x":3,"y":0}}],
               "edges":[{"id":"e1","source":"start","target":"r"},{"id":"e2","source":"r","target":"d"},
                {"id":"e3","source":"d","target":"end"}]}},
              {"id":"runStart","op":"info","kind":"receive-event"},
              {"id":"wrongKind","op":"info","kind":"wait"},
              {"id":"deliver","op":"complete","nodeId":"r","result":{"status":"completed"}},
              {"id":"duration","op":"info","kind":"receive-event","nodeId":"d"}]}
            """.replace("\n", "");
        JsonNode response = serve(request).get(0);
        assertFalse(response.has("harnessErrors"), response.toString());
        JsonNode observations = response.path("observations");
        assertEquals(MAPPER.readTree("{\"mode\":\"run-start\",\"duration\":null}"),
            observations.get(1).path("info").path("lookback"));
        assertTrue(observations.get(2).path("info").isNull());
        assertEquals(MAPPER.readTree("{\"mode\":\"duration\",\"duration\":\"PT10M\"}"),
            observations.get(4).path("info").path("lookback"));
    }

    @Test
    void repeatedRuntimeRequestsGetFreshScripts() throws Exception {
        List<JsonNode> responses = serve(LINEAR_PENDING, LINEAR_PENDING.replace("\"linear\",\"op", "\"x\",\"op"));
        for (JsonNode response : responses) {
            assertFalse(response.has("harnessErrors"), response.toString());
            assertEquals(1, response.path("observations").get(0).path("executorCalls").size());
        }
    }

    @Test
    void nullWorkflowIsValidatedAndRejectedAsADefinitionElsewhere() throws Exception {
        List<JsonNode> responses = serve("""
            {"protocolVersion":1,"requestId":"n","operation":"execute","caseId":"validation.null","host":{},
             "program":[{"id":"validate","op":"validate","workflow":null},
                        {"id":"import","op":"definitionRoundTrip","workflow":null}]}
            """.replace("\n", " "));
        JsonNode observations = responses.get(0).path("observations");
        assertEquals("INVALID_WORKFLOW", observations.get(0).path("problems").get(0).path("code").asString());
        assertEquals("definition", observations.get(1).path("error").path("category").asString());
        assertFalse(observations.get(1).has("document"));
    }

    @Test
    void malformedAndUnknownRequestsProduceProtocolErrors() throws Exception {
        List<JsonNode> responses = serve("{not json",
            "{\"protocolVersion\":1,\"requestId\":\"u\",\"operation\":\"dance\"}",
            "{\"protocolVersion\":2,\"requestId\":\"v\",\"operation\":\"describe\"}",
            "{\"protocolVersion\":1,\"requestId\":\"w\",\"operation\":\"describe\",\"extra\":1}");
        assertEquals(4, responses.size());
        assertTrue(responses.get(0).path("requestId").isNull());
        assertEquals("malformed-request", responses.get(0).path("protocolError").path("code").asString());
        assertEquals("unknown-operation", responses.get(1).path("protocolError").path("code").asString());
        assertEquals("unsupported-protocol-version", responses.get(2).path("protocolError").path("code").asString());
        assertEquals("invalid-request", responses.get(3).path("protocolError").path("code").asString());
    }

    @Test
    void exportThenImportResumesFromWire() throws Exception {
        ObjectNode export = (ObjectNode) MAPPER.readTree(LINEAR_PENDING);
        export.put("operation", "export");
        ((ArrayNode) export.path("program")).remove(1);
        JsonNode exported = serve(MAPPER.writeValueAsString(export)).get(0);
        assertEquals("waiting", exported.path("instance").path("status").asString().toLowerCase());
        assertTrue(exported.path("instance").has("createdOn"));
        String importRequest = MAPPER.writeValueAsString(MAPPER.createObjectNode()
            .put("protocolVersion", 1).put("requestId", "imp").put("operation", "import")
            .put("caseId", "lifecycle.linear-pending")
            .set("program", MAPPER.readTree("[{\"id\":\"finish\",\"op\":\"complete\",\"nodeId\":\"charge\","
                + "\"result\":{\"status\":\"completed\"}}]")));
        JsonNode request = MAPPER.readTree(importRequest);
        ((ObjectNode) request).set("host", MAPPER.createObjectNode());
        ((ObjectNode) request).set("workflow", exported.path("workflow"));
        ((ObjectNode) request).set("instance", exported.path("instance"));
        JsonNode imported = serve(MAPPER.writeValueAsString(request)).get(0);
        assertEquals("completed", imported.path("observations").get(0).path("state").path("status").asString(),
            imported.toString());
        assertEquals("completed", imported.path("instance").path("status").asString().toLowerCase());
        assertEquals(exported.path("instance").path("createdOn"), imported.path("instance").path("createdOn"));
        assertEquals(exported.path("workflow").path("id"), imported.path("workflow").path("id"));
    }

    @Test
    void launchedAdapterSpeaksOnlyProtocolOnStdout() throws Exception {
        String java = Path.of(System.getProperty("java.home"), "bin", "java").toString();
        Process process = new ProcessBuilder(java, "-cp", System.getProperty("java.class.path"),
            TckAdapterMain.class.getName())
            .redirectError(ProcessBuilder.Redirect.DISCARD)
            .start();
        try (Writer stdin = new OutputStreamWriter(process.getOutputStream(), StandardCharsets.UTF_8)) {
            stdin.write(DESCRIBE + "\n" + LINEAR_PENDING + "\n" + EXPRESSION + "\n");
        }
        String stdout = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertTrue(process.waitFor(60, TimeUnit.SECONDS));
        assertEquals(0, process.exitValue());
        String[] lines = stdout.split("\n");
        assertEquals(3, lines.length, stdout);
        for (String line : lines) {
            assertTrue(MAPPER.readTree(line).has("requestId"), line);
        }
    }
}
