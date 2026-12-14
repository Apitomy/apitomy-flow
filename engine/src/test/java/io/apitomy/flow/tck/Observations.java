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
        }
        return state;
    }

    /**
     * Encodes an expression result with a type tag so non-finite numbers and native objects are never
     * silently serialized as JSON.
     *
     * @param value the evaluated value
     * @return {@code {"kind": "json", "value": ...}}, {@code {"kind": "nonFinite", "value": "NaN"}} or
     *         {@code {"kind": "native", "type": ...}}
     */
    static ObjectNode typedValue(Object value) {
        ObjectNode typed = MAPPER.createObjectNode();
        if (value instanceof Double number && !Double.isFinite(number)
            || value instanceof Float single && !Float.isFinite(single)) {
            double d = ((Number) value).doubleValue();
            typed.put("kind", "nonFinite").put("value", Double.isNaN(d) ? "NaN" : d > 0 ? "Infinity" : "-Infinity");
            return typed;
        }
        try {
            JsonNode tree = MAPPER.valueToTree(value);
            typed.put("kind", "json");
            typed.set("value", tree);
        } catch (RuntimeException error) {
            typed.put("kind", "native").put("type", value.getClass().getName());
        }
        return typed;
    }

    /**
     * Normalizes an exception to the protocol error shape: a category plus whatever identity it carries.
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
        } else if (error instanceof IllegalArgumentException) {
            normalized.put("category", "illegal-argument");
        } else if (error instanceof IllegalStateException) {
            normalized.put("category", "illegal-state");
        } else if (error instanceof ScriptedHost.ScriptedFailure) {
            normalized.put("category", "scripted");
        } else {
            normalized.put("category", "exception");
        }
        putIfPresent(normalized, "message", error.getMessage());
        return normalized;
    }

    /**
     * Serializes validation problems as code/severity/node/edge tuples in engine order.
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
                .put("edgeId", problem.edgeId());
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
