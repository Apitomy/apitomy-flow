package io.apitomy.flow.engine;

import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowNode;
import org.junit.jupiter.api.Test;

import java.util.List;

import static io.apitomy.flow.TestWorkflows.*;
import static org.junit.jupiter.api.Assertions.*;

class ParallelRegionsTest {

    /** start → (fork) → a1, a2 → (join) j → end */
    private Workflow diamond() {
        return new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("a1", "t1"), actionNode("a2", "t2"),
                actionNode("j", "tj"), endNode("end")),
            List.of(edge("e1", "start", "a1"), edge("e2", "start", "a2"),
                edge("e3", "a1", "j"), edge("e4", "a2", "j"), edge("e5", "j", "end")));
    }

    @Test
    void classifiesForkAndJoin() {
        ParallelRegions regions = ParallelRegions.analyze(diamond());
        assertTrue(regions.isFork("start"));
        assertTrue(regions.isJoin("j"));
        assertEquals("j", regions.joinFor("start"));
        assertTrue(regions.problems().isEmpty());
    }

    @Test
    void joinIncomingEdgesAreAllIncoming() {
        ParallelRegions regions = ParallelRegions.analyze(diamond());
        assertEquals(java.util.Set.of("e3", "e4"), regions.incomingEdgeIds("j"));
    }

    @Test
    void exclusiveChoiceIsNotAFork() {
        Workflow wf = new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("a", "t"), actionNode("b", "t2"), endNode("end")),
            List.of(edge("e1", "start", "a", "context.x == 1", 1), defaultEdge("e2", "start", "b"),
                edge("e3", "a", "end"), edge("e4", "b", "end")));
        ParallelRegions regions = ParallelRegions.analyze(wf);
        assertFalse(regions.isFork("start"));
        assertTrue(regions.problems().isEmpty());
    }

    @Test
    void mixedForkEdgesReported() {
        Workflow wf = new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("a", "t"), actionNode("b", "t2"), endNode("end")),
            List.of(edge("e1", "start", "a"), edge("e2", "start", "b", "context.x == 1", 1),
                edge("e3", "a", "end"), edge("e4", "b", "end")));
        ParallelRegions regions = ParallelRegions.analyze(wf);
        assertFalse(regions.isFork("start"));
        assertTrue(regions.problems().stream().anyMatch(p -> p.code().equals("MIXED_FORK_EDGES")));
    }

    @Test
    void forkWithoutJoinReported() {
        // both branches run straight to their own end — never re-converge
        Workflow wf = new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("a1", "t1"), actionNode("a2", "t2"),
                endNode("end1"), endNode("end2")),
            List.of(edge("e1", "start", "a1"), edge("e2", "start", "a2"),
                edge("e3", "a1", "end1"), edge("e4", "a2", "end2")));
        ParallelRegions regions = ParallelRegions.analyze(wf);
        assertTrue(regions.problems().stream()
            .anyMatch(p -> p.code().equals("FORK_WITHOUT_JOIN") || p.code().equals("PARALLEL_BRANCH_REACHES_END")));
    }

    /** start → f → (a → a2, b) → j → after → end, with a timeout edge from f to the target. */
    private List<String> problemsWithForkTimeoutTo(WorkflowNode fork, String target) {
        Workflow wf = new Workflow("w", "W", null, null,
            List.of(startNode("start"), fork, humanTaskNode("a"), humanTaskNode("a2"), humanTaskNode("b"),
                humanTaskNode("j"), humanTaskNode("after"), endNode("end"), endNode("expired")),
            List.of(edge("s", "start", "f"), edge("fa", "f", "a"), edge("fb", "f", "b"), edge("a12", "a", "a2"),
                edge("aj", "a2", "j"), edge("bj", "b", "j"), edge("ja", "j", "after"), edge("ae", "after", "end"),
                timeoutEdge("t", "f", target)));
        return ParallelRegions.analyze(wf).problems().stream().map(p -> p.code() + ":" + p.nodeId()).toList();
    }

    @Test
    void forkTimeoutEdgeIntoItsOwnRegionCrosses() {
        for (WorkflowNode fork : List.of(humanTaskNodeWithTimeout("f", "PT1H"),
            receiveEventNodeWithTimeout("f", "paid", "PT1H"))) {
            for (String target : List.of("a", "a2", "b", "j")) {
                assertEquals(List.of("CROSSING_PARALLEL_REGIONS:f"), problemsWithForkTimeoutTo(fork, target), target);
            }
        }
    }

    @Test
    void forkTimeoutEdgeOutsideItsRegionIsAccepted() {
        for (WorkflowNode fork : List.of(humanTaskNodeWithTimeout("f", "PT1H"),
            receiveEventNodeWithTimeout("f", "paid", "PT1H"))) {
            for (String target : List.of("after", "end", "expired", "f")) {
                assertEquals(List.of(), problemsWithForkTimeoutTo(fork, target), target);
            }
        }
    }

    @Test
    void problemsListIsUnmodifiable() {
        Workflow wf = new Workflow("w", "W", null, null,
            List.of(startNode("start"), actionNode("a", "t"), actionNode("b", "t2"), endNode("end")),
            List.of(edge("e1", "start", "a"), edge("e2", "start", "b", "context.x == 1", 1),
                edge("e3", "a", "end"), edge("e4", "b", "end")));
        ParallelRegions regions = ParallelRegions.analyze(wf);
        assertThrows(UnsupportedOperationException.class,
            () -> regions.problems().add(new ParallelRegions.Problem("FAKE", "fake")));
    }

    @Test
    void incomingEdgeIdsSetIsUnmodifiable() {
        ParallelRegions regions = ParallelRegions.analyze(diamond());
        assertThrows(UnsupportedOperationException.class,
            () -> regions.incomingEdgeIds("j").add("fake"));
    }
}
