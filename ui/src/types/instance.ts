export type InstanceStatus = 'running' | 'waiting' | 'completed' | 'failed' | 'cancelled';

/** A live position in the workflow graph. Mirrors the Java {@code ActiveBranch} record. */
export interface ActiveBranch {
  branchId: string;
  nodeId: string;
}

export interface HistoryEntry {
  nodeId: string;
  nodeName: string;
  edgeId?: string;
  edgeCondition?: string;
  enteredOn: string;
  completedOn?: string;
  output?: Record<string, unknown>;
  /**
   * The input values the node received on this visit, resolved when it was entered: declared workflow
   * inputs for a start node, resolved `inputs` expressions for action and human-task nodes. Absent when
   * the node takes no inputs or they could not be resolved.
   */
  input?: Record<string, unknown>;
  /**
   * The task title computed when a human-task node was entered: its resolved `title` expression, or the
   * node name. Absent for other node types and for history recorded before titles existed.
   */
  title?: string;
  /**
   * The task body rendered when a human-task node with a configured `body` was entered (raw markdown).
   * Absent for other node types and for human tasks without a body.
   */
  body?: string;
  /**
   * The assignees resolved when a human-task node with configured `assignees` was entered; empty when no
   * entry resolved. Absent for other node types and for human tasks without assignees.
   */
  assignees?: string[];
  /**
   * The branch this visit belongs to. The root (non-parallel) branch uses `"root"`; a missing value
   * also denotes the root, preserving back-compat for existing linear histories.
   */
  branchId?: string;
}

export interface WorkflowInstance {
  id: string;
  workflowId: string;
  /**
   * Derived, back-compat: the sole active node when exactly one branch is active, otherwise `null`
   * (when zero or multiple branches are active). Mirrors the engine's derived accessor.
   */
  currentNodeId: string | null;
  /** Concurrently active branch tokens. A non-parallel instance has exactly one (`"root"`). */
  activeBranches: ActiveBranch[];
  /** Per-join arrival record: incoming edge ids that have received a branch token, awaiting the rest. */
  joinArrivals: Record<string, string[]>;
  status: InstanceStatus;
  context: Record<string, unknown>;
  history: HistoryEntry[];
  failureReason?: string;
  createdOn: string;
  updatedOn: string;
}
