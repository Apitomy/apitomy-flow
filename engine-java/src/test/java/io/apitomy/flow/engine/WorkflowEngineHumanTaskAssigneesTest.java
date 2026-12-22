package io.apitomy.flow.engine;

import io.apitomy.flow.model.*;
import io.apitomy.flow.spi.*;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.JsonNodeFactory;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static io.apitomy.flow.TestWorkflows.*;
import static org.junit.jupiter.api.Assertions.*;

/**
 * Tests the human-task {@code assignees} expressions exposed through {@link WorkflowEngine#getHumanTaskInfo}
 * and recorded on the node's history entry: every entry is an EL expression, and an entry that fails or does
 * not yield a scalar value is dropped without blocking the task.
 */
class WorkflowEngineHumanTaskAssigneesTest {

    private final WorkflowEngine engine = new WorkflowEngine(NodeExecutorProvider.fromList(), List.of(), null);

    private static Workflow workflow(List<String> assignees) {
        Map<String, Object> config = new HashMap<>(Map.of("description", "d"));
        if (assignees != null) config.put("assignees", assignees);
        return new Workflow("wf", "WF", null, null,
            List.of(startNode("start"),
                new WorkflowNode("task", NodeType.HUMAN_TASK, "Review Task", config, new Position(200, 0)),
                endNode("end")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "end")));
    }

    private List<String> assignees(List<String> configured, Map<String, Object> context) {
        Workflow workflow = workflow(configured);
        WorkflowInstance instance = engine.startWorkflow(workflow, context);
        assertEquals(InstanceStatus.WAITING, instance.status());
        return engine.getHumanTaskInfo(workflow, instance).assignees();
    }

    @Test
    void resolvesLiteralsAndExpressionsInOrder() {
        assertEquals(List.of("alice", "bob", "team-red", "42"),
            assignees(List.of("'alice'", "context.event.owner", "'team-' += context.team", "context.id"),
                Map.of("event", Map.of("owner", "bob"), "team", "red", "id", 42)));
    }

    @Test
    void dropsFailingNullAndBlankEntries() {
        assertEquals(List.of("bob"), assignees(List.of("context.missing", "'unterminated", "alice", " ", "'bob'"), Map.of()));
    }

    @Test
    void dropsObjectAndListResults() {
        assertEquals(List.of("bob"), assignees(List.of("context.list", "context.map", "'bob'"),
            Map.of("list", List.of("a"), "map", Map.of("a", 1))));
    }

    @Test
    void readsJacksonScalarsAndDropsJacksonNullsAndJavaArrays() {
        JsonNodeFactory json = JsonNodeFactory.instance;
        assertEquals(List.of("alice", "42", "true"),
            assignees(List.of("context.text", "context.number", "context.flag", "context.none", "context.array"),
                Map.of("text", json.stringNode("alice"), "number", json.numberNode(42), "flag", json.booleanNode(true),
                    "none", json.nullNode(), "array", new String[] {"bob"})));
    }

    @Test
    void absentOrEmptyAssigneesAreEmptyAndNotRecorded() {
        for (List<String> configured : Arrays.<List<String>>asList(null, List.of())) {
            Workflow workflow = workflow(configured);
            WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
            assertEquals(List.of(), engine.getHumanTaskInfo(workflow, instance).assignees());
            assertNull(instance.history().getLast().assignees());
        }
    }

    @Test
    void recordsAssigneesAtEntryAndPreservesThemOnCompletion() throws Exception {
        Workflow workflow = workflow(List.of("context.owner"));
        WorkflowInstance parked = engine.startWorkflow(workflow, Map.of("owner", "alice"));
        assertEquals(List.of("alice"), parked.history().getLast().assignees());

        JsonMapper mapper = new JsonMapper();
        WorkflowInstance restored = mapper.readValue(mapper.writeValueAsString(parked), WorkflowInstance.class);
        WorkflowInstance completed = engine.completeCurrentNode(workflow, restored,
            new NodeResult(NodeResultStatus.COMPLETED, Map.of("owner", "bob")));
        assertEquals(List.of("alice"), completed.history().get(1).assignees());
        assertNull(completed.history().getFirst().assignees());
    }

    @Test
    void legacyConstructorsHaveNoAssignees() {
        assertEquals(List.of(), new HumanTaskInfo("id", "Name", "d", Map.of(), List.of(), "T", "B").assignees());
        assertEquals(List.of(), new HumanTaskInfo("id", "Name", "d", Map.of(), List.of()).assignees());
        assertNull(new HistoryEntry("n", "N", null, null, null, null, null, "root", null, "T", "B").assignees());
    }

    @Test
    void recordsOwnTheirAssignees() {
        List<String> supplied = new ArrayList<>(List.of("a"));
        HumanTaskInfo info = new HumanTaskInfo("id", "Name", "d", Map.of(), List.of(), "T", "B", supplied, null);
        HistoryEntry entry = new HistoryEntry("n", "N", null, null, null, null, null, "root", null, "T", "B", supplied, null);
        supplied.add("b");
        assertEquals(List.of("a"), info.assignees());
        assertEquals(List.of("a"), entry.assignees());
    }
}
