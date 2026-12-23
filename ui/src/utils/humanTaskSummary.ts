import type { HistoryEntry } from '../types/instance.ts';
import type { WorkflowNode } from '../types/workflow.ts';

/** The task summary shown on a human-task node's State tab in the viewer. */
export interface HumanTaskSummary {
  /** The title computed for the selected visit; absent when the node has not been visited. */
  title?: string;
  /** The node's authored description; absent when blank. */
  description?: string;
  /**
   * The raw markdown body rendered for the selected visit; absent when the node was not visited or the
   * visit recorded no body (the node has no `body`, so hosts show the description instead).
   */
  body?: string;
  /** The assignees resolved for the selected visit; absent when the visit recorded none. */
  assignees?: string[];
}

/**
 * Builds the task summary for a human-task node's State tab. The title is the one recorded on the
 * selected visit; history recorded before titles existed falls back to the node name, which is what a host
 * would have shown then. The body is the one recorded on the selected visit, if any. Other node types have
 * no summary.
 *
 * @param node the node being shown
 * @param history the selected visit, or `null` when the node was not visited
 * @return the summary, or `null` for non-human-task nodes
 */
export function humanTaskSummary(node: WorkflowNode, history: HistoryEntry | null): HumanTaskSummary | null {
  if (node.type !== 'human-task') return null;
  const description = typeof node.config.description === 'string' && node.config.description.trim()
    ? node.config.description : undefined;
  return {
    ...(history ? { title: history.title ?? node.name } : {}),
    ...(description ? { description } : {}),
    ...(history?.body !== undefined ? { body: history.body } : {}),
    ...(history?.assignees?.length ? { assignees: history.assignees } : {}),
  };
}

/**
 * Maps each parked human-task node to the assignees recorded on its open visit, for display on the canvas.
 * When several branches are parked on a node, their assignees are combined without repeats.
 *
 * @param history the full instance history
 * @param activeIds the ids of the currently active nodes
 * @return node id to assignees; nodes without assignees are absent
 */
export function parkedAssignees(history: HistoryEntry[], activeIds: ReadonlySet<string>): Map<string, string[]> {
  const result = new Map<string, string[]>();
  for (const visit of history) {
    if (visit.completedOn || !visit.assignees?.length || !activeIds.has(visit.nodeId)) continue;
    result.set(visit.nodeId, [...new Set([...(result.get(visit.nodeId) ?? []), ...visit.assignees])]);
  }
  return result;
}
