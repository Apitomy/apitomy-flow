package io.apitomy.flow.engine;

import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;
import io.apitomy.flow.model.WorkflowNode;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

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

    /** Forks f0 to f(depth-1), each inside the first arm of the previous one; its second arm is the node b(i). */
    private Workflow nested(int depth) {
        List<WorkflowNode> nodes = new ArrayList<>(List.of(startNode("start"), actionNode("inner", "t"), endNode("end")));
        List<WorkflowEdge> edges = new ArrayList<>(List.of(edge("s", "start", "f0"), edge("e", "j0", "end")));
        for (int i = 0; i < depth; i++) {
            nodes.addAll(List.of(actionNode("f" + i, "t"), actionNode("b" + i, "t"), actionNode("j" + i, "t")));
            boolean last = i == depth - 1;
            edges.addAll(List.of(edge("a" + i, "f" + i, last ? "inner" : "f" + (i + 1)), edge("b" + i, "f" + i, "b" + i),
                edge("c" + i, last ? "inner" : "j" + (i + 1), "j" + i), edge("d" + i, "b" + i, "j" + i)));
        }
        return new Workflow("w", "W", null, null, nodes, edges);
    }

    @Test
    void nestedRegionsPrecedeEnclosingOnes() {
        ParallelRegions regions = ParallelRegions.analyze(nested(3));
        assertTrue(regions.problems().isEmpty());
        assertEquals(List.of(new ParallelRegions.Region("f2", "j2", 2), new ParallelRegions.Region("f1", "j1", 5),
            new ParallelRegions.Region("f0", "j0", 8)), regions.regions());
    }

    @Test
    void recoveryRespectsEveryEnclosingRegion() {
        Workflow workflow = nested(200);
        assertTrue(RecoveryTargets.isAllowed(workflow, "inner", "inner", Set.of("b199", "b0")));
        assertFalse(RecoveryTargets.isAllowed(workflow, "inner", "b199", Set.of("b199", "b0")));
        assertFalse(RecoveryTargets.isAllowed(workflow, "inner", "b0", Set.of("b0")));
        assertFalse(RecoveryTargets.isAllowed(workflow, "inner", "j0", Set.of("b0")));
        assertTrue(RecoveryTargets.isAllowed(workflow, "inner", "end", Set.of("b199", "b0")));
        assertTrue(RecoveryTargets.isAllowed(workflow, "b0", "b0", Set.of("inner")));
    }
}
