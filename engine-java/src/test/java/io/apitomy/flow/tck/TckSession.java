package io.apitomy.flow.tck;

import io.apitomy.flow.changeset.ChangeSetResult;
import io.apitomy.flow.changeset.ChangeSets;
import io.apitomy.flow.changeset.ContentRevision;
import io.apitomy.flow.engine.ConditionEvaluationException;
import io.apitomy.flow.engine.ConditionEvaluator;
import io.apitomy.flow.engine.ParallelRegions;
import io.apitomy.flow.engine.TckTemplateProbe;
import io.apitomy.flow.engine.WorkflowEngine;
import io.apitomy.flow.engine.WorkflowValidationException;
import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;
import io.apitomy.flow.model.WorkflowInstance;
import io.apitomy.flow.model.WorkflowNode;
import io.apitomy.flow.spi.NodeResult;
import io.apitomy.flow.spi.NodeResultStatus;
import io.apitomy.flow.validation.WorkflowValidator;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.Locale;
import java.util.Map;
import java.util.UUID;

import static io.apitomy.flow.tck.Observations.MAPPER;

/**
 * One isolated request: a fresh scripted host, engine, workflow and instance. Every command calls existing
 * public production APIs; engine exceptions become error observations, while adapter/script faults become
 * harness errors.
 */
final class TckSession {

    private final ConditionEvaluator evaluator = new ConditionEvaluator();
    private ScriptedHost host;
    private WorkflowEngine engine;
    private Workflow workflow;
    private WorkflowInstance instance;

    /**
     * Executes an {@code execute}, {@code export} or {@code import} request in a fresh session.
     *
     * @param request the validated request
     * @return the observation (or export) response
     */
    ObjectNode execute(JsonNode request) {
        String operation = request.path("operation").asString();
        host = new ScriptedHost(request.path("host"), this::startNodeId);
        engine = new WorkflowEngine(host.provider(), host.listeners(), host.errorHandler());
        ObjectNode response = MAPPER.createObjectNode();
        response.put("protocolVersion", 1);
        response.put("requestId", request.path("requestId").asString());
        ArrayNode observations = response.putArray("observations");
        if ("import".equals(operation)) {
            try {
                workflow = MAPPER.treeToValue(request.path("workflow"), Workflow.class);
                instance = MAPPER.treeToValue(request.path("instance"), WorkflowInstance.class);
            } catch (RuntimeException error) {
                host.harnessError("adapterFailure", "cannot import runtime wire: " + error.getMessage());
            }
        }
        for (JsonNode command : request.path("program")) {
            String commandId = command.path("id").asString();
            host.setCommandId(commandId);
            ObjectNode observation = observations.addObject().put("commandId", commandId);
            try {
                run(command, observation);
            } catch (RuntimeException error) {
                host.harnessError("adapterFailure", command.path("op").asString() + " failed in the adapter: "
                    + error);
            }
        }
        ArrayNode harnessErrors = host.finish();
        if ("export".equals(operation) || "import".equals(operation)) {
            response.set("workflow", workflow == null ? MAPPER.createObjectNode() : MAPPER.valueToTree(workflow));
            response.set("instance", instance == null ? MAPPER.createObjectNode() : MAPPER.valueToTree(instance));
            if (instance == null && "export".equals(operation)) {
                host.harnessError("adapterFailure", "export program produced no runtime instance");
            }
        }
        if (!harnessErrors.isEmpty()) {
            response.set("harnessErrors", harnessErrors);
        }
        return response;
    }

    private void run(JsonNode command, ObjectNode observation) {
        switch (command.path("op").asString()) {
            case "expression" -> expression(command, observation);
            case "template" -> template(command, observation);
            case "validate" -> validate(command, observation);
            case "definitionRoundTrip" -> definitionRoundTrip(command, observation);
            case "topology" -> topology(command, observation);
            case "revision" -> observation.put("revision", ContentRevision.of(command.path("document")));
            case "applyChanges" -> applyChanges(command, observation);
            case "start", "complete", "cancel", "timeout", "matchesEvent", "eventKey", "info", "roundTrip" ->
                runtime(command, observation);
            default -> host.harnessError("unsupportedCommand", "java-runtime-v1 does not implement '"
                + command.path("op").asString() + "'");
        }
    }

    private void expression(JsonNode command, ObjectNode observation) {
        String source = command.path("source").asString();
        Map<String, Object> context = map(command.path("context"));
        Map<String, Object> event = command.has("event") ? map(command.path("event")) : null;
        observation.put("classification", evaluator.classify(source).name().toLowerCase(Locale.ROOT));
        try {
            Object value = event == null ? evaluator.resolve(source, context)
                : evaluator.resolve(source, context, event);
            ObjectNode typed = Observations.typedValue(value);
            if (typed == null) {
                host.harnessError("unrepresentableValue", "expression produced a value with no JSON form: "
                    + value.getClass().getName());
            } else {
                observation.set("value", typed);
            }
            observation.put("condition", event == null ? evaluator.evaluate(source, context)
                : evaluator.evaluate(source, context, event));
        } catch (Exception error) {
            observeError(observation, error);
        }
    }

    private void template(JsonNode command, ObjectNode observation) {
        String source = command.path("source").asString();
        try {
            ArrayNode segments = observation.putArray("segments");
            for (TckTemplateProbe.ProbeSegment segment : TckTemplateProbe.segments(source)) {
                segments.addObject().put("kind", segment.expression() ? "expression" : "literal")
                    .put("text", segment.text());
            }
            observation.put("classification", evaluator.classifyTemplate(source).name().toLowerCase(Locale.ROOT));
            observation.put("text", TckTemplateProbe.render(source, map(command.path("context")), evaluator));
        } catch (ConditionEvaluationException error) {
            observation.putNull("text");
            observeError(observation, error);
        } catch (IllegalArgumentException error) {
            observation.remove("segments");
            observation.put("classification", "invalid");
            observation.putNull("text");
            observation.set("error", MAPPER.createObjectNode().put("category", "template-syntax")
                .put("message", error.getMessage()));
        }
    }

    private void validate(JsonNode command, ObjectNode observation) {
        if (command.path("workflow").isNull()) {
            // WorkflowValidator.validate(null) is the public contract for a null definition (INVALID_WORKFLOW).
            observation.set("problems", Observations.problems(new WorkflowValidator().validate(null)));
            return;
        }
        Workflow parsed = parse(command.path("workflow"), observation);
        if (parsed != null) {
            observation.set("problems", Observations.problems(new WorkflowValidator().validate(parsed)));
        }
    }

    private void definitionRoundTrip(JsonNode command, ObjectNode observation) {
        Workflow parsed = parse(command.path("workflow"), observation);
        if (parsed != null) {
            observation.set("document", MAPPER.readTree(MAPPER.writeValueAsString(parsed)));
        }
    }

    private void topology(JsonNode command, ObjectNode observation) {
        Workflow parsed = parse(command.path("workflow"), observation);
        if (parsed == null) {
            return;
        }
        ParallelRegions regions = ParallelRegions.analyze(parsed);
        ObjectNode topology = observation.putObject("topology");
        ArrayNode forks = topology.putArray("forks");
        ArrayNode joins = topology.putArray("joins");
        ObjectNode arrivals = topology.putObject("joinArrivals");
        for (WorkflowNode node : parsed.nodes()) {
            if (regions.isFork(node.id())) {
                forks.addObject().put("nodeId", node.id()).put("joinNodeId", regions.joinFor(node.id()));
            }
            if (regions.isJoin(node.id())) {
                joins.add(node.id());
                ArrayNode edges = arrivals.putArray(node.id());
                for (WorkflowEdge edge : parsed.edges()) {
                    if (regions.incomingEdgeIds(node.id()).contains(edge.id())) {
                        edges.add(edge.id());
                    }
                }
            }
        }
        ArrayNode problems = topology.putArray("problems");
        regions.problems().forEach(problem -> problems.addObject().put("code", problem.code())
            .put("nodeId", problem.nodeId()));
    }

    private void applyChanges(JsonNode command, ObjectNode observation) {
        JsonNode document = command.path("document");
        JsonNode changeSet = command.path("changeSet");
        try {
            ChangeSetResult result = changeSet.has("baseRevision") ? ChangeSets.applyChecked(document, changeSet)
                : ChangeSets.apply(document, changeSet);
            if (result instanceof ChangeSetResult.Applied applied) {
                observation.set("document", applied.workflow());
            } else if (result instanceof ChangeSetResult.Rejected rejected) {
                observation.set("document", document);
                ObjectNode error = MAPPER.createObjectNode().put("category", "change-set")
                    .put("code", rejected.error().code()).put("message", rejected.error().reason());
                if (rejected.error().opIndex() != null) {
                    error.put("field", "ops/" + rejected.error().opIndex());
                }
                observation.set("error", error);
            }
        } catch (Exception error) {
            observeError(observation, error);
        }
    }

    private void runtime(JsonNode command, ObjectNode observation) {
        String op = command.path("op").asString();
        try {
            if ("start".equals(op)) {
                start(command, observation);
            } else if (workflow == null || instance == null) {
                host.harnessError("adapterFailure", op + " requires a started instance");
            } else {
                switch (op) {
                    case "complete" -> {
                        if (command.path("result").has("error")) {
                            host.harnessError("unsupportedCommand", "java-runtime-v1 NodeResult has no error "
                                + "field; complete.result.error cannot be delivered");
                            break;
                        }
                        NodeResult result = result(command.path("result"));
                        instance = command.has("nodeId")
                            ? engine.completeNode(workflow, instance, command.path("nodeId").asString(), result)
                            : engine.completeCurrentNode(workflow, instance, result);
                        observation.set("state", Observations.checkpoint(instance));
                    }
                    case "cancel" -> {
                        instance = engine.cancelWorkflow(workflow, instance);
                        observation.set("state", Observations.checkpoint(instance));
                    }
                    case "timeout" -> {
                        String timedOut = command.path("nodeId").asString();
                        instance = "human-task".equals(command.path("kind").asString("receive-event"))
                            ? engine.onHumanTaskTimeout(workflow, instance, timedOut)
                            : engine.onReceiveEventTimeout(workflow, instance, timedOut);
                        observation.set("state", Observations.checkpoint(instance));
                    }
                    case "matchesEvent" -> {
                        Map<String, Object> event = map(command.path("event"));
                        observation.put("matched", command.has("nodeId")
                            ? engine.matchesEvent(workflow, instance, command.path("nodeId").asString(), event)
                            : engine.matchesEvent(workflow, instance, event));
                    }
                    case "eventKey" -> observation.put("key", engine.evaluateEventKey(workflow,
                        command.path("nodeId").asString(), map(command.path("event"))));
                    case "info" -> observation.set("info", Observations.info(info(command)));
                    default -> {
                        workflow = MAPPER.readValue(MAPPER.writeValueAsString(workflow), Workflow.class);
                        instance = MAPPER.readValue(MAPPER.writeValueAsString(instance), WorkflowInstance.class);
                        observation.set("state", Observations.checkpoint(instance));
                    }
                }
            }
        } catch (ScriptedHost.HarnessFailure failure) {
            observeError(observation, failure);
        } catch (Exception error) {
            observeError(observation, error);
            if (error instanceof WorkflowValidationException validation) {
                observation.set("problems", Observations.problems(validation.getProblems()));
            }
        }
        observation.set("executorCalls", host.drainExecutorCalls());
        observation.set("recoveryCalls", host.drainRecoveryCalls());
        observation.set("callbacks", host.drainCallbacks());
    }

    private void observeError(ObjectNode observation, Throwable error) {
        observation.set("error", Observations.error(error));
        if (!Observations.isMapped(error)) {
            host.harnessError("adapterFailure", "unmapped exception " + error.getClass().getName() + ": "
                + error.getMessage());
        }
    }

    private void start(JsonNode command, ObjectNode observation) {
        if ("step".equals(command.path("executionMode").asString(null))) {
            host.harnessError("unsupportedCommand", "java-runtime-v1 has no step execution mode");
            return;
        }
        workflow = parse(command.path("workflow"), observation);
        if (workflow == null) {
            return;
        }
        if (command.path("parkActions").asBoolean(false)) {
            host.parkUnscriptedActions();
        }
        String instanceId = command.has("instanceId") ? command.path("instanceId").asString()
            : UUID.randomUUID().toString();
        instance = engine.startWorkflow(workflow, map(command.path("context")), instanceId);
        observation.set("state", Observations.checkpoint(instance));
    }

    private Object info(JsonNode command) {
        String nodeId = command.has("nodeId") ? command.path("nodeId").asString() : null;
        return switch (command.path("kind").asString()) {
            case "action" -> nodeId == null ? engine.getActionInfo(workflow, instance)
                : engine.getActionInfo(workflow, instance, nodeId);
            case "human-task" -> nodeId == null ? engine.getHumanTaskInfo(workflow, instance)
                : engine.getHumanTaskInfo(workflow, instance, nodeId);
            case "receive-event" -> nodeId == null ? engine.getReceiveEventInfo(workflow, instance)
                : engine.getReceiveEventInfo(workflow, instance, nodeId);
            default -> nodeId == null ? engine.getWaitInfo(workflow, instance)
                : engine.getWaitInfo(workflow, instance, nodeId);
        };
    }

    private static NodeResult result(JsonNode result) {
        JsonNode output = result.get("output");
        return new NodeResult(NodeResultStatus.valueOf(result.path("status").asString().toUpperCase(Locale.ROOT)),
            output == null ? null : MAPPER.convertValue(output, new TypeReference<Map<String, Object>>() {}));
    }

    private Workflow parse(JsonNode json, ObjectNode observation) {
        try {
            Workflow parsed = MAPPER.treeToValue(json, Workflow.class);
            if (parsed == null) {
                throw new IllegalArgumentException("workflow must be a JSON object");
            }
            return parsed;
        } catch (Exception error) {
            observation.set("error", MAPPER.createObjectNode().put("category", "definition")
                .put("message", String.valueOf(error.getMessage())));
            return null;
        }
    }

    private String startNodeId() {
        return workflow == null ? null : workflow.findStartNode().map(WorkflowNode::id).orElse(null);
    }

    private static Map<String, Object> map(JsonNode json) {
        return json.isMissingNode() || json.isNull() ? Map.of()
            : MAPPER.convertValue(json, new TypeReference<Map<String, Object>>() {});
    }
}
