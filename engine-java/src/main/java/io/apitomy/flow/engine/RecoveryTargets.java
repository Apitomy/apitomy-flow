package io.apitomy.flow.engine;

import io.apitomy.flow.model.NodeType;
import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;

import java.util.ArrayDeque;
import java.util.Collections;
import java.util.Deque;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/**
 * Decides whether a recovery transition keeps parallel execution consistent. A transition bypasses the
 * edges that validation checked, so it must not re-enter an unfinished region or lead a branch to nodes
 * that another branch can also reach. Uses only the definition and the nodes currently occupied, never
 * history or branch-id structure, so instances resumed from JSON behave the same. Mirrored in Python.
 */
final class RecoveryTargets {
    private RecoveryTargets() {}

    /**
     * @param workflow the workflow definition
     * @param nodeId   the node the failing branch is at
     * @param targetId the existing node chosen by the error handler
     * @param occupied the nodes of all other branches, including joins holding recorded arrivals
     * @return true if the failing branch may enter the target
     */
    static boolean isAllowed(Workflow workflow, String nodeId, String targetId, Set<String> occupied) {
        if (occupied.isEmpty()) {
            return true; // no unfinished region
        }
        ParallelRegions regions = ParallelRegions.analyze(workflow);
        ParallelRegions.Graph graph = new ParallelRegions.Graph(workflow);
        Set<String> path = reachable(workflow, targetId);
        Set<String> confined = new HashSet<>();
        boolean enclosed = false;
        for (ParallelRegions.Region region : regions.regions()) {
            Map<String, Integer> arms = graph.arms(region);
            Integer arm = arms.get(nodeId);
            if (arm == null) {
                continue;
            }
            if (!enclosed && arm.equals(arms.get(targetId))) {
                return true; // stays in its arm of the innermost region
            }
            enclosed = true;
            // The branch abandons every enclosing region, so none of their joins can fire without it. It must
            // never come back; every interior node leads to its join, so the fork and join cover the arms too.
            if (path.contains(region.fork()) || path.contains(region.join()) || arms.containsKey(targetId)) {
                return false;
            }
            // Branches in sibling arms are now confined to this region.
            for (String other : occupied) {
                if (other.equals(region.join()) || !arm.equals(arms.getOrDefault(other, arm))) {
                    confined.add(other);
                }
            }
        }
        // Moving forward cannot reach anything the branch could not already reach.
        if (!enclosed && reachable(workflow, nodeId).contains(targetId)) {
            return true;
        }
        // Any other branch has left its region too: the paths must stay apart, and a repeated join would reuse
        // the ids of its earlier branches.
        for (String other : occupied) {
            if (!confined.contains(other) && (path.stream().anyMatch(regions::isJoin)
                    || !Collections.disjoint(path, reachable(workflow, other)))) {
                return false;
            }
        }
        return true;
    }

    /** The start node and everything reachable from it, without END nodes: entering one ends the instance. */
    private static Set<String> reachable(Workflow workflow, String start) {
        Set<String> visited = new HashSet<>();
        Deque<String> queue = new ArrayDeque<>();
        queue.add(start);
        while (!queue.isEmpty()) {
            String current = queue.poll();
            boolean end = workflow.findNodeById(current).filter(n -> n.type() == NodeType.END).isPresent();
            if (end || !visited.add(current)) {
                continue;
            }
            for (WorkflowEdge edge : workflow.getOutgoingEdges(current)) {
                queue.add(edge.target());
            }
        }
        return visited;
    }
}
