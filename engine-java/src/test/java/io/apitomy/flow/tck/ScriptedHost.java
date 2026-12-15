package io.apitomy.flow.tck;

import io.apitomy.flow.model.WorkflowEdge;
import io.apitomy.flow.model.WorkflowInstance;
import io.apitomy.flow.model.WorkflowNode;
import io.apitomy.flow.spi.ErrorAction;
import io.apitomy.flow.spi.ErrorResolution;
import io.apitomy.flow.spi.NodeExecutionContext;
import io.apitomy.flow.spi.NodeExecutor;
import io.apitomy.flow.spi.NodeExecutorProvider;
import io.apitomy.flow.spi.NodeResult;
import io.apitomy.flow.spi.NodeResultStatus;
import io.apitomy.flow.spi.WorkflowError;
import io.apitomy.flow.spi.WorkflowErrorHandler;
import io.apitomy.flow.spi.WorkflowEventListener;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.Supplier;

import static io.apitomy.flow.tck.Observations.MAPPER;

/**
 * A request-scoped scripted host built from the closed {@code host} vocabulary. It supplies a native
 * executor provider, error handler and listeners, and records append-only observations of every call.
 * Script exhaustion and unconsumed responses are harness errors, never fabricated workflow results.
 */
final class ScriptedHost {

    /** Exception thrown by an executor/provider/handler/listener because the script said {@code throw}. */
    static final class ScriptedFailure extends RuntimeException {
        ScriptedFailure(String message) {
            super(message);
        }
    }

    /** Exception thrown when a script has no response left; the harness error is recorded separately. */
    static final class HarnessFailure extends RuntimeException {
        HarnessFailure(String message) {
            super(message);
        }
    }

    /** An ordered response script with optional repeat-last and expected-unused suffix. */
    private static final class Script {
        private final String name;
        private final JsonNode responses;
        private final boolean repeatLast;
        private final int expectedUnused;
        private int consumed;

        private Script(String name, JsonNode script) {
            this.name = name;
            this.responses = script.path("responses");
            this.repeatLast = script.path("repeatLast").asBoolean(false);
            this.expectedUnused = script.path("expectedUnused").asInt(0);
        }

        private JsonNode next() {
            if (consumed < responses.size()) {
                return responses.get(consumed++);
            }
            if (repeatLast && !responses.isEmpty()) {
                consumed++;
                return responses.get(responses.size() - 1);
            }
            return null;
        }

        private int unused() {
            return Math.max(0, responses.size() - consumed);
        }
    }

    private final Supplier<String> startNodeId;
    private final Map<String, Script> executorScripts = new LinkedHashMap<>();
    private final Map<String, Script> providerScripts = new LinkedHashMap<>();
    private final Map<String, NodeExecutor> executors = new LinkedHashMap<>();
    private final Script recoveryScript;
    private final List<WorkflowEventListener> listeners = new ArrayList<>();
    private final ArrayNode executorCalls = MAPPER.createArrayNode();
    private final ArrayNode recoveryCalls = MAPPER.createArrayNode();
    private final ArrayNode callbacks = MAPPER.createArrayNode();
    private final ArrayNode harnessErrors = MAPPER.createArrayNode();
    private int executorMark;
    private int recoveryMark;
    private int callbackMark;
    private String commandId;
    private boolean parkActions;

    /**
     * Creates a host from a case's {@code host} object.
     *
     * @param host        the closed host vocabulary (may be empty or missing)
     * @param startNodeId supplies the current workflow's start node id for {@code startTarget} responses
     */
    ScriptedHost(JsonNode host, Supplier<String> startNodeId) {
        this.startNodeId = startNodeId;
        host.path("executors").properties()
            .forEach(entry -> executorScripts.put(entry.getKey(), new Script("executor " + entry.getKey(),
                entry.getValue())));
        host.path("provider").properties()
            .forEach(entry -> providerScripts.put(entry.getKey(), new Script("provider " + entry.getKey(),
                entry.getValue())));
        recoveryScript = host.has("recovery") ? new Script("recovery", host.path("recovery")) : null;
        for (JsonNode listener : host.path("listeners")) {
            listeners.add(new RecordingListener(listener.path("name").asString(),
                listener.path("throwOn").asString(null)));
        }
    }

    /**
     * Sets the command ID used to attribute subsequently recorded harness errors.
     *
     * @param commandId the running command
     */
    void setCommandId(String commandId) {
        this.commandId = commandId;
    }

    /**
     * Returns the scripted provider. Without a provider script, an action type with an executor script
     * resolves to its scripted executor and any other type is missing.
     *
     * @return the provider
     */
    NodeExecutorProvider provider() {
        return actionType -> {
            Script script = providerScripts.get(actionType);
            if (script == null) {
                return executorScripts.containsKey(actionType) || parkActions ? executor(actionType) : null;
            }
            JsonNode response = next(script);
            return switch (response.path("kind").asString()) {
                case "executor" -> executor(actionType);
                case "missing" -> null;
                case "throw" -> throw new ScriptedFailure(response.path("message").asString());
                default -> throw invalidScript(script.name, response);
            };
        };
    }

    /**
     * Makes every action type without an executor or provider script resolve to an executor that records
     * its call and parks the node with a {@code pending} result ({@code start.parkActions}).
     */
    void parkUnscriptedActions() {
        parkActions = true;
    }

    /**
     * Returns the scripted error handler, or {@code null} (engine default fail) when no recovery script
     * was supplied.
     *
     * @return the handler or {@code null}
     */
    WorkflowErrorHandler errorHandler() {
        return recoveryScript == null ? null : new RecordingErrorHandler();
    }

    /**
     * Returns the scripted listeners in registration order.
     *
     * @return the listeners
     */
    List<WorkflowEventListener> listeners() {
        return List.copyOf(listeners);
    }

    /**
     * Returns executor calls recorded since the previous call to this method.
     *
     * @return the new calls
     */
    ArrayNode drainExecutorCalls() {
        ArrayNode slice = slice(executorCalls, executorMark);
        executorMark = executorCalls.size();
        return slice;
    }

    /**
     * Returns recovery calls recorded since the previous call to this method.
     *
     * @return the new calls
     */
    ArrayNode drainRecoveryCalls() {
        ArrayNode slice = slice(recoveryCalls, recoveryMark);
        recoveryMark = recoveryCalls.size();
        return slice;
    }

    /**
     * Returns listener callbacks recorded since the previous call to this method.
     *
     * @return the new callbacks
     */
    ArrayNode drainCallbacks() {
        ArrayNode slice = slice(callbacks, callbackMark);
        callbackMark = callbacks.size();
        return slice;
    }

    /**
     * Records a harness error attributed to the current command.
     *
     * @param kind    the harness error kind
     * @param message the diagnostic
     */
    void harnessError(String kind, String message) {
        ObjectNode error = harnessErrors.addObject().put("kind", kind).put("message", message);
        if (commandId != null) {
            error.put("commandId", commandId);
        }
    }

    /**
     * Reports every script whose unconsumed responses differ from its expected unused suffix, then returns
     * all harness errors recorded for this request.
     *
     * @return the harness errors
     */
    ArrayNode finish() {
        commandId = null;
        List<Script> scripts = new ArrayList<>(executorScripts.values());
        scripts.addAll(providerScripts.values());
        if (recoveryScript != null) {
            scripts.add(recoveryScript);
        }
        for (Script script : scripts) {
            if (script.unused() != script.expectedUnused) {
                harnessError("unusedResponses", script.name + " left " + script.unused()
                    + " unused response(s); expected " + script.expectedUnused);
            }
        }
        return harnessErrors;
    }

    private JsonNode next(Script script) {
        JsonNode response = script.next();
        if (response == null) {
            harnessError("scriptExhausted", script.name + " has no response for call " + script.consumed);
            throw new HarnessFailure(script.name + " script exhausted");
        }
        return response;
    }

    /**
     * Records an {@code invalidScript} harness error for a response outside the closed vocabulary.
     *
     * @param scriptName the script
     * @param response   the offending response
     * @return the failure to throw
     */
    private HarnessFailure invalidScript(String scriptName, JsonNode response) {
        harnessError("invalidScript", scriptName + " has an unknown response " + response);
        return new HarnessFailure(scriptName + " script is invalid");
    }

    private static <E extends Enum<E>> E parseEnum(Class<E> type, JsonNode value) {
        try {
            return Enum.valueOf(type, value.asString("").toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException error) {
            return null;
        }
    }

    private NodeExecutor executor(String actionType) {
        return executors.computeIfAbsent(actionType, ScriptedExecutor::new);
    }

    private static ArrayNode slice(ArrayNode source, int from) {
        ArrayNode slice = MAPPER.createArrayNode();
        for (int i = from; i < source.size(); i++) {
            slice.add(source.get(i).deepCopy());
        }
        return slice;
    }

    /** Executor replaying one action type's script with native results. */
    private final class ScriptedExecutor implements NodeExecutor {
        private final String actionType;

        private ScriptedExecutor(String actionType) {
            this.actionType = actionType;
        }

        @Override
        public String actionType() {
            return actionType;
        }

        @Override
        @SuppressWarnings({"unchecked", "rawtypes"})
        public NodeResult execute(NodeExecutionContext context) {
            ObjectNode call = executorCalls.addObject();
            call.put("actionType", actionType);
            call.put("nodeId", context.node().id());
            call.set("inputs", MAPPER.valueToTree(context.inputs()));
            Script script = executorScripts.get(actionType);
            if (script == null && parkActions) {
                call.put("response", "result");
                return new NodeResult(NodeResultStatus.PENDING, Map.of());
            }
            JsonNode response = script == null ? null : script.next();
            if (response == null) {
                call.put("response", "exhausted");
                harnessError("scriptExhausted", "executor " + actionType + " has no response for node "
                    + context.node().id());
                throw new HarnessFailure("executor " + actionType + " script exhausted");
            }
            String name = "executor " + actionType;
            String kind = response.path("kind").asString();
            String form = "malformed".equals(kind) ? response.path("form").asString() : kind;
            NodeResultStatus status = parseEnum(NodeResultStatus.class, response.path("status"));
            boolean known = switch (form) {
                case "result" -> status != null;
                case "throw", "nullResult", "nullStatus", "nonStringOutputKey" -> true;
                default -> false;
            };
            call.put("response", known ? form : "invalid");
            if (!known) {
                throw invalidScript(name, response);
            }
            switch (form) {
                case "result":
                    return new NodeResult(status, outputOf(response));
                case "throw":
                    throw new ScriptedFailure(response.path("message").asString());
                case "nullResult":
                    return null;
                case "nullStatus":
                    return new NodeResult(null, Map.of());
                default:
                    Map raw = new LinkedHashMap();
                    raw.put(1, "non-string key");
                    return new NodeResult(NodeResultStatus.COMPLETED, raw);
            }
        }

        private Map<String, Object> outputOf(JsonNode response) {
            JsonNode output = response.get("output");
            return output == null ? null : MAPPER.convertValue(output, new TypeReference<>() {});
        }
    }

    /** Error handler replaying the recovery script and recording structured diagnostics. */
    private final class RecordingErrorHandler implements WorkflowErrorHandler {
        @Override
        public ErrorResolution handleError(WorkflowInstance instance, WorkflowNode node, NodeResult result,
                                           WorkflowError error) {
            ObjectNode call = recoveryCalls.addObject();
            call.put("phase", Observations.lower(error.phase()));
            call.put("nodeId", error.nodeId());
            call.put("edgeId", error.edgeId());
            call.put("expression", error.expression());
            call.put("field", error.field());
            call.put("handlerNodeId", node.id());
            call.put("resultStatus", result == null || result.status() == null ? null
                : Observations.lower(result.status()));
            Throwable cause = error.getCause();
            call.put("hasCause", cause != null);
            if (cause != null) {
                call.put("causeCategory", cause instanceof ScriptedFailure ? "scripted"
                    : cause instanceof HarnessFailure ? "harness" : "engine");
                if (cause instanceof ScriptedFailure) {
                    call.put("causeMessage", cause.getMessage());
                }
            }
            call.put("suppressedCount", error.getSuppressed().length);
            JsonNode response = recoveryScript.next();
            if (response == null) {
                call.put("response", "exhausted");
                harnessError("scriptExhausted", "recovery has no response for " + call.path("phase").asString());
                throw new HarnessFailure("recovery script exhausted");
            }
            String kind = response.path("kind").asString();
            ErrorAction action = parseEnum(ErrorAction.class, response.path("action"));
            String form = switch (kind) {
                case "resolution" -> action == null ? "invalid" : Observations.lower(action);
                case "throw" -> "throw";
                case "malformed" -> switch (response.path("form").asString()) {
                    case "nullResolution", "nullAction", "unexpectedTarget", "missingTarget", "startTarget" ->
                        response.path("form").asString();
                    default -> "invalid";
                };
                default -> "invalid";
            };
            call.put("response", form);
            return switch (form) {
                case "invalid" -> throw invalidScript("recovery", response);
                case "throw" -> throw new ScriptedFailure(response.path("message").asString());
                case "nullResolution" -> null;
                case "nullAction" -> new ErrorResolution(null, null);
                case "unexpectedTarget" -> new ErrorResolution(ErrorAction.RETRY, node.id());
                case "missingTarget" -> new ErrorResolution(ErrorAction.TRANSITION, null);
                case "startTarget" -> new ErrorResolution(ErrorAction.TRANSITION, startNodeId.get());
                default -> new ErrorResolution(action, response.path("targetNodeId").asString(null));
            };
        }

        @Override
        public ErrorResolution handleNodeError(WorkflowInstance instance, WorkflowNode node, NodeResult result,
                                               Exception error) {
            throw new UnsupportedOperationException("structured handleError is overridden");
        }

        @Override
        public ErrorResolution handleNoMatchingEdge(WorkflowInstance instance, WorkflowNode node) {
            throw new UnsupportedOperationException("structured handleError is overridden");
        }
    }

    /** Listener recording every callback with actual identities, optionally throwing on one callback. */
    private final class RecordingListener implements WorkflowEventListener {
        private final String name;
        private final String throwOn;

        private RecordingListener(String name, String throwOn) {
            this.name = name;
            this.throwOn = throwOn;
        }

        private void record(String callback, WorkflowInstance instance, ObjectNode details) {
            ObjectNode entry = callbacks.addObject().put("listener", name).put("callback", callback);
            entry.put("status", instance.status() == null ? null : Observations.lower(instance.status()));
            entry.setAll(details);
            if (callback.equals(throwOn)) {
                entry.put("threw", true);
                throw new ScriptedFailure("listener " + name + " throws on " + callback);
            }
        }

        @Override
        public void onWorkflowStarted(WorkflowInstance instance) {
            record("workflowStarted", instance, MAPPER.createObjectNode());
        }

        @Override
        public void onNodeEntered(WorkflowInstance instance, WorkflowNode node) {
            record("nodeEntered", instance, MAPPER.createObjectNode().put("nodeId", node.id()));
        }

        @Override
        public void onNodeCompleted(WorkflowInstance instance, WorkflowNode node, NodeResult result) {
            ObjectNode details = MAPPER.createObjectNode().put("nodeId", node.id());
            details.put("resultStatus", result.status() == null ? null : Observations.lower(result.status()));
            details.set("output", MAPPER.valueToTree(result.output()));
            record("nodeCompleted", instance, details);
        }

        @Override
        public void onEdgeFollowed(WorkflowInstance instance, WorkflowEdge edge) {
            record("edgeFollowed", instance, MAPPER.createObjectNode().put("edgeId", edge.id()));
        }

        @Override
        public void onWorkflowCompleted(WorkflowInstance instance) {
            record("workflowCompleted", instance, MAPPER.createObjectNode());
        }

        @Override
        public void onWorkflowFailed(WorkflowInstance instance, Exception error) {
            ObjectNode details = MAPPER.createObjectNode();
            details.set("error", Observations.error(error));
            record("workflowFailed", instance, details);
        }

        @Override
        public void onWorkflowCancelled(WorkflowInstance instance) {
            record("workflowCancelled", instance, MAPPER.createObjectNode());
        }
    }
}
