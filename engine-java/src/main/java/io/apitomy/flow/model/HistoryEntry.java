package io.apitomy.flow.model;

import com.fasterxml.jackson.annotation.JsonFormat;
import com.fasterxml.jackson.annotation.JsonInclude;

import java.time.Instant;
import java.util.List;
import java.util.Map;

/**
 * A single node visit in a workflow instance's history.
 *
 * @param nodeId        the visited node id
 * @param nodeName      the visited node name
 * @param edgeId        the edge traversed to reach the node, if any
 * @param edgeCondition the condition of that edge, if any
 * @param enteredOn     when the node was entered
 * @param completedOn   when the node completed, or {@code null} while open
 * @param output        the output the node produced, or {@code null} when none was recorded
 * @param branchId      the branch this visit belongs to ({@code null} denotes the root branch)
 * @param input         the input values the node received on this visit, resolved at entry time:
 *                      declared workflow inputs for a start node, resolved {@code inputs} expressions
 *                      for action and human-task nodes; {@code null} when the node takes no inputs
 *                      or they could not be resolved
 * @param title         the task title computed when a human-task node was entered (its resolved
 *                      {@code title} expression, or the node name); {@code null} for other node types
 * @param body          the task body rendered when a human-task node with a configured {@code body} was
 *                      entered (raw markdown); {@code null} for other node types and for human tasks
 *                      without a body, whose description is static on the node
 * @param assignees     the assignees resolved when a human-task node with configured {@code assignees} was
 *                      entered (possibly empty when no entry resolved); {@code null} for other node types
 *                      and for human tasks without assignees
 */
public record HistoryEntry(
    String nodeId,
    String nodeName,
    String edgeId,
    String edgeCondition,
    @JsonFormat(shape = JsonFormat.Shape.STRING) Instant enteredOn,
    @JsonFormat(shape = JsonFormat.Shape.STRING) Instant completedOn,
    Map<String, Object> output,
    String branchId,
    @JsonInclude(JsonInclude.Include.NON_NULL) Map<String, Object> input,
    @JsonInclude(JsonInclude.Include.NON_NULL) String title,
    @JsonInclude(JsonInclude.Include.NON_NULL) String body,
    @JsonInclude(JsonInclude.Include.NON_NULL) List<String> assignees
) {
    /** Owns output, input and assignee data while preserving null for an entry without them. */
    public HistoryEntry {
        output = JsonSnapshots.map(output);
        input = JsonSnapshots.map(input);
        assignees = JsonSnapshots.list(assignees);
    }

    /**
     * Back-compat constructor for callers that predate assignee recording; sets {@code assignees} to
     * {@code null}.
     */
    public HistoryEntry(String nodeId, String nodeName, String edgeId, String edgeCondition,
                        Instant enteredOn, Instant completedOn, Map<String, Object> output, String branchId,
                        Map<String, Object> input, String title, String body) {
        this(nodeId, nodeName, edgeId, edgeCondition, enteredOn, completedOn, output, branchId, input, title, body,
            null);
    }

    /**
     * Back-compat constructor for callers that predate body recording; sets {@code body} to {@code null}.
     */
    public HistoryEntry(String nodeId, String nodeName, String edgeId, String edgeCondition,
                        Instant enteredOn, Instant completedOn, Map<String, Object> output, String branchId,
                        Map<String, Object> input, String title) {
        this(nodeId, nodeName, edgeId, edgeCondition, enteredOn, completedOn, output, branchId, input, title, null);
    }

    /**
     * Back-compat constructor for callers that predate title recording; sets {@code title} to
     * {@code null}.
     */
    public HistoryEntry(String nodeId, String nodeName, String edgeId, String edgeCondition,
                        Instant enteredOn, Instant completedOn, Map<String, Object> output, String branchId,
                        Map<String, Object> input) {
        this(nodeId, nodeName, edgeId, edgeCondition, enteredOn, completedOn, output, branchId, input, null);
    }

    /**
     * Back-compat constructor for callers that predate input recording; sets {@code input} to
     * {@code null}.
     */
    public HistoryEntry(String nodeId, String nodeName, String edgeId, String edgeCondition,
                        Instant enteredOn, Instant completedOn, Map<String, Object> output, String branchId) {
        this(nodeId, nodeName, edgeId, edgeCondition, enteredOn, completedOn, output, branchId, null);
    }

    /**
     * Back-compat constructor for callers that predate branch attribution; sets {@code branchId} to
     * {@code null} (the root/non-parallel branch).
     */
    public HistoryEntry(String nodeId, String nodeName, String edgeId, String edgeCondition,
                        Instant enteredOn, Instant completedOn, Map<String, Object> output) {
        this(nodeId, nodeName, edgeId, edgeCondition, enteredOn, completedOn, output, null);
    }
}
