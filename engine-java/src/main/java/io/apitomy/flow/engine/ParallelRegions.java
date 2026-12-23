package io.apitomy.flow.engine;

import io.apitomy.flow.model.NodeType;
import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;
import io.apitomy.flow.model.WorkflowNode;
import io.apitomy.flow.model.WeakIdentityCache;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Static structural analysis of a workflow's parallel regions. Classifies fork nodes (all-unconditional
 * multi-out), pairs each fork with its synchronizing join, and reports structural problems that make a
 * region ill-formed. Pure and side-effect free; shared by the validator and the engine so both agree on
 * what a fork is, what its join is, and what a well-formed region looks like.
 */
public final class ParallelRegions {
    private static final WeakIdentityCache<Workflow, ParallelRegions> CACHE = new WeakIdentityCache<>();

    /** A structural problem discovered during analysis. */
    public record Problem(String code, String nodeId) {}

    /**
     * A paired fork and join with the interior nodes of each fork branch. For a well-formed workflow the
     * arms are disjoint, exclude the fork and join, and contain any nested region completely.
     */
    record Region(String fork, String join, List<Set<String>> arms) {
        /** @return the index of the arm containing the node, or -1 if the node is not inside this region. */
        int armOf(String nodeId) {
            for (int i = 0; i < arms.size(); i++) {
                if (arms.get(i).contains(nodeId)) {
                    return i;
                }
            }
            return -1;
        }

        int size() { return arms.stream().mapToInt(Set::size).sum(); }
    }

    private final Set<String> forks;
    private final Map<String, String> forkToJoin;
    private final Set<String> joins;
    private final Map<String, Set<String>> joinIncomingEdgeIds;
    private final List<Region> regions;
    private final List<Problem> problems;

    private ParallelRegions(Set<String> forks, Map<String, String> forkToJoin, Set<String> joins,
                            Map<String, Set<String>> joinIncomingEdgeIds, List<Region> regions,
                            List<Problem> problems) {
        this.forks = forks;
        this.forkToJoin = forkToJoin;
        this.joins = joins;
        this.joinIncomingEdgeIds = joinIncomingEdgeIds;
        this.regions = regions;
        this.problems = problems;
    }

    /**
     * Analyzes a workflow's parallel structure.
     *
     * @param workflow the workflow to analyze
     * @return the computed regions and any structural problems
     */
    public static ParallelRegions analyze(Workflow workflow) {
        return CACHE.get(workflow, ParallelRegions::compute);
    }

    private static ParallelRegions compute(Workflow workflow) {
        Set<String> forks = new LinkedHashSet<>();
        Map<String, String> forkToJoin = new LinkedHashMap<>();
        Set<String> joins = new LinkedHashSet<>();
        Map<String, Set<String>> joinIncoming = new LinkedHashMap<>();
        List<Region> regions = new ArrayList<>();
        List<Problem> problems = new ArrayList<>();

        for (WorkflowNode node : workflow.nodes()) {
            // Timeout edges are exclusive alternatives to a blocking node's normal path, never fork branches.
            List<WorkflowEdge> outgoing = workflow.getOutgoingEdges(node.id()).stream()
                .filter(e -> !e.isTimeout())
                .toList();
            if (outgoing.size() < 2) {
                continue;
            }
            boolean anyUnconditionalNonDefault = outgoing.stream()
                .anyMatch(e -> isUnconditional(e) && !e.isDefault());
            boolean allUnconditionalNonDefault = outgoing.stream()
                .allMatch(e -> isUnconditional(e) && !e.isDefault());

            if (allUnconditionalNonDefault) {
                forks.add(node.id());
            } else if (anyUnconditionalNonDefault) {
                // mixes fork-shaped edges with conditional/default edges — ambiguous
                problems.add(new Problem("MIXED_FORK_EDGES", node.id()));
            }
        }

        for (String forkId : forks) {
            String join = findJoin(workflow, forkId, problems);
            if (join != null) {
                regions.add(new Region(forkId, join, validateRegion(workflow, forkId, join, problems)));
                forkToJoin.put(forkId, join);
                joins.add(join);
                Set<String> incoming = new LinkedHashSet<>();
                for (WorkflowEdge e : workflow.getIncomingEdges(join)) {
                    incoming.add(e.id());
                }
                joinIncoming.put(join, incoming);
            }
        }

        return new ParallelRegions(forks, forkToJoin, joins, joinIncoming, regions, problems);
    }

    /**
     * The persisted runtime tracks arrivals by join/edge, not by activated fork obligations. Each
     * fork branch must therefore own exactly one distinct join edge, and the region must be closed
     * to outside arrivals. Exclusive paths may merge before that edge. Nested forks are checked
     * independently and must finish at their own join before reaching the enclosing join.
     *
     * @return the interior nodes of each fork branch, in branch order
     */
    private static List<Set<String>> validateRegion(Workflow workflow, String forkId, String join,
                                                    List<Problem> problems) {
        List<Set<String>> arms = new ArrayList<>();
        Set<String> regionNodes = new LinkedHashSet<>();
        Set<String> arrivalEdges = new LinkedHashSet<>();
        boolean unbalanced = false;
        boolean crossing = false;
        boolean reentry = false;
        for (WorkflowEdge branch : forkBranches(workflow, forkId)) {
            Set<String> branchNodes = new LinkedHashSet<>();
            Set<String> branchArrivals = new LinkedHashSet<>();
            Deque<WorkflowEdge> queue = new ArrayDeque<>();
            queue.add(branch);
            while (!queue.isEmpty()) {
                WorkflowEdge edge = queue.poll();
                String target = edge.target();
                if (target.equals(join)) {
                    branchArrivals.add(edge.id());
                } else if (target.equals(forkId)) {
                    reentry = true;
                } else if (branchNodes.add(target)) {
                    queue.addAll(workflow.getOutgoingEdges(target));
                }
            }
            unbalanced |= branchArrivals.size() != 1
                || branchArrivals.stream().anyMatch(arrivalEdges::contains);
            crossing |= branchNodes.stream().anyMatch(regionNodes::contains);
            arrivalEdges.addAll(branchArrivals);
            regionNodes.addAll(branchNodes);
            arms.add(branchNodes);
        }
        for (WorkflowEdge edge : workflow.edges()) {
            if (edge.target().equals(join) && !arrivalEdges.contains(edge.id())) {
                crossing = true;
            }
            // Only branch edges may enter the region: the fork's timeout edge would activate a single branch.
            boolean branch = edge.source().equals(forkId) && !edge.isTimeout();
            if (regionNodes.contains(edge.target()) && !branch && !regionNodes.contains(edge.source())) {
                crossing = true;
            }
        }
        if (reentry) {
            problems.add(new Problem("PARALLEL_REGION_CYCLE", forkId));
        }
        if (unbalanced) {
            problems.add(new Problem("UNBALANCED_PARALLEL", forkId));
        }
        if (crossing) {
            problems.add(new Problem("CROSSING_PARALLEL_REGIONS", forkId));
        }
        return arms;
    }

    /** Returns a fork's branch edges, excluding any timeout edge. */
    private static List<WorkflowEdge> forkBranches(Workflow workflow, String forkId) {
        return workflow.getOutgoingEdges(forkId).stream().filter(e -> !e.isTimeout()).toList();
    }

    private static boolean isUnconditional(WorkflowEdge e) {
        return e.condition() == null || e.condition().isBlank();
    }

    /**
     * Finds the synchronizing join for a fork: the first node where every branch leaving the fork
     * re-converges. Adds a {@code FORK_WITHOUT_JOIN} / {@code PARALLEL_BRANCH_REACHES_END}
     * problem when no single balanced convergence node exists.
     */
    private static String findJoin(Workflow workflow, String forkId, List<Problem> problems) {
        List<WorkflowEdge> branches = forkBranches(workflow, forkId);
        List<Set<String>> reachablePerBranch = new ArrayList<>();
        boolean anyBranchReachesEnd = false;

        for (WorkflowEdge branch : branches) {
            Set<String> reachable = new LinkedHashSet<>();
            Deque<String> queue = new ArrayDeque<>();
            queue.add(branch.target());
            while (!queue.isEmpty()) {
                String current = queue.poll();
                // A later activation of this fork is not part of this region. Traversing through it
                // would make sibling branch nodes look like joins on a balanced loop-back.
                if (current.equals(forkId) || !reachable.add(current)) {
                    continue;
                }
                WorkflowNode node = workflow.findNodeById(current).orElse(null);
                if (node != null && node.type() == NodeType.END) {
                    anyBranchReachesEnd = true;
                }
                for (WorkflowEdge out : workflow.getOutgoingEdges(current)) {
                    queue.add(out.target());
                }
            }
            reachablePerBranch.add(reachable);
        }

        // The join is the earliest node reachable from ALL branches.
        Set<String> common = new LinkedHashSet<>(reachablePerBranch.get(0));
        for (int i = 1; i < reachablePerBranch.size(); i++) {
            common.retainAll(reachablePerBranch.get(i));
        }
        if (common.isEmpty()) {
            problems.add(new Problem(anyBranchReachesEnd ? "PARALLEL_BRANCH_REACHES_END"
                : "FORK_WITHOUT_JOIN", forkId));
            return null;
        }

        // Earliest common node = the one whose incoming edges come from every branch. Choose the common
        // node reachable in the fewest steps from the fork along any branch (BFS order preserved above).
        String join = firstCommon(reachablePerBranch, common);

        // Balance check: every branch must reach the join without first hitting END.
        for (WorkflowEdge branch : branches) {
            if (reachesEndBeforeJoin(workflow, branch.target(), join)) {
                problems.add(new Problem("PARALLEL_BRANCH_REACHES_END", forkId));
                return null;
            }
        }
        return join;
    }

    private static String firstCommon(List<Set<String>> reachablePerBranch, Set<String> common) {
        // Use the first branch's insertion order (BFS) as the canonical ordering and return the first
        // element that is common to all branches.
        for (String candidate : reachablePerBranch.get(0)) {
            if (common.contains(candidate)) {
                return candidate;
            }
        }
        return common.iterator().next();
    }

    private static boolean reachesEndBeforeJoin(Workflow workflow, String start, String join) {
        Set<String> visited = new HashSet<>();
        Deque<String> queue = new ArrayDeque<>();
        queue.add(start);
        while (!queue.isEmpty()) {
            String current = queue.poll();
            if (current.equals(join) || !visited.add(current)) {
                continue;
            }
            WorkflowNode node = workflow.findNodeById(current).orElse(null);
            if (node != null && node.type() == NodeType.END) {
                return true;
            }
            for (WorkflowEdge out : workflow.getOutgoingEdges(current)) {
                queue.add(out.target());
            }
        }
        return false;
    }

    /** @return true if the node is a fork (all-unconditional, ≥2 outgoing edges). */
    public boolean isFork(String nodeId) { return forks.contains(nodeId); }

    /** @return true if the node is the synchronizing join of some fork. */
    public boolean isJoin(String nodeId) { return joins.contains(nodeId); }

    /** @return the join node id paired with the given fork, or {@code null} if none. */
    public String joinFor(String forkNodeId) { return forkToJoin.get(forkNodeId); }

    /** @return the incoming edge ids a join must collect before it fires. */
    public Set<String> incomingEdgeIds(String joinNodeId) {
        return Set.copyOf(joinIncomingEdgeIds.getOrDefault(joinNodeId, Set.of()));
    }

    /** @return the regions containing the node strictly between fork and join, innermost first. */
    List<Region> enclosing(String nodeId) {
        return regions.stream()
            .filter(region -> region.armOf(nodeId) >= 0)
            .sorted(Comparator.comparingInt(Region::size))
            .toList();
    }

    /** @return the structural problems discovered during analysis. */
    public List<Problem> problems() { return List.copyOf(problems); }
}
