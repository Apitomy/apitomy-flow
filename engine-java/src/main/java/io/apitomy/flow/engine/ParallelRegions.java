package io.apitomy.flow.engine;

import io.apitomy.flow.model.NodeType;
import io.apitomy.flow.model.Workflow;
import io.apitomy.flow.model.WorkflowEdge;
import io.apitomy.flow.model.WorkflowNode;
import io.apitomy.flow.model.WeakIdentityCache;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.IntStream;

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
     * A paired fork and join.
     *
     * @param size the total size of the arms, counting a node shared by several arms once for each; a region is
     *             larger than the regions nested in it
     */
    record Region(String fork, String join, long size) {}

    /** The definition with nodes as indexes, so that traversals reuse two arrays instead of building sets of ids. */
    static final class Graph {
        private final Workflow workflow;
        private final Map<String, Integer> indexes = new HashMap<>();
        private final List<String> ids = new ArrayList<>();
        private final List<List<WorkflowEdge>> outgoing = new ArrayList<>();
        private final int[][] targets;
        private final boolean[] ends;
        /** The number of the traversal that last reached each node. */
        private final int[] reachedBy;
        private int traversal;
        /** The nodes reached by the last traversal, in breadth-first order. */
        private final int[] reached;
        private int count;

        Graph(Workflow workflow) {
            this.workflow = workflow;
            workflow.nodes().forEach(node -> index(node.id()));
            for (int i = 0; i < ids.size(); i++) { // targets that are not nodes are appended while iterating
                List<WorkflowEdge> edges = workflow.getOutgoingEdges(ids.get(i));
                edges.forEach(edge -> index(edge.target()));
                outgoing.add(edges);
            }
            targets = outgoing.stream().map(this::targets).toArray(int[][]::new);
            ends = new boolean[ids.size()];
            for (int i = 0; i < ends.length; i++) {
                ends[i] = workflow.findNodeById(ids.get(i)).filter(node -> node.type() == NodeType.END).isPresent();
            }
            reachedBy = new int[ids.size()];
            reached = new int[ids.size()];
        }

        private int index(String id) {
            Integer index = indexes.putIfAbsent(id, ids.size());
            if (index == null) {
                ids.add(id);
                return ids.size() - 1;
            }
            return index;
        }

        private int[] targets(List<WorkflowEdge> edges) {
            return edges.stream().mapToInt(edge -> index(edge.target())).toArray();
        }

        /** Reaches every node on a path from the starts, including them, that does not pass a barrier. */
        private void traverse(int[] starts, int... barriers) {
            traversal++;
            count = 0;
            for (int barrier : barriers) {
                reachedBy[barrier] = traversal;
            }
            reach(starts);
            for (int next = 0; next < count; next++) {
                reach(targets[reached[next]]);
            }
            for (int barrier : barriers) {
                reachedBy[barrier] = 0;
            }
        }

        private void reach(int[] nodes) {
            for (int node : nodes) {
                if (reachedBy[node] != traversal) {
                    reachedBy[node] = traversal;
                    reached[count++] = node;
                }
            }
        }

        /**
         * Returns the arm (fork branch index) of each node strictly between a region's fork and join. For a
         * well-formed workflow the arms are disjoint and contain any nested region completely; otherwise a node
         * shared by several arms belongs to the first. Not kept with the region: nested regions repeat nodes.
         */
        Map<String, Integer> arms(Region region) {
            Map<String, Integer> arms = new HashMap<>();
            List<WorkflowEdge> branches = forkBranches(workflow, region.fork());
            for (int arm = 0; arm < branches.size(); arm++) {
                traverse(new int[] {index(branches.get(arm).target())}, index(region.join()), index(region.fork()));
                for (int i = 0; i < count; i++) {
                    arms.putIfAbsent(ids.get(reached[i]), arm);
                }
            }
            return arms;
        }

        private boolean isReached(int node) { return reachedBy[node] == traversal; }

        private boolean isEndReached() { return IntStream.range(0, count).anyMatch(i -> ends[reached[i]]); }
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

        Graph graph = forks.isEmpty() ? null : new Graph(workflow);
        for (String forkId : forks) {
            String join = findJoin(workflow, graph, forkId, problems);
            if (join != null) {
                regions.add(region(workflow, graph, forkId, join, problems));
                forkToJoin.put(forkId, join);
                joins.add(join);
                Set<String> incoming = new LinkedHashSet<>();
                for (WorkflowEdge e : workflow.getIncomingEdges(join)) {
                    incoming.add(e.id());
                }
                joinIncoming.put(join, incoming);
            }
        }

        regions.sort(Comparator.comparingLong(Region::size));
        return new ParallelRegions(forks, forkToJoin, joins, joinIncoming, regions, problems);
    }

    /**
     * The persisted runtime tracks arrivals by join/edge, not by activated fork obligations. Each
     * fork branch must therefore own exactly one distinct join edge, and the region must be closed
     * to outside arrivals. Exclusive paths may merge before that edge. Nested forks are checked
     * independently and must finish at their own join before reaching the enclosing join.
     *
     * @return the region
     */
    private static Region region(Workflow workflow, Graph graph, String forkId, String join, List<Problem> problems) {
        Set<String> interior = new HashSet<>();
        long size = 0;
        Set<String> arrivalEdges = new HashSet<>();
        boolean unbalanced = false;
        boolean crossing = false;
        boolean reentry = false;
        for (WorkflowEdge branch : forkBranches(workflow, forkId)) {
            Set<String> branchArrivals = new HashSet<>();
            graph.traverse(new int[] {graph.index(branch.target())}, graph.index(join), graph.index(forkId));
            size += graph.count;
            reentry |= classify(branch, forkId, join, branchArrivals);
            for (int i = 0; i < graph.count; i++) {
                int node = graph.reached[i];
                crossing |= !interior.add(graph.ids.get(node));
                for (WorkflowEdge edge : graph.outgoing.get(node)) {
                    reentry |= classify(edge, forkId, join, branchArrivals);
                }
            }
            unbalanced |= branchArrivals.size() != 1
                || branchArrivals.stream().anyMatch(arrivalEdges::contains);
            arrivalEdges.addAll(branchArrivals);
        }
        for (WorkflowEdge edge : workflow.edges()) {
            if (edge.target().equals(join) && !arrivalEdges.contains(edge.id())) {
                crossing = true;
            }
            // Only branch edges may enter the region: the fork's timeout edge would activate a single branch.
            boolean branch = edge.source().equals(forkId) && !edge.isTimeout();
            if (interior.contains(edge.target()) && !branch && !interior.contains(edge.source())) {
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
        return new Region(forkId, join, size);
    }

    /** Records an edge that arrives at the join. Returns true if the edge re-enters the fork instead. */
    private static boolean classify(WorkflowEdge edge, String forkId, String join, Set<String> arrivals) {
        if (edge.target().equals(join)) {
            arrivals.add(edge.id());
            return false;
        }
        return edge.target().equals(forkId);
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
    private static String findJoin(Workflow workflow, Graph graph, String forkId, List<Problem> problems) {
        int fork = graph.index(forkId);
        int[] starts = forkBranches(workflow, forkId).stream().mapToInt(e -> graph.index(e.target())).distinct().toArray();

        // The join is the earliest node reachable from ALL branches, in the first branch's breadth-first order.
        // A later activation of this fork is not part of this region. Traversing through it would make
        // sibling branch nodes look like joins on a balanced loop-back.
        graph.traverse(new int[] {starts[0]}, fork);
        int[] common = Arrays.copyOf(graph.reached, graph.count);
        for (int i = 1; i < starts.length && common.length > 0; i++) {
            graph.traverse(new int[] {starts[i]}, fork);
            common = Arrays.stream(common).filter(graph::isReached).toArray();
        }
        if (common.length == 0) {
            graph.traverse(starts, fork);
            problems.add(new Problem(graph.isEndReached() ? "PARALLEL_BRANCH_REACHES_END"
                : "FORK_WITHOUT_JOIN", forkId));
            return null;
        }

        // Balance check: every branch must reach the join without first hitting END.
        graph.traverse(starts, common[0]);
        if (graph.isEndReached()) {
            problems.add(new Problem("PARALLEL_BRANCH_REACHES_END", forkId));
            return null;
        }
        return graph.ids.get(common[0]);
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

    /** @return all regions, smallest first, so that a nested region precedes those that enclose it. */
    List<Region> regions() { return List.copyOf(regions); }

    /** @return the structural problems discovered during analysis. */
    public List<Problem> problems() { return List.copyOf(problems); }
}
