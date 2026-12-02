package io.apitomy.flow.model;

import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;
import io.apitomy.flow.TestWorkflows;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Tests Jackson serialization and deserialization of workflow models: round-trip
 * fidelity for workflows and instances, kebab-case enum serialization for node
 * types and instance status, and workflow helper methods like findStartNode and
 * getOutgoingEdges.
 */
class WorkflowSerializationTest {

    private ObjectMapper mapper;

    @BeforeEach
    void setUp() {
        mapper = new JsonMapper();
    }

    @Test
    void workflowRoundTrips() throws Exception {
        Workflow workflow = TestWorkflows.simpleActionWorkflow("analyze");
        String json = mapper.writeValueAsString(workflow);
        Workflow deserialized = mapper.readValue(json, Workflow.class);
        assertEquals(workflow, deserialized);
    }

    @Test
    void nodeTypesSerializeAsKebabCase() throws Exception {
        WorkflowNode node = TestWorkflows.humanTaskNode("ht-1");
        String json = mapper.writeValueAsString(node);
        assertTrue(json.contains("\"human-task\""), "NodeType should serialize as kebab-case");
    }

    @Test
    void workflowInstanceRoundTrips() throws Exception {
        WorkflowInstance instance = WorkflowInstance.builder()
            .id("inst-1").workflowId("wf-1").currentNodeId("task-1")
            .status(InstanceStatus.WAITING)
            .context(Map.of("key", "value"))
            .history(List.of(new HistoryEntry("start", "Start", null, null, Instant.now(), Instant.now(), Map.of())))
            .createdOn(Instant.now()).updatedOn(Instant.now())
            .build();
        String json = mapper.writeValueAsString(instance);
        WorkflowInstance deserialized = mapper.readValue(json, WorkflowInstance.class);
        assertEquals(instance.id(), deserialized.id());
        assertEquals(instance.status(), deserialized.status());
        assertEquals("value", deserialized.context().get("key"));
    }

    @Test
    void instanceStatusSerializesAsLowerCase() throws Exception {
        String json = mapper.writeValueAsString(InstanceStatus.WAITING);
        assertEquals("\"waiting\"", json);
    }

    @Test
    void workflowHelperMethods() {
        Workflow workflow = TestWorkflows.simpleActionWorkflow("analyze");
        assertTrue(workflow.findStartNode().isPresent());
        assertEquals(NodeType.START, workflow.findStartNode().get().type());
        assertTrue(workflow.findNodeById("action").isPresent());
        assertTrue(workflow.findNodeById("nonexistent").isEmpty());
        assertEquals(1, workflow.getOutgoingEdges("start").size());
        assertEquals("action", workflow.getOutgoingEdges("start").getFirst().target());
    }

    @Test
    void nullConfigDefaultsToEmptyMap() {
        WorkflowNode node = new WorkflowNode("test", NodeType.ACTION, "Test", null, new Position(0, 0));
        assertNotNull(node.config(), "Null config should default to empty map");
        assertTrue(node.config().isEmpty());
    }

    @Test
    void nullConfigRoundTrips() throws Exception {
        WorkflowNode node = new WorkflowNode("test", NodeType.ACTION, "Test", null, new Position(0, 0));
        String json = mapper.writeValueAsString(node);
        WorkflowNode deserialized = mapper.readValue(json, WorkflowNode.class);
        assertNotNull(deserialized.config());
        assertTrue(deserialized.config().isEmpty());
    }

    /**
     * Jackson 3 enables {@code FAIL_ON_NULL_FOR_PRIMITIVES} by default; edges written without the
     * {@code NON_DEFAULT} {@code isTimeout} flag (or by older hosts) must still deserialize.
     */
    @Test
    void edgeWithoutPrimitiveFlagsDeserializesWithJackson3Defaults() throws Exception {
        WorkflowEdge edge = mapper.readValue("""
            {"id":"e","source":"a","target":"b"}
            """, WorkflowEdge.class);
        assertEquals(0, edge.priority());
        assertFalse(edge.isDefault());
        assertFalse(edge.isTimeout());
        assertFalse(mapper.writeValueAsString(edge).contains("isTimeout"));
        WorkflowEdge nulls = mapper.readValue("""
            {"id":"e","source":"a","target":"b","priority":null,"isDefault":null,"isTimeout":null}
            """, WorkflowEdge.class);
        assertEquals(edge, nulls);
        assertEquals(new Position(0, 0), mapper.readValue("{}", Position.class));
        assertFalse(mapper.readValue("{\"name\":\"n\",\"type\":\"string\"}", OutputDefinition.class).required());
    }

    /** Wire format written by Jackson 2 hosts must remain readable and be re-written identically. */
    @Test
    void instanceWireFormatIsStableAcrossJacksonVersions() throws Exception {
        String json = """
            {"id":"i","workflowId":"w","currentNodeId":"task","status":"waiting","context":{"k":"v"},\
            "history":[{"nodeId":"start","nodeName":"Start","enteredOn":"2026-01-02T03:04:05Z",\
            "completedOn":"2026-01-02T03:04:06Z","output":{}}],\
            "createdOn":"2026-01-02T03:04:05Z","updatedOn":"2026-01-02T03:04:06.123Z"}
            """;
        WorkflowInstance instance = mapper.readValue(json, WorkflowInstance.class);
        assertEquals(InstanceStatus.WAITING, instance.status());
        assertEquals(Instant.parse("2026-01-02T03:04:06.123Z"), instance.updatedOn());
        String written = mapper.writeValueAsString(instance);
        assertTrue(written.contains("\"status\":\"waiting\""), written);
        assertTrue(written.contains("\"createdOn\":\"2026-01-02T03:04:05Z\""), written);
        assertTrue(written.contains("\"enteredOn\":\"2026-01-02T03:04:05Z\""), written);
        assertEquals(instance, mapper.readValue(written, WorkflowInstance.class));
    }
}
