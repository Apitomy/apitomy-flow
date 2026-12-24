import type { Workflow } from '../types/workflow.ts';
import type { ValidationProblem } from '../types/validation.ts';
import { drawableWorkflow } from '../utils/malformed.ts';
import { normalizeWorkflow } from '../validation/workflowShape.ts';
import { applyChangeSetChecked } from './applyChangeSet.ts';
import type { ChangeSet, ChangeSetResult } from './types.ts';

/** The problems that leave part of a workflow out of `drawableWorkflow`. */
const UNDRAWABLE = new Set(['INVALID_NODES', 'INVALID_EDGES', 'INVALID_NODE', 'INVALID_EDGE']);

/** Maps the result's element ids to their ids before the change set; added elements get a key of their own. */
function originalIds(changeSet: ChangeSet): { nodes: Map<string, string>; edges: Map<string, string> } {
    const nodes = new Map<string, string>();
    const edges = new Map<string, string>();
    changeSet.ops.forEach((op, i) => {
        if (op.op === 'addNode') nodes.set(op.node.id, `added:${i}`);
        else if (op.op === 'addEdge') edges.set(op.edge.id, `added:${i}`);
        else if (op.op === 'renameNode' && op.newId !== op.id) nodes.set(op.newId, nodes.get(op.id) ?? `id:${op.id}`);
    });
    return { nodes, edges };
}

/** The problem's message without the element's index, which changes when other elements are removed. */
function fieldMessage(problem: ValidationProblem): string {
    return problem.nodeId === undefined && problem.edgeId === undefined
        ? problem.message : problem.message.replace(/^(nodes|edges)\[\d+\]\.?/, '');
}

/**
 * Finds the first shape error a change set introduces. Errors are counted per element and field, so existing
 * ones do not count, even when their element is renamed or their list entry moves.
 */
function introducedShapeError(before: Workflow, after: Workflow, changeSet: ChangeSet): string | null {
    const introduced = normalizeWorkflow(after).problems.filter(problem => problem.severity === 'error');
    if (introduced.length === 0) return null;
    const ids = originalIds(changeSet);
    const key = (problem: ValidationProblem, node?: string, edge?: string) =>
        JSON.stringify([problem.code, node, edge, fieldMessage(problem).replace(/\[\d+\]/g, '[]')]);
    const existing = new Map<string, number>();
    for (const problem of normalizeWorkflow(before).problems) {
        const k = key(problem, problem.nodeId && `id:${problem.nodeId}`, problem.edgeId && `id:${problem.edgeId}`);
        existing.set(k, (existing.get(k) ?? 0) + 1);
    }
    for (const problem of introduced) {
        const { nodeId, edgeId } = problem;
        const k = key(problem, nodeId && (ids.nodes.get(nodeId) ?? `id:${nodeId}`),
            edgeId && (ids.edges.get(edgeId) ?? `id:${edgeId}`));
        const count = existing.get(k) ?? 0;
        if (count === 0) {
            const element = nodeId !== undefined ? `Node "${nodeId}": ` : edgeId !== undefined ? `Edge "${edgeId}": ` : '';
            return element + fieldMessage(problem);
        }
        existing.set(k, count - 1);
    }
    return null;
}

/**
 * Applies a change set for the editor: like {@link applyChangeSetChecked}, but also refuses one that introduces
 * wrongly shaped values. `applyChangeSet` itself stays shape-agnostic because the engines share its semantics.
 * Errors the workflow already has are not held against the change set, so such a workflow can still be repaired.
 *
 * @param workflow the workflow to change; never mutated
 * @param changeSet the change set to apply
 * @param currentRevision the workflow's content revision
 * @returns the changed workflow, or the error; an introduced shape error is `malformed` without `opIndex`
 */
export function applyWellShapedChangeSet(workflow: Workflow, changeSet: ChangeSet,
    currentRevision: string): ChangeSetResult {
    if (drawableWorkflow(workflow) !== workflow) {
        const cause = normalizeWorkflow(workflow).problems.find(problem => UNDRAWABLE.has(problem.code));
        return { ok: false, error: { code: 'malformed',
            reason: `The current workflow cannot be edited: ${cause?.message}` } };
    }
    const result = applyChangeSetChecked(workflow, changeSet, currentRevision);
    const reason = result.ok ? introducedShapeError(workflow, result.workflow, changeSet) : null;
    return reason === null ? result : { ok: false, error: { code: 'malformed', reason } };
}
