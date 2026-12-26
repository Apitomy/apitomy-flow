package io.apitomy.flow.engine;

import io.apitomy.flow.model.*;
import io.apitomy.flow.spi.*;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.JsonNodeFactory;
import tools.jackson.databind.node.MissingNode;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static io.apitomy.flow.TestWorkflows.*;
import static org.junit.jupiter.api.Assertions.*;

/**
 * Tests that Jackson scalar nodes held directly in context/event maps and lists behave in expressions like
 * the plain values they represent, in every place the engine evaluates or compares them.
 */
class JacksonScalarExpressionTest {

    private static final JsonMapper MAPPER = new JsonMapper();
    private static final JsonNodeFactory JSON = JsonNodeFactory.instance;
    private static final BigInteger BIG = new BigInteger("123456789012345678901234567890");

    private final ConditionEvaluator evaluator = new ConditionEvaluator();
    private final WorkflowEngine engine = new WorkflowEngine(NodeExecutorProvider.fromList(), List.of(), null);

    /** A context whose scalars are Jackson nodes, directly in maps and lists and below nested trees. */
    private static Map<String, Object> context() {
        Map<String, Object> context = new LinkedHashMap<>();
        context.put("status", JSON.stringNode("approved"));
        context.put("blank", JSON.stringNode(""));
        context.put("score", JSON.numberNode(85));
        context.put("id", JSON.numberNode(5_000_000_000L));
        context.put("ratio", JSON.numberNode(0.5));
        context.put("rate", JSON.numberNode(0.1f));
        context.put("small", JSON.numberNode((short) 7));
        context.put("huge", JSON.numberNode(BIG));
        context.put("yes", JSON.booleanNode(true));
        context.put("no", JSON.booleanNode(false));
        context.put("none", JSON.nullNode());
        context.put("blob", JSON.binaryNode(new byte[] {1, 2, 3}));
        context.put("pojo", JSON.pojoNode("wrapped"));
        context.put("list", new ArrayList<>(Arrays.asList(JSON.stringNode("a"), JSON.numberNode(2),
            Map.of("deep", JSON.stringNode("d")), JSON.arrayNode().add("x").add(0.1f).add(BIG))));
        context.put("tree", JSON.objectNode().put("name", "n").put("rate", 0.1f).put("huge", BIG));
        return context;
    }

    private static Workflow single(WorkflowNode node) {
        return new Workflow("w", "W", null, null, List.of(startNode("start"), node, endNode("end")),
            List.of(edge("e1", "start", node.id()), edge("e2", node.id(), "end")));
    }

    @Test
    void conditionsSeePlainValues() {
        Map<String, Object> context = context();
        for (String expression : List.of(
                "context.status == 'approved'", "context['status'] == 'approved'", "context.status != 'rejected'",
                "context.score == 85", "context.score > 80 && context.score < 90", "context.id > 4999999999",
                "context.ratio == 0.5", "context.rate == 0.1", "context.small + 1 == 8", "context.huge > 1",
                "context.yes", "!context.no", "context.yes ? !context.no : false",
                "context.none == null", "empty context.none", "empty context.blank", "!(empty context.status)",
                "context.missing == null", "('is ' += context.status) == 'is approved'", "context.score * 2 == 170",
                "context.list[0] == 'a'", "context.list[1] + 1 == 3", "context.list[2].deep == 'd'",
                "context.list[3][0] == 'x'", "context.list[3][1] == 0.1", "context.list[3][2] > 1",
                "context.tree.name == 'n'", "context.tree.rate == 0.1", "context.tree.huge == context.huge")) {
            assertTrue(evaluator.evaluate(expression, context), expression);
        }
    }

    @Test
    void resolvedValuesEqualThoseAfterJsonRoundTrip() {
        Map<String, Object> context = context();
        @SuppressWarnings("unchecked")
        Map<String, Object> plain = MAPPER.readValue(MAPPER.writeValueAsString(context), Map.class);
        List<String> expressions = new ArrayList<>(List.of("context.list[0]", "context.list[1]",
            "context.list[2].deep", "context.list[3][0]", "context.list[3][1]", "context.list[3][2]",
            "context.tree.name", "context.tree.rate", "context.tree.huge", "context.missing",
            "context.yes ? context.status : context.none", "context.status += context.score", "context.score + 0.5"));
        context.keySet().stream().filter(key -> !List.of("list", "tree").contains(key))
            .forEach(key -> expressions.add("context." + key));
        for (String expression : expressions) {
            assertEquals(evaluator.resolve(expression, plain), evaluator.resolve(expression, context), expression);
        }
    }

    @Test
    void unwrapsDecimalMissingAndArrayElementsButKeepsContainers() {
        JsonNode tree = JSON.objectNode().set("items", JSON.arrayNode().add(1));
        Map<String, Object> context = Map.of("price", JSON.numberNode(new BigDecimal("19.990")),
            "absent", MissingNode.getInstance(), "array", new Object[] {JSON.stringNode("a")}, "tree", tree,
            "nested", JSON.pojoNode(JSON.stringNode("inner")));

        assertEquals(19.99, evaluator.resolve("context.price", context));
        assertTrue(evaluator.evaluate("context.price > 19", context));
        assertNull(evaluator.resolve("context.absent", context));
        assertEquals("a", evaluator.resolve("context.array[0]", context));
        assertEquals("inner", evaluator.resolve("context.nested", context));
        assertSame(tree, evaluator.resolve("context.tree", context));
        assertSame(tree.get("items"), evaluator.resolve("context.tree.items", context));
    }

    @Test
    void decimalsEqualTheSameLiteralWithoutLosingDigits() {
        BigDecimal precise = new BigDecimal("0.12345678901234567890");
        Map<String, Object> context = Map.of("price", JSON.numberNode(new BigDecimal("19.990")),
            "whole", JSON.numberNode(new BigDecimal("5")), "ten", JSON.numberNode(new BigDecimal("1E+1")),
            "precise", JSON.numberNode(precise), "huge", JSON.numberNode(new BigDecimal("1.5E+400")));

        for (String condition : List.of("context.price == 19.99", "context.whole == 5", "context.ten == 10",
                "context.price != 20", "context.precise > 0.1", "context.huge > 1")) {
            assertTrue(evaluator.evaluate(condition, context), condition);
        }
        assertEquals(precise, evaluator.resolve("context.precise", context));
        assertEquals("5", evaluator.resolve("context.whole", context).toString());
    }

    @Test
    void emptyAndLengthReadContainerNodes() {
        Map<String, Object> context = Map.of("none", JSON.arrayNode(), "blank", JSON.objectNode(),
            "items", JSON.arrayNode().add(0).add("b"), "object", JSON.objectNode().put("length", "own"),
            "tree", JSON.objectNode().set("none", JSON.arrayNode()), "zero", JSON.numberNode(0));
        for (String condition : List.of("empty context.none", "empty context.blank", "empty context.tree.none",
                "!empty context.items", "!empty context.object", "!empty context.zero", "context.items.length == 2",
                "context['items']['length'] == 2", "context.none.length == 0", "context.tree.none.length == 0",
                "context.object.length == 'own'", "context.blank.length == null", "context.items.size == null")) {
            assertTrue(evaluator.evaluate(condition, context), condition);
        }
    }

    @Test
    void emptyAndLengthReadContainerNodesInEventMatch() {
        Workflow workflow = single(receiveEventNode("wait", "t",
            List.of("empty event.findings", "event.labels.length == 1"), List.of()));
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());

        assertTrue(engine.matchesEvent(workflow, instance,
            Map.of("type", "t", "findings", JSON.arrayNode(), "labels", JSON.arrayNode().add("a"))));
        assertFalse(engine.matchesEvent(workflow, instance,
            Map.of("type", "t", "findings", JSON.arrayNode().add(1), "labels", JSON.arrayNode().add("a"))));
    }

    @Test
    void decimalComparisonsAreTheSameAfterReload() {
        Map<String, Object> plain = Map.of("total", new BigDecimal("100.00"), "price", new BigDecimal("19.99"));
        Map<String, Object> nodes = Map.of("total", JSON.numberNode(new BigDecimal("100.00")),
            "price", JSON.numberNode(new BigDecimal("19.99")));
        @SuppressWarnings("unchecked")
        Map<String, Object> reloaded = MAPPER.readValue(MAPPER.writeValueAsString(plain), Map.class);
        for (Map<String, Object> context : List.of(plain, nodes, reloaded)) {
            for (String operator : List.of("==", "!=", "<", ">", "<=", ">=")) {
                boolean expected = operator.contains("=") && !operator.equals("!=");
                assertEquals(expected, evaluator.evaluate("context.total " + operator + " 100", context), operator);
                assertEquals(expected, evaluator.evaluate("context.price " + operator + " 19.99", context), operator);
            }
        }
    }

    @Test
    void edgeConditionReadsScalarNodeFromExecutorOutput() {
        NodeExecutor review = new NodeExecutor() {
            @Override
            public String actionType() { return "review"; }

            @Override
            public NodeResult execute(NodeExecutionContext context) {
                return new NodeResult(NodeResultStatus.COMPLETED, Map.of("status", JSON.stringNode("approved")));
            }
        };
        Workflow workflow = new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("review", "review"), endNode("approved"), endNode("other")),
            List.of(edge("e1", "start", "review"),
                edge("e2", "review", "approved", "context.status == 'approved'", 0),
                defaultEdge("e3", "review", "other")));

        WorkflowInstance instance = new WorkflowEngine(NodeExecutorProvider.fromList(review), List.of(), null)
            .startWorkflow(workflow, Map.of());

        assertEquals(InstanceStatus.COMPLETED, instance.status());
        assertEquals("approved", instance.history().getLast().nodeId());
        assertEquals(JSON.stringNode("approved"), instance.context().get("status"), "stored state is unchanged");
    }

    @Test
    void matchesEventBuiltFromParsedFields() {
        WorkflowNode node = new WorkflowNode("wait", NodeType.RECEIVE_EVENT, "Wait", Map.of(
            "eventType", "pr-merged",
            "match", List.of("event.repository == context.repository", "event.number > 41", "event.merged"),
            "correlationKey", Map.of("subscriptionKey", "context.pr", "eventKey", "event.id")), new Position(0, 0));
        Workflow workflow = single(node);
        WorkflowInstance instance = engine.startWorkflow(workflow,
            Map.of("repository", JSON.stringNode("apitomy/flow"), "pr", JSON.stringNode("PR-42")));
        Map<String, Object> event = new LinkedHashMap<>();
        MAPPER.readTree("""
            {"type": "pr-merged", "id": "PR-42", "repository": "apitomy/flow", "number": 42, "merged": true}
            """).properties().forEach(field -> event.put(field.getKey(), field.getValue()));

        assertEquals("PR-42", engine.getReceiveEventInfo(workflow, instance).subscriptionKey());
        assertEquals("PR-42", engine.evaluateEventKey(workflow, "wait", event));
        assertTrue(engine.matchesEvent(workflow, instance, event));

        event.put("type", JSON.stringNode("pr-opened"));
        assertFalse(engine.matchesEvent(workflow, instance, event));
        event.put("type", JSON.nullNode());
        assertFalse(engine.matchesEvent(workflow, instance, event));
    }

    @Test
    void nullNodeCorrelationKeysNeverMatch() {
        Workflow workflow = single(new WorkflowNode("wait", NodeType.RECEIVE_EVENT, "Wait", Map.of("eventType", "t",
            "correlationKey", Map.of("subscriptionKey", "context.key", "eventKey", "event.key")), new Position(0, 0)));
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of("key", JSON.nullNode()));

        assertNull(engine.getReceiveEventInfo(workflow, instance).subscriptionKey());
        assertFalse(engine.matchesEvent(workflow, instance, Map.of("type", "t", "key", JSON.nullNode())));
    }

    @Test
    void humanTaskTextAndInputsUsePlainValues() {
        Workflow workflow = single(new WorkflowNode("task", NodeType.HUMAN_TASK, "Task", Map.of(
            "title", "context.status", "body", "Is ${context.status}, ${context.score}${context.none}.",
            "inputs", Map.of("status", "context.status", "score", "context.score", "none", "context.none",
                "tree", "context.tree")), new Position(0, 0)));
        WorkflowInstance instance = engine.startWorkflow(workflow, context());

        HumanTaskInfo info = engine.getHumanTaskInfo(workflow, instance);
        assertEquals("approved", info.title());
        assertEquals("Is approved, 85.", info.body());
        Map<String, Object> expected = new LinkedHashMap<>(Map.of("status", "approved", "score", 85,
            "tree", context().get("tree")));
        expected.put("none", null);
        assertEquals(expected, info.inputs());
        assertEquals(expected, instance.history().getLast().input());
    }

    @Test
    void nullNodeTitleFallsBackToNodeName() {
        Workflow workflow = single(new WorkflowNode("task", NodeType.HUMAN_TASK, "Task",
            Map.of("title", "context.none"), new Position(0, 0)));
        WorkflowInstance instance = engine.startWorkflow(workflow, context());

        assertEquals("Task", engine.getHumanTaskInfo(workflow, instance).title());
    }

    @Test
    void outputMappingsWritePlainScalars() {
        Workflow workflow = single(receiveEventNode("wait", "t", List.of(), List.of(
            Map.of("contextKey", "owner", "expression", "event.owner"),
            Map.of("contextKey", "total", "expression", "event.count + 1"),
            Map.of("contextKey", "none", "expression", "event.none"))));
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());

        WorkflowInstance completed = engine.completeNode(workflow, instance, "wait", new NodeResult(NodeResultStatus.COMPLETED,
            Map.of("owner", JSON.stringNode("alice"), "count", JSON.numberNode(2), "none", JSON.nullNode())));

        assertEquals("alice", completed.context().get("owner"));
        assertEquals(3L, completed.context().get("total"));
        assertTrue(completed.context().containsKey("none"));
        assertNull(completed.context().get("none"));
    }
}
