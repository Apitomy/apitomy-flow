import { describe, it, expect } from 'vitest';
import { createEditorState, editorReducer, type EditorCommand, type EditorState } from '../hooks/editorState.ts';
import { createEditorHandle } from '../hooks/editorHandle.ts';
import { layoutWorkflow } from '../layout/layoutWorkflow.ts';
import type { Workflow } from '../types/workflow.ts';
import type { AppliedChangeLayout } from './appliedLayout.ts';
import { buildProposalOverlay, proposalDetails } from './proposalOverlay.ts';
import type { ChangeOp } from './types.ts';

type Point = { x: number; y: number };

const workflow = (): Workflow => ({ id: 'w', name: 'W', nodes: [
    { id: 's', type: 'start', name: 'S', config: {}, position: { x: 0, y: 0 } },
    { id: 'a', type: 'action', name: 'A', config: {}, position: { x: 200, y: 300 } },
    { id: 'e', type: 'end', name: 'E', config: {}, position: { x: 500, y: 0 } },
], edges: [
    { id: 'sa', source: 's', target: 'a', priority: 0, isDefault: false },
    { id: 'ae', source: 'a', target: 'e', priority: 0, isDefault: false },
] });

const addWait: ChangeOp[] = [
    { op: 'removeEdge', id: 'ae' },
    { op: 'addNode', node: { id: 'w', type: 'wait', name: 'Wait', config: { duration: 'PT1M' } } },
    { op: 'addEdge', edge: { id: 'aw', source: 'a', target: 'w', priority: 0, isDefault: false } },
    { op: 'addEdge', edge: { id: 'we', source: 'w', target: 'e', priority: 0, isDefault: false } },
];

/** Stages the ops through the editor handle, exactly as a host does. */
function review(ops: ChangeOp[], layout: AppliedChangeLayout = 'place'): EditorState {
    let state = createEditorState(workflow());
    const result = createEditorHandle({ state: () => state, readOnly: () => false, problems: () => [], layout: () => layout,
        dispatch: command => { state = editorReducer(state, command); },
    }).propose({ id: 'cs', baseRevision: state.contentRevision, author: 'agent:t', summary: 's', ops });
    expect(result).toEqual({ status: 'staged' });
    return state;
}

const run = (state: EditorState, ...commands: EditorCommand[]) => commands.reduce(editorReducer, state);
const drag = (id: string, position: Point, dragging = false): EditorCommand =>
    ({ type: 'nodesChange', changes: [{ type: 'position', id, position, dragging }] });
const byId = (nodes: { id: string; position?: Point | null }[]) =>
    Object.fromEntries(nodes.map(node => [node.id, node.position])) as Record<string, Point>;
const documentLayout = (state: EditorState) => byId(state.document.nodes);
const canvas = (state: EditorState) =>
    byId(buildProposalOverlay(state.nodes, state.edges, state.document, state.proposal, state.moved).nodes);
const accept: EditorCommand = { type: 'acceptProposal' };
const reject: EditorCommand = { type: 'rejectProposal' };
const editName: EditorCommand = { type: 'nodeData', id: 'a', data: { name: 'Edited' } };
const MOVED = { x: 40, y: 900 };

describe("moves during the review of a 'place' proposal", () => {
    it('shows a drag while it happens and after it ends', () => {
        const staged = review(addWait);
        expect(canvas(run(staged, drag('a', MOVED, true))).a).toEqual(MOVED);
        const moved = run(staged, drag('a', MOVED));
        expect(canvas(moved)).toEqual({ ...canvas(staged), a: MOVED });
        expect(moved.proposal?.stale).toBe(false);
    });

    it('keeps moves when accepting, and the added node at its proposed place', () => {
        const staged = review(addWait);
        const moved = run(staged, drag('a', MOVED), { type: 'positions', positions: { s: { x: -50, y: -60 } } });
        const accepted = run(moved, accept);
        expect(documentLayout(accepted)).toEqual({ ...canvas(staged), a: MOVED, s: { x: -50, y: -60 } });
        expect(documentLayout(accepted)).toEqual(canvas(moved));
        expect(accepted.contentRevision).toBe(run(staged, accept).contentRevision);
    });

    it('shows and keeps a Tidy up', () => {
        const tidied = run(review(addWait), { type: 'tidy' });
        const layout = byId(layoutWorkflow(workflow().nodes, workflow().edges));
        expect(canvas(tidied)).toMatchObject(layout);
        expect(documentLayout(run(tidied, accept))).toMatchObject(layout);
    });

    it('keeps moves when the proposal is rejected or goes stale', () => {
        const moved = run(review(addWait), drag('a', MOVED));
        expect(canvas(run(moved, reject))).toEqual({ ...byId(workflow().nodes), a: MOVED });
        const stale = run(moved, editName);
        expect(stale.proposal?.stale).toBe(true);
        expect(canvas(stale).a).toEqual(MOVED);
        expect(canvas(run(stale, drag('a', { x: 1, y: 2 }))).a).toEqual({ x: 1, y: 2 });
        expect(canvas(run(stale, reject)).a).toEqual(MOVED);
    });

    it('follows undo and redo during the review, and around the accepted change', () => {
        const moved = run(review(addWait), drag('a', MOVED));
        const undone = run(moved, { type: 'undo' });
        expect(canvas(undone).a).toEqual({ x: 200, y: 300 });
        expect(undone.proposal?.stale).toBe(false);
        expect(canvas(run(undone, { type: 'redo' })).a).toEqual(MOVED);
        expect(documentLayout(run(undone, accept)).a).toEqual({ x: 200, y: 300 });

        const accepted = run(moved, accept);
        expect(accepted.past).toHaveLength(moved.past.length + 1);
        const reverted = run(accepted, { type: 'undo' });
        expect(reverted.document).toEqual(moved.document);
        expect(documentLayout(run(reverted, { type: 'redo' }))).toEqual(documentLayout(accepted));
    });

    it('carries the move of a node whose id the proposal changes', () => {
        const staged = review([{ op: 'renameNode', id: 'a', newId: 'tmp' }, { op: 'renameNode', id: 'tmp', newId: 'b' }]);
        const moved = run(staged, drag('a', MOVED));
        expect(canvas(moved)).toMatchObject({ a: MOVED, b: MOVED });
        expect(documentLayout(run(moved, accept))).toEqual({ s: { x: 0, y: 0 }, b: MOVED, e: { x: 500, y: 0 } });
    });

    it('lets the pointer through the ghost of a renamed node, and shows both versions of the node', () => {
        const ops: ChangeOp[] = [{ op: 'renameNode', id: 'a', newId: 'b' }, ...addWait.slice(1, 2)];
        const { nodes, edges, document, proposal } = review(ops);
        const ghosts = buildProposalOverlay(nodes, edges, document, proposal).nodes;
        expect(ghosts.find(node => node.id === 'b')?.style).toEqual({ pointerEvents: 'none' });
        expect(ghosts.find(node => node.id === 'w')?.style).toBeUndefined();
        expect(proposalDetails(document, proposal!.preview, 'a', proposal!.changeSet))
            .toMatchObject({ before: { id: 'a' }, after: { id: 'b' } });
    });

    it('does not move a new node that takes over the id of a renamed one', () => {
        const place = { x: 700, y: 700 };
        const staged = review([{ op: 'renameNode', id: 'a', newId: 'b' },
            { op: 'addNode', node: { id: 'a', type: 'wait', name: 'New', config: {}, position: place } }]);
        const moved = run(staged, drag('a', MOVED));
        expect(canvas(moved)).toMatchObject({ a: MOVED, b: MOVED });
        expect(documentLayout(run(moved, accept))).toMatchObject({ a: place, b: MOVED });
    });

    it('lets a node that is removed be moved, and drops it on accept', () => {
        const moved = run(review([{ op: 'removeNode', id: 'a' }]), drag('a', MOVED));
        expect(canvas(moved).a).toEqual(MOVED);
        expect(documentLayout(run(moved, accept))).toEqual({ s: { x: 0, y: 0 }, e: { x: 500, y: 0 } });
        expect(documentLayout(run(moved, reject)).a).toEqual(MOVED);
    });

    it('shows a node that is removed and added again at its proposed place until it is moved', () => {
        const place = { x: 700, y: 700 };
        const staged = review([{ op: 'removeNode', id: 'a' },
            { op: 'addNode', node: { id: 'a', type: 'wait', name: 'A', config: {}, position: place } }]);
        expect(canvas(staged).a).toEqual(place);
        expect(documentLayout(run(staged, accept)).a).toEqual(place);
        const moved = run(staged, drag('a', MOVED));
        expect(canvas(moved).a).toEqual(MOVED);
        expect(documentLayout(run(moved, accept)).a).toEqual(MOVED);
    });
});

describe("moves during the review of a 'tidy' proposal", () => {
    it('keeps the tidied layout except for the nodes that were moved', () => {
        const staged = review(addWait, 'tidy');
        expect(canvas(staged)).toEqual(byId(staged.proposal!.preview.nodes));
        expect(canvas(staged).a).not.toEqual(documentLayout(staged).a);
        const moved = run(staged, drag('a', MOVED));
        expect(canvas(moved)).toEqual({ ...canvas(staged), a: MOVED });
        expect(documentLayout(run(moved, accept))).toEqual(canvas(moved));
        expect(documentLayout(run(moved, reject))).toEqual({ ...byId(workflow().nodes), a: MOVED });
        expect(canvas(run(moved, { type: 'undo' }))).toEqual(canvas(staged));
    });

    it('keeps a node that is moved to, or past, the place it had before the proposal', () => {
        const staged = review(addWait, 'tidy');
        const original = documentLayout(staged).a;
        for (const moved of [run(staged, drag('a', original)), run(staged, drag('a', MOVED), drag('a', original))]) {
            expect(canvas(moved)).toEqual({ ...canvas(staged), a: original });
            expect(documentLayout(run(moved, accept))).toEqual(canvas(moved));
            expect(canvas(run(moved, { type: 'tidy' }))).toEqual(canvas(staged));
        }
        expect(canvas(run(staged, drag('a', original, true))).a).toEqual(original);
        const undone = run(staged, drag('a', MOVED), drag('a', original), { type: 'undo' }, { type: 'undo' });
        expect(canvas(undone)).toEqual(canvas(staged));
        expect(canvas(run(undone, { type: 'redo' }, { type: 'redo' })).a).toEqual(original);
    });

    it('forgets the moves of an earlier proposal, also in the undo history', () => {
        const first = run(review(addWait, 'tidy'), drag('a', MOVED), drag('a', { x: 200, y: 300 }), reject);
        const staged = run(first, { type: 'propose', changeSet: { ...review(addWait).proposal!.changeSet, id: 'cs2' },
            preview: review(addWait, 'tidy').proposal!.preview, layout: 'tidy' });
        expect(canvas(staged)).toEqual(canvas(review(addWait, 'tidy')));
        expect(staged.past.every(entry => entry.moved.size === 0)).toBe(true);
    });

    it('shows nodes that swap ids where accepting puts them', () => {
        const staged = review([...addWait, { op: 'renameNode', id: 'a', newId: 'x' }, { op: 'renameNode', id: 'e', newId: 'a' },
            { op: 'renameNode', id: 'x', newId: 'e' }], 'tidy');
        const accepted = documentLayout(run(staged, accept));
        expect(canvas(staged)).toMatchObject({ a: accepted.e, e: accepted.a });
    });

    it('commits the reviewed layout when the host applies the staged change set', () => {
        for (const layout of ['place', 'tidy'] as const) {
            const moved = run(review(addWait, layout), drag('a', MOVED));
            const applied = run(moved, { type: 'applyChangeSet', changeSet: structuredClone(moved.proposal!.changeSet), layout });
            expect(documentLayout(applied)).toEqual(canvas(moved));
            expect(applied.proposal).toBeNull();
        }
    });

    it('returns to the tidied layout on Tidy up, and to the moves when that is undone', () => {
        const staged = review(addWait, 'tidy');
        const moved = run(staged, drag('a', MOVED));
        const tidied = run(moved, { type: 'tidy' });
        expect(canvas(tidied)).toEqual(canvas(staged));
        expect(documentLayout(run(tidied, accept))).toEqual(canvas(staged));
        expect(canvas(run(tidied, { type: 'undo' }))).toEqual(canvas(moved));
    });

    it('shows a Tidy up when the proposal does not change the structure', () => {
        const tidied = run(review([{ op: 'updateNode', id: 'a', patch: { name: 'B' } }], 'tidy'), { type: 'tidy' });
        const layout = byId(layoutWorkflow(workflow().nodes, workflow().edges));
        expect(canvas(tidied)).toEqual(layout);
        expect(documentLayout(run(tidied, accept))).toEqual(layout);
    });

    it('shows the layout of the document once stale, because it can no longer be accepted', () => {
        const stale = run(review(addWait, 'tidy'), drag('a', MOVED), editName);
        expect(canvas(stale)).toMatchObject({ ...byId(workflow().nodes), a: MOVED });
        const tidied = run(stale, { type: 'tidy' });
        expect(canvas(tidied)).toMatchObject(documentLayout(tidied));
    });
});
