import { layoutWorkflow } from '../layout/layoutWorkflow.ts';
import type { Workflow } from '../types/workflow.ts';
import { tidiesLayout, type AppliedChangeLayout } from './appliedLayout.ts';
import type { ChangeSet, NodePositions, StagedProposal } from './types.ts';

/** Collects node positions by id; nodes without a position are left out. */
export function positionsOf(nodes: { id: string; position?: { x: number; y: number } | null }[]): NodePositions {
    return new Map(nodes.flatMap(node => (node.position ? [[node.id, node.position] as const] : [])));
}

/**
 * The layouts of the current document that the proposal's own layout replaces: the one it is based on and, when
 * the proposal tidies the graph, the one Tidy up gives, because the preview is already tidied. A node found
 * anywhere else was moved by the user during the review.
 *
 * @param document the workflow the proposal is staged on
 * @param changeSet the proposed change set
 * @param mode the layout policy the preview was made with
 * @returns the replaced layouts
 */
export function replacedLayouts(document: Workflow, changeSet: ChangeSet, mode: AppliedChangeLayout): NodePositions[] {
    return [positionsOf(document.nodes),
        ...(tidiesLayout(changeSet, mode) ? [positionsOf(layoutWorkflow(document.nodes, document.edges))] : [])];
}

/**
 * Relates the nodes of a proposal's preview to those of the current document.
 *
 * @param changeSet the proposed change set
 * @returns a lookup from a preview node's id to its id in the current document: the id itself unless the node is
 *     renamed, undefined when that id belongs to a node renamed away from it
 */
export function currentIds(changeSet: ChangeSet): (id: string) => string | undefined {
    const renamed = new Map<string, string>();
    for (const op of changeSet.ops) {
        if (op.op === 'addNode') renamed.delete(op.node.id);
        else if (op.op === 'removeNode') renamed.delete(op.id);
        else if (op.op === 'renameNode' && op.newId !== op.id) {
            renamed.set(op.newId, renamed.get(op.id) ?? op.id);
            renamed.delete(op.id);
        }
    }
    const taken = new Set(renamed.values());
    return id => renamed.get(id) ?? (taken.has(id) ? undefined : id);
}

/**
 * Lays out a proposal's preview for the current document: a node the user moved during the review is where the
 * user put it, also when that is its original place, and every other node is where the proposal puts it. A stale proposal can no longer be accepted,
 * so there all existing nodes are where the document has them.
 *
 * @param proposal the staged proposal
 * @param current the current positions of the document's nodes
 * @param moved ids of the document's nodes known to have been moved during the review
 * @returns the preview with the positions to show and to commit on accept
 */
export function reviewedPreview(proposal: StagedProposal, current: NodePositions, moved: ReadonlySet<string>): Workflow {
    const currentId = currentIds(proposal.changeSet);
    return { ...proposal.preview, nodes: proposal.preview.nodes.map(node => {
        const id = currentId(node.id);
        const position = id === undefined ? undefined : current.get(id);
        if (id === undefined || !position) return node;
        const replaced = !proposal.stale && !moved.has(id) && proposal.replacedLayouts.some(layout => {
            const other = layout.get(id);
            return other?.x === position.x && other.y === position.y;
        });
        return replaced ? node : { ...node, position };
    }) };
}
