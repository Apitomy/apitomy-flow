package io.apitomy.flow.tck;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.Writer;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static io.apitomy.flow.tck.Observations.MAPPER;

/**
 * JSON Lines protocol loop: one request per stdin line, exactly one response line per request. Expected
 * engine failures are observations; only malformed or unknown requests yield protocol errors.
 */
final class TckProtocol {

    /** Capabilities whose status is {@code required} for {@code java-runtime-v1} in profiles.json. */
    static final List<String> CAPABILITIES = List.of("definition-v1", "expression-common-v1",
        "expression-jakarta-v1", "template-v1", "validation-v1", "routing-pending-v1", "parallel-v1",
        "runtime-host-v1", "runtime-recovery-v1", "runtime-events-v1", "runtime-wire-v1", "document-tools-v1");

    private static final Set<String> RUN_FIELDS = Set.of("protocolVersion", "requestId", "operation", "caseId",
        "program", "host");
    private static final Map<String, Set<String>> FIELDS = Map.of(
        "describe", Set.of("protocolVersion", "requestId", "operation"),
        "execute", RUN_FIELDS,
        "export", RUN_FIELDS,
        "import", Set.of("protocolVersion", "requestId", "operation", "caseId", "program", "host", "workflow",
            "instance"));

    /**
     * Serves requests until end of input.
     *
     * @param in  protocol input
     * @param out protocol output; nothing else may be written to it
     * @throws IOException when the streams fail
     */
    void serve(BufferedReader in, Writer out) throws IOException {
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isBlank()) {
                continue;
            }
            out.write(MAPPER.writeValueAsString(handle(line)));
            out.write('\n');
            out.flush();
        }
    }

    /**
     * Handles one request line.
     *
     * @param line the raw request
     * @return the response object
     */
    ObjectNode handle(String line) {
        JsonNode request;
        try {
            request = MAPPER.readTree(line);
        } catch (RuntimeException error) {
            return protocolError(null, "malformed-request", "request is not JSON: " + error.getMessage());
        }
        if (request == null || !request.isObject() || !request.path("requestId").isString()) {
            return protocolError(null, "malformed-request", "request must be an object with a string requestId");
        }
        String requestId = request.path("requestId").asString();
        if (!request.path("protocolVersion").isNumber() || request.path("protocolVersion").asInt() != 1) {
            return protocolError(requestId, "unsupported-protocol-version", "only protocol version 1 is supported");
        }
        String operation = request.path("operation").asString("");
        Set<String> allowed = FIELDS.get(operation);
        if (allowed == null) {
            return protocolError(requestId, "unknown-operation", "unknown operation '" + operation + "'");
        }
        for (String name : request.propertyNames()) {
            if (!allowed.contains(name)) {
                return protocolError(requestId, "invalid-request", "unknown field '" + name + "'");
            }
        }
        for (String name : allowed) {
            if (!request.has(name)) {
                return protocolError(requestId, "invalid-request", "missing field '" + name + "'");
            }
        }
        if ("describe".equals(operation)) {
            return describe(requestId);
        }
        if (!request.path("program").isArray() || !request.path("host").isObject()) {
            return protocolError(requestId, "invalid-request", "program must be an array and host an object");
        }
        return new TckSession().execute(request);
    }

    private static ObjectNode describe(String requestId) {
        ObjectNode response = MAPPER.createObjectNode();
        response.put("protocolVersion", 1).put("requestId", requestId)
            .put("implementation", "apitomy-flow-java")
            .put("revision", System.getProperty("tck.revision", "unknown"))
            .put("profile", "java-runtime-v1");
        CAPABILITIES.forEach(response.putArray("capabilities")::add);
        return response;
    }

    private static ObjectNode protocolError(String requestId, String code, String message) {
        ObjectNode response = MAPPER.createObjectNode();
        response.put("protocolVersion", 1).put("requestId", requestId);
        response.putObject("protocolError").put("code", code).put("message", message);
        return response;
    }
}
