package io.apitomy.flow.tck;

import io.apitomy.flow.engine.ConditionEvaluationException;
import io.apitomy.flow.engine.WorkflowValidationException;
import io.apitomy.flow.model.ActiveBranch;
import io.apitomy.flow.model.HistoryEntry;
import io.apitomy.flow.model.WorkflowInstance;
import io.apitomy.flow.spi.WorkflowError;
import io.apitomy.flow.validation.ValidationProblem;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.List;
import java.util.Locale;

/**
 * Converts actual Java engine values, instances and exceptions into protocol observation JSON. Every field
 * is read from the real object; nothing is derived from topology or expected results.
 */
final class Observations {

    /** Shared mapper used for all adapter serialization. */
    static final JsonMapper MAPPER = new JsonMapper();

    private Observations() {
    }

    /**
     * Exports a behavioral checkpoint of an instance: status, cursor, context, branches, join arrivals,
     * failure reason and history with timestamps reduced to a completion flag.
     *
     * @param instance the actual instance returned by the engine
     * @return the checkpoint state object
     */
    static ObjectNode checkpoint(WorkflowInstance instance) {
        ObjectNode state = MAPPER.createObjectNode();
        state.put("instanceId", instance.id());
        state.put("workflowId", instance.workflowId());
        state.put("status", instance.status() == null ? null : lower(instance.status()));
        state.put("currentNodeId", instance.currentNodeId());
        state.set("context", MAPPER.valueToTree(instance.context()));
        ArrayNode branches = state.putArray("activeBranches");
        for (ActiveBranch branch : instance.activeBranches()) {
            branches.addObject().put("branchId", branch.branchId()).put("nodeId", branch.nodeId());
        }
        ObjectNode arrivals = state.putObject("joinArrivals");
        instance.joinArrivals().forEach((joinId, edgeIds) -> arrivals.set(joinId, MAPPER.valueToTree(edgeIds)));
        state.put("failureReason", instance.failureReason());
        ArrayNode history = state.putArray("history");
        for (HistoryEntry entry : instance.history()) {
            ObjectNode visit = history.addObject();
            visit.put("nodeId", entry.nodeId());
            visit.put("branchId", entry.branchId());
            visit.put("edgeId", entry.edgeId());
            visit.put("completed", entry.completedOn() != null);
            visit.set("output", MAPPER.valueToTree(entry.output()));
            if (entry.input() != null) {
                visit.set("input", MAPPER.valueToTree(entry.input()));
            }
            if (entry.title() != null) {
                visit.put("title", entry.title());
            }
            if (entry.body() != null) {
                visit.put("body", entry.body());
            }
            if (entry.assignees() != null) {
                visit.set("assignees", MAPPER.valueToTree(entry.assignees()));
            }
        }
        return state;
    }

    /**
     * Serializes an info record ({@code ActionInfo}, {@code HumanTaskInfo}, {@code ReceiveEventInfo},
     * {@code WaitInfo}) as the protocol {@code nodeInfo} shape. Durations keep the canonical ISO-8601
     * {@code java.time.Duration} form; the receive-event lookback mode uses the lowercase-hyphenated spelling.
     *
     * @param info the actual info returned by the engine, or {@code null}
     * @return the info observation, or a JSON null
     */
    static JsonNode info(Object info) {
        JsonNode node = MAPPER.valueToTree(info);
        if (node instanceof ObjectNode object && object.path("lookback") instanceof ObjectNode lookback
            && lookback.path("mode").isString()) {
            lookback.put("mode", lookback.path("mode").asString().toLowerCase(Locale.ROOT).replace('_', '-'));
        }
        return node;
    }

    /**
     * Encodes an expression result with a type tag. Only {@code json} and {@code nonFinite} exist; a value
     * with no JSON form yields {@code null} and the caller reports an {@code unrepresentableValue} harness error.
     *
     * @param value the evaluated value
     * @return the typed value, or {@code null} when the value is unrepresentable
     */
    static ObjectNode typedValue(Object value) {
        ObjectNode typed = MAPPER.createObjectNode();
        if (value instanceof Double || value instanceof Float) {
            double d = ((Number) value).doubleValue();
            if (!Double.isFinite(d)) {
                return typed.put("kind", "nonFinite")
                    .put("value", Double.isNaN(d) ? "NaN" : d > 0 ? "Infinity" : "-Infinity");
            }
        }
        if (!isJson(value)) {
            return null;
        }
        typed.put("kind", "json");
        typed.set("value", MAPPER.valueToTree(value));
        return typed;
    }

    private static boolean isJson(Object value) {
        if (value == null || value instanceof String || value instanceof Boolean) {
            return true;
        }
        if (value instanceof Double || value instanceof Float) {
            return Double.isFinite(((Number) value).doubleValue());
        }
        if (value instanceof Number) {
            return value instanceof Long || value instanceof Integer || value instanceof Short
                || value instanceof Byte || value instanceof java.math.BigInteger
                || value instanceof java.math.BigDecimal;
        }
        if (value instanceof JsonNode) {
            return true;
        }
        if (value instanceof java.util.Map<?, ?> map) {
            return map.entrySet().stream().allMatch(entry -> entry.getKey() instanceof String
                && isJson(entry.getValue()));
        }
        if (value instanceof List<?> list) {
            return list.stream().allMatch(Observations::isJson);
        }
        return false;
    }

    /**
     * Returns whether an exception has a semantic category other than the {@code harness} fallback.
     *
     * @param error the exception
     * @return {@code true} when {@link #error(Throwable)} maps it explicitly
     */
    static boolean isMapped(Throwable error) {
        return error instanceof WorkflowError || error instanceof WorkflowValidationException
            || error instanceof ConditionEvaluationException || error instanceof ScriptedHost.ScriptedFailure
            || error instanceof ScriptedHost.HarnessFailure || error instanceof IllegalStateException
            || error instanceof IllegalArgumentException || error instanceof NullPointerException;
    }

    /**
     * Normalizes an exception to the closed semantic categories of protocol.schema.json
     * ({@code normalizedError}). Java mapping: WorkflowError to workflow-error (with phase),
     * WorkflowValidationException to validation, ConditionEvaluationException to expression,
     * IllegalStateException to invalid-call, IllegalArgumentException/NullPointerException to
     * invalid-argument, scripted throws to scripted, and anything else to harness.
     *
     * @param error the thrown exception, or {@code null}
     * @return the normalized error, or {@code null} when there is none
     */
    static ObjectNode error(Throwable error) {
        if (error == null) {
            return null;
        }
        ObjectNode normalized = MAPPER.createObjectNode();
        if (error instanceof WorkflowError workflowError) {
            normalized.put("category", "workflow-error");
            normalized.put("phase", lower(workflowError.phase()));
            putIfPresent(normalized, "nodeId", workflowError.nodeId());
            putIfPresent(normalized, "edgeId", workflowError.edgeId());
            putIfPresent(normalized, "expression", workflowError.expression());
            putIfPresent(normalized, "field", workflowError.field());
        } else if (error instanceof WorkflowValidationException) {
            normalized.put("category", "validation");
        } else if (error instanceof ConditionEvaluationException evaluation) {
            normalized.put("category", "expression");
            putIfPresent(normalized, "expression", evaluation.expression());
        } else if (error instanceof IllegalStateException) {
            normalized.put("category", "invalid-call");
        } else if (error instanceof IllegalArgumentException || error instanceof NullPointerException) {
            normalized.put("category", "invalid-argument");
        } else if (error instanceof ScriptedHost.ScriptedFailure) {
            normalized.put("category", "scripted");
        } else {
            normalized.put("category", "harness");
        }
        putIfPresent(normalized, "message", error.getMessage());
        return normalized;
    }

    /**
     * Serializes validation problems as code/severity/node/edge/field tuples (Java problems carry no field, so it is null) in engine order.
     *
     * @param problems the actual problems
     * @return the problem array
     */
    static ArrayNode problems(List<ValidationProblem> problems) {
        ArrayNode array = MAPPER.createArrayNode();
        for (ValidationProblem problem : problems) {
            array.addObject()
                .put("code", problem.code())
                .put("severity", lower(problem.severity()))
                .put("nodeId", problem.nodeId())
                .put("edgeId", problem.edgeId())
                .putNull("field");
        }
        return array;
    }

    /**
     * Converts an enum constant to its lower-hyphenated wire spelling.
     *
     * @param value the enum constant
     * @return e.g. {@code RESULT_VALIDATION} becomes {@code result-validation}
     */
    static String lower(Enum<?> value) {
        return value.name().toLowerCase(Locale.ROOT).replace('_', '-');
    }

    private static void putIfPresent(ObjectNode node, String field, String value) {
        if (value != null) {
            node.put(field, value);
        }
    }
}
