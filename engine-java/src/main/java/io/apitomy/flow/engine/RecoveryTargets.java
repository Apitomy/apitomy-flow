package io.apitomy.flow.engine;

import io.apitomy.flow.model.NodeType;
import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;

import java.util.ArrayDeque;
import java.util.Collections;
import java.util.Deque;
import java.util.HashSet;
import java.util.List;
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
        List<ParallelRegions.Region> enclosing = regions.enclosing(nodeId);
        if (enclosing.isEmpty()) {
            // Moving forward cannot reach anything the branch could not already reach.
            if (reachable(workflow, nodeId).contains(targetId)) {
                return true;
            }
        } else if (enclosing.getFirst().armOf(targetId) == enclosing.getFirst().armOf(nodeId)) {
            return true;
        }

        // The branch abandons every enclosing region, so none of their joins can fire without it. It must
        // never come back; every interior node leads to its join, so the fork and join cover the arms too.
        Set<String> path = reachable(workflow, targetId);
        for (ParallelRegions.Region region : enclosing) {
            if (path.contains(region.fork()) || path.contains(region.join()) || region.armOf(targetId) >= 0) {
                return false;
            }
        }
        // Branches in sibling arms are now confined to those regions. Any other branch has left its region
        // too: the paths must stay apart, and a repeated join would reuse the ids of its earlier branches.
        for (String other : occupied) {
            if (enclosing.stream().anyMatch(region -> isSibling(region, nodeId, other))) {
                continue;
            }
            if (path.stream().anyMatch(regions::isJoin)
                    || !Collections.disjoint(path, reachable(workflow, other))) {
                return false;
            }
        }
        return true;
    }

    private static boolean isSibling(ParallelRegions.Region region, String nodeId, String other) {
        int arm = region.armOf(other);
        return other.equals(region.join()) || arm >= 0 && arm != region.armOf(nodeId);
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
