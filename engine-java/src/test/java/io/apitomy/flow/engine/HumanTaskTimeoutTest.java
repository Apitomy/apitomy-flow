package io.apitomy.flow.engine;

import io.apitomy.flow.model.*;
import io.apitomy.flow.spi.*;
import io.apitomy.flow.validation.ValidationProblem;
import io.apitomy.flow.validation.WorkflowValidator;
import org.junit.jupiter.api.Test;

import java.time.Duration;
import java.util.List;
import java.util.Map;

import static io.apitomy.flow.TestWorkflows.*;
import static org.junit.jupiter.api.Assertions.*;

/**
 * Tests human-task timeouts: {@link HumanTaskInfo#timeout()}, {@link WorkflowEngine#onHumanTaskTimeout},
 * validation, and parallel branches.
 */
class HumanTaskTimeoutTest {

    private static final NodeResult ANSWER = new NodeResult(NodeResultStatus.COMPLETED, Map.of("approved", true));

    private final WorkflowEngine engine = new WorkflowEngine(NodeExecutorProvider.fromList(), List.of(), null);
    private final WorkflowValidator validator = new WorkflowValidator();

    /** start → task(timeout) → done | timeout → expired. */
    private Workflow timeoutWorkflow(String timeout) {
        return new Workflow("w", "W", null, null,
            List.of(startNode("start"), humanTaskNodeWithTimeout("task", timeout), endNode("done"),
                endNode("expired")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "done"),
                timeoutEdge("t1", "task", "expired")));
    }

    private List<String> codes(Workflow workflow) {
        return validator.validate(workflow).stream().map(ValidationProblem::code).toList();
    }

    @Test
    void humanTaskInfoExposesTimeout() {
        Workflow workflow = timeoutWorkflow("PT1H");
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        assertEquals(Duration.ofHours(1), engine.getHumanTaskInfo(workflow, instance).timeout());
    }

    @Test
    void humanTaskInfoTimeoutIsNullWhenNotConfigured() {
        Workflow workflow = simpleHumanTaskWorkflow();
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        assertNull(engine.getHumanTaskInfo(workflow, instance).timeout());
    }

    @Test
    void constructorsWithoutTimeoutDefaultItToNull() {
        assertNull(new HumanTaskInfo("id", "Name", "d", Map.of(), List.of()).timeout());
        assertNull(new HumanTaskInfo("id", "Name", "d", Map.of(), List.of(), "T").timeout());
        HumanTaskInfo info = new HumanTaskInfo("id", "Name", "d", Map.of(), List.of(), "T", "B");
        assertNull(info.timeout());
        assertEquals("B", info.body());
    }

    @Test
    void completionFollowsNormalEdge() {
        Workflow workflow = timeoutWorkflow("PT1H");
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        assertEquals("done", engine.completeNode(workflow, instance, "task", ANSWER).currentNodeId());
    }

    @Test
    void timeoutFollowsTimeoutEdge() {
        Workflow workflow = timeoutWorkflow("PT1H");
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        WorkflowInstance expired = engine.onHumanTaskTimeout(workflow, instance, "task");
        assertEquals(InstanceStatus.COMPLETED, expired.status());
        assertEquals("expired", expired.currentNodeId());
        assertTrue(expired.context().isEmpty());
    }

    @Test
    void timeoutOnNodeThatIsNotAParkedHumanTaskReturnsTheSameInstance() {
        Workflow workflow = timeoutWorkflow("PT1H");
        WorkflowInstance parked = engine.startWorkflow(workflow, Map.of());
        assertSame(parked, engine.onHumanTaskTimeout(workflow, parked, "done"));
        assertSame(parked, engine.onHumanTaskTimeout(workflow, parked, "missing"));
        assertSame(parked, engine.onReceiveEventTimeout(workflow, parked, "task"));

        WorkflowInstance done = engine.completeNode(workflow, parked, "task", ANSWER);
        assertSame(done, engine.onHumanTaskTimeout(workflow, done, "task"));
        WorkflowInstance cancelled = engine.cancelWorkflow(workflow, parked);
        assertSame(cancelled, engine.onHumanTaskTimeout(workflow, cancelled, "task"));
    }

    @Test
    void humanTaskTimeoutOnReceiveEventReturnsTheSameInstance() {
        Workflow workflow = new Workflow("w", "W", null, null,
            List.of(startNode("start"), receiveEventNodeWithTimeout("recv", "payment", "PT1H"),
                endNode("done"), endNode("expired")),
            List.of(edge("e1", "start", "recv"), edge("e2", "recv", "done"),
                timeoutEdge("t1", "recv", "expired")));
        WorkflowInstance parked = engine.startWorkflow(workflow, Map.of());
        assertSame(parked, engine.onHumanTaskTimeout(workflow, parked, "recv"));
    }

    @Test
    void timeoutOnParkedTaskWithoutTimeoutEdgeThrows() {
        Workflow workflow = simpleHumanTaskWorkflow();
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        IllegalStateException error = assertThrows(IllegalStateException.class,
            () -> engine.onHumanTaskTimeout(workflow, instance, "task"));
        assertEquals("Human-task node has no timeout edge: task", error.getMessage());
    }

    @Test
    void timeoutInsideParallelBranchLeavesSiblingParked() {
        Workflow workflow = new Workflow("w", "W", null, null,
            List.of(startNode("start"), humanTaskNodeWithTimeout("task", "PT5M"), waitNode("delay", "PT1M"),
                waitNode("onTime", "PT1M"), waitNode("late", "PT1M"), waitNode("merge", "PT1M"),
                waitNode("join", "PT1M"), endNode("end")),
            List.of(edge("f1", "start", "task"), edge("f2", "start", "delay"), edge("r1", "task", "onTime"),
                timeoutEdge("rt", "task", "late"), edge("o1", "onTime", "merge"), edge("l1", "late", "merge"),
                edge("m1", "merge", "join"), edge("d1", "delay", "join"), edge("j1", "join", "end")));
        WorkflowInstance instance = engine.startWorkflow(workflow, Map.of());
        WorkflowInstance afterTimeout = engine.onHumanTaskTimeout(workflow, instance, "task");
        assertEquals(InstanceStatus.WAITING, afterTimeout.status());
        assertEquals(List.of("delay", "late"),
            afterTimeout.activeBranches().stream().map(ActiveBranch::nodeId).sorted().toList());
        assertSame(afterTimeout, engine.onHumanTaskTimeout(workflow, afterTimeout, "task"));
    }

    @Test
    void invalidAndNonPositiveTimeoutsAreRejected() {
        assertTrue(codes(timeoutWorkflow("PT1H")).stream().noneMatch(c -> c.contains("TIMEOUT")));
        for (String bad : List.of("PT0S", "P0D", "-PT1M", "P1M", "soon")) {
            assertTrue(codes(timeoutWorkflow(bad)).contains("INVALID_HUMAN_TASK_TIMEOUT"), bad);
        }
    }

    @Test
    void nonStringTimeoutIsAShapeError() {
        Workflow workflow = new Workflow("w", "W", null, null,
            List.of(startNode("start"), new WorkflowNode("task", NodeType.HUMAN_TASK, "task",
                Map.of("timeout", 5), new Position(0, 0)), endNode("done")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "done")));
        assertTrue(codes(workflow).contains("INVALID_HUMAN_TASK_TIMEOUT"));
    }

    @Test
    void timeoutEdgeRulesApplyToHumanTasks() {
        WorkflowNode timed = humanTaskNodeWithTimeout("task", "PT1H");
        assertTrue(codes(new Workflow("w", "W", null, null, List.of(startNode("start"), timed, endNode("done")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "done")))).contains("MISSING_TIMEOUT_EDGE"));
        assertTrue(codes(new Workflow("w", "W", null, null,
            List.of(startNode("start"), timed, endNode("done"), endNode("a"), endNode("b")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "done"), timeoutEdge("t1", "task", "a"),
                timeoutEdge("t2", "task", "b")))).contains("MULTIPLE_TIMEOUT_EDGES"));
        assertTrue(codes(new Workflow("w", "W", null, null, List.of(startNode("start"), timed, endNode("a")),
            List.of(edge("e1", "start", "task"), timeoutEdge("t1", "task", "a")))).contains("MISSING_EVENT_EDGE"));
        assertTrue(codes(new Workflow("w", "W", null, null,
            List.of(startNode("start"), humanTaskNode("task"), endNode("done"), endNode("a")),
            List.of(edge("e1", "start", "task"), edge("e2", "task", "done"), timeoutEdge("t1", "task", "a"))))
            .contains("INVALID_TIMEOUT_EDGE"));
    }

    @Test
    void humanTaskWithTimeoutIsNotTreatedAsFork() {
        ParallelRegions regions = ParallelRegions.analyze(timeoutWorkflow("PT1H"));
        assertFalse(regions.isFork("task"));
        assertTrue(regions.problems().isEmpty());
    }
}
