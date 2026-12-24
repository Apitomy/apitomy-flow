import { describe, it, expect } from 'vitest';
import { createEditorState, editorReducer, type EditorCommand, type EditorState } from './editorState.ts';
import { readOnlyCommand } from './editorReadOnly.ts';
import { createEditorHandle } from './editorHandle.ts';
import type { ChangeOp, ChangeSet } from '../changeset/types.ts';
import type { Workflow } from '../types/workflow.ts';

const workflow = (): Workflow => ({ id: 'w', name: 'W', nodes: [
    { id: 's', type: 'start', name: 'S', config: {}, position: { x: 0, y: 0 } },
    { id: 'e', type: 'end', name: 'E', config: {}, position: { x: 300, y: 0 } },
], edges: [{ id: 'se', source: 's', target: 'e', priority: 0, isDefault: false }] });

function harness(readOnly = false, layout: 'place' | 'tidy' = 'place', selectApplied?: boolean, initial = workflow()) {
    let state: EditorState = createEditorState(initial);
    const handle = createEditorHandle({
        state: () => state,
        dispatch: (command: EditorCommand) => {
            const allowed = command.type === 'import' ? command : readOnly ? readOnlyCommand(command) : command;
            if (allowed) state = editorReducer(state, allowed);
        },
        readOnly: () => readOnly,
        problems: () => [],
        layout: () => layout,
        ...(selectApplied === undefined ? {} : { selectApplied: () => selectApplied }),
    });
    return { handle, state: () => state, dispatch: (command: EditorCommand) => { state = editorReducer(state, command); } };
}

const rename = (baseRevision: string, id = 'cs'): ChangeSet =>
    ({ id, baseRevision, author: 'agent:t', summary: 'Rename', ops: [{ op: 'metadata', patch: { name: 'New' } }] });

const renameEnd = (baseRevision: string): ChangeSet => ({ id: 'n', baseRevision, author: 'agent:t', summary: 'Rename end',
    ops: [{ op: 'updateNode', id: 'e', patch: { name: 'End' } }] });

describe('createEditorHandle', () => {
    it('stages a valid proposal', () => {
        const { handle, state } = harness();
        expect(handle.propose(rename(handle.getSnapshot().contentRevision))).toEqual({ status: 'staged' });
        expect(state().proposal?.preview.name).toBe('New');
    });

    it('rejects stale and invalid change sets with codes', () => {
        const { handle } = harness();
        expect(handle.propose(rename('sha256:old'))).toMatchObject({ status: 'rejected', error: { code: 'stale' } });
        const bad: ChangeSet = { ...rename(handle.getSnapshot().contentRevision), ops: [{ op: 'removeNode', id: 'nope' }] };
        expect(handle.apply(bad)).toMatchObject({ status: 'rejected', error: { code: 'target-missing', opIndex: 0 } });
    });

    it('rejects a change set that cannot be cloned as malformed instead of throwing', () => {
        const { handle, state } = harness();
        const revision = handle.getSnapshot().contentRevision;
        const bad = { ...rename(revision), ops: [{ op: 'metadata', patch: { name: 'X', fn: () => 1 } }] } as unknown as ChangeSet;
        const proposed = handle.propose(bad);
        expect(proposed.status === 'rejected' && proposed.error.code).toBe('malformed');
        const applied = handle.apply(bad);
        expect(applied.status === 'rejected' && applied.error.code).toBe('malformed');
        expect(state().proposal).toBeNull();
    });

    it('applies and advances the revision', () => {
        const { handle, state } = harness();
        const before = handle.getSnapshot().contentRevision;
        expect(handle.apply(rename(before))).toEqual({ status: 'applied' });
        expect(handle.getSnapshot().contentRevision).not.toBe(before);
        expect(state().origin).toBe('agent:t');
    });

    it('refuses to apply when read-only but still previews', () => {
        const { handle } = harness(true);
        const revision = handle.getSnapshot().contentRevision;
        expect(handle.apply(rename(revision))).toMatchObject({ status: 'rejected', error: { code: 'read-only' } });
        expect(handle.propose(rename(revision))).toEqual({ status: 'staged' });
    });

    it('replaces the document as a host change that keeps existing positions', () => {
        const { handle, state } = harness();
        const next = workflow();
        next.nodes.push({ id: 'x', type: 'wait', name: 'X', config: {} });
        handle.replace(next);
        expect(state().origin).toBe('host');
        expect(state().document.nodes[0].position).toEqual({ x: 0, y: 0 });
        expect(state().document.nodes[2].position).toBeDefined();
    });

    it('does not select applied changes when the host disables it', () => {
        const { handle, state } = harness(false, 'place', false);
        handle.apply(renameEnd(handle.getSnapshot().contentRevision));
        expect(state().nodes.some(node => node.selected)).toBe(false);
        expect(state().selectedNodeId).toBeNull();
    });

    it('withdraws, clears the applied selection and returns detached snapshots', () => {
        const { handle, state } = harness();
        handle.apply(renameEnd(handle.getSnapshot().contentRevision));
        expect(state().nodes.filter(node => node.selected).map(node => node.id)).toEqual(['e']);
        expect(state().selectedNodeId).toBe('e');
        handle.clearHighlights();
        expect(state().nodes.some(node => node.selected)).toBe(false);
        expect(state().selectedNodeId).toBeNull();
        handle.propose(rename(handle.getSnapshot().contentRevision, 'b'));
        handle.withdraw('b');
        expect(state().proposal).toBeNull();
        const snapshot = handle.getSnapshot();
        snapshot.workflow.nodes.length = 0;
        expect(state().document.nodes).toHaveLength(2);
        expect(snapshot.selection).toEqual({ nodeIds: [], edgeIds: [] });
    });
});

describe('applied change layout', () => {
    const addEnd = (baseRevision: string): ChangeSet => ({ id: 'add', baseRevision, author: 'agent:t', summary: 'Add',
        ops: [{ op: 'addNode', node: { id: 'x', type: 'end', name: 'X', config: {} } },
            { op: 'addEdge', edge: { id: 'sx', source: 's', target: 'x', priority: 0, isDefault: false } }] });
    const position = (document: { nodes: { id: string; position?: unknown }[] }, id: string) =>
        document.nodes.find(node => node.id === id)?.position;

    it("previews and applies tidied layouts when the host chooses 'tidy'", () => {
        const placed = harness(false, 'place');
        const tidied = harness(false, 'tidy');
        placed.handle.propose(addEnd(placed.handle.getSnapshot().contentRevision));
        tidied.handle.propose(addEnd(tidied.handle.getSnapshot().contentRevision));
        expect(position(tidied.state().proposal!.preview, 's')).not.toEqual(position(placed.state().proposal!.preview, 's'));
        expect(position(placed.state().proposal!.preview, 's')).toEqual({ x: 0, y: 0 });

        const applied = harness(false, 'tidy');
        applied.handle.apply(addEnd(applied.handle.getSnapshot().contentRevision));
        expect(position(applied.state().document, 's')).not.toEqual({ x: 0, y: 0 });
    });
});

describe('handle while simulating (#192)', () => {
    it.each(['apply', 'propose'] as const)('%s leaves simulation mode before changing the document', method => {
        const { handle, state, dispatch } = harness();
        dispatch({ type: 'mode', simulating: true });
        expect(state().simulating).toBe(true);
        expect(handle[method](rename(handle.getSnapshot().contentRevision)).status).not.toBe('rejected');
        expect(state().simulating).toBe(false);
    });

    it('keeps simulating when the change set is rejected', () => {
        const { handle, state, dispatch } = harness();
        dispatch({ type: 'mode', simulating: true });
        expect(handle.apply(rename('sha256:old')).status).toBe('rejected');
        expect(state().simulating).toBe(true);
    });

    describe('select', () => {
        function revealHarness() {
            let state: EditorState = createEditorState(workflow());
            const reveals: unknown[] = [];
            const handle = createEditorHandle({
                state: () => state,
                dispatch: (command: EditorCommand) => { state = editorReducer(state, command); },
                readOnly: () => false,
                problems: () => [],
                reveal: (target, center) => { reveals.push({ target, center }); },
            });
            return { handle, state: () => state, reveals };
        }

        it('selects a node and reveals it without centering by default', () => {
            const { handle, state, reveals } = revealHarness();
            handle.select({ nodeId: 'e' });
            expect(state().selectedNodeId).toBe('e');
            expect(reveals).toEqual([{ target: { nodeId: 'e' }, center: false }]);
        });

        it('selects an edge and centers it on request', () => {
            const { handle, state, reveals } = revealHarness();
            handle.select({ edgeId: 'se' }, { center: true });
            expect(state().selectedEdgeId).toBe('se');
            expect(reveals).toEqual([{ target: { edgeId: 'se' }, center: true }]);
        });

        it('clears the selection for null', () => {
            const { handle, state, reveals } = revealHarness();
            handle.select({ nodeId: 's' });
            handle.select(null, { center: true });
            expect(state().selectedNodeId).toBeNull();
            expect(state().selectedEdgeId).toBeNull();
            expect(reveals.at(-1)).toEqual({ target: null, center: false });
        });

        it('clears the selection for unknown ids', () => {
            const { handle, state, reveals } = revealHarness();
            handle.select({ nodeId: 's' });
            handle.select({ nodeId: 'missing' }, { center: true });
            expect(state().selectedNodeId).toBeNull();
            expect(reveals.at(-1)).toEqual({ target: null, center: false });
        });

        it('keeps both ids like dispatch and reveals the node', () => {
            const { handle, state, reveals } = revealHarness();
            handle.select({ nodeId: 's', edgeId: 'se' }, { center: true });
            expect(state().selectedNodeId).toBe('s');
            expect(state().selectedEdgeId).toBe('se');
            expect(reveals).toEqual([{ target: { nodeId: 's' }, center: true }]);
        });

        it('selects even when read-only', () => {
            const { handle, state } = harness(true);
            handle.select({ nodeId: 'e' });
            expect(state().selectedNodeId).toBe('e');
        });
    });
});

/** Wrongly shaped JSON as a host or agent could supply it. */
const malformed = (value: unknown) => value as never;

describe('wrongly shaped values', () => {
    const task = (config: Record<string, unknown> = {}, extra: Record<string, unknown> = {}): Workflow => {
        const result = workflow();
        result.nodes.splice(1, 0, { id: 'h', type: 'human-task', name: 'H', config: malformed(config), position: { x: 150, y: 0 } });
        Object.assign(result.edges[0], extra);
        return result;
    };
    const on = (initial: Workflow) => {
        const { handle, state, dispatch } = harness(false, 'place', undefined, initial);
        const changeSet = (ops: ChangeOp[]): ChangeSet => ({ id: 'cs', baseRevision: handle.getSnapshot().contentRevision,
            author: 'agent:t', summary: 'Change', ops });
        return { handle, state, dispatch, changeSet };
    };
    const config = (patch: Record<string, unknown>): ChangeOp => ({ op: 'updateNode', id: 'h', patch: { config: patch } });

    it.each<[string, ChangeOp[], RegExp]>([
        ['human-task timeout', [config({ timeout: { duration: 'PT1H' } })], /^Node "h": config\.timeout must be a string$/],
        ['outputs map', [config({ outputs: { approved: 'boolean' } })], /^Node "h": config\.outputs must be an array$/],
        ['null output', [config({ outputs: [{ name: 'a' }, null] })], /^Node "h": config\.outputs\[1\] must be an object$/],
        ['edge label', [{ op: 'updateEdge', id: 'se', patch: { label: malformed({ text: 'x' }) } }], /^Edge "se": label must be a string$/],
        ['edge condition', [{ op: 'updateEdge', id: 'se', patch: { condition: malformed({}) } }], /^Edge "se": condition must be a string$/],
        ['added node', [{ op: 'addNode', node: { id: 'x', type: 'start', name: 'X', config: malformed({ inputs: {} }) } }],
            /^Node "x": config\.inputs must be an array$/],
        ['metadata', [{ op: 'metadata', patch: { version: 1.5 } }], /^version must be a 32-bit integer$/],
    ])('rejects a change set that introduces a malformed %s', (_, ops, reason) => {
        for (const method of ['propose', 'apply'] as const) {
            const { handle, state, changeSet } = on(task());
            const before = state();
            const result = handle[method](changeSet(ops));
            expect(result).toEqual({ status: 'rejected', error: { code: 'malformed', reason: expect.stringMatching(reason) } });
            expect(state()).toBe(before);
        }
    });

    it('still applies change sets with warnings or semantic errors', () => {
        const { handle, changeSet } = on(task());
        expect(handle.apply(changeSet([config({ timeout: 'soon', outputs: [{ name: '' }] }),
            { op: 'removeNode', id: 'e' }]))).toEqual({ status: 'applied' });
    });

    it.each<[string, ChangeOp[]]>([
        ['fix the value', [{ op: 'updateNode', id: 'h', unset: ['timeout'] }]],
        ['touch something else', [{ op: 'metadata', patch: { name: 'New' } }]],
        ['rename the element', [{ op: 'renameNode', id: 'h', newId: 'h2' }]],
        ['shift the element', [{ op: 'removeNode', id: 's' }]],
        ['move a malformed entry', [config({ outputs: [{ name: 'new' }, null] })]],
    ])('lets a change set %s in a document that is already malformed', (_, ops) => {
        const { handle, changeSet } = on(task({ timeout: { a: 1 }, outputs: [null] }, { label: { text: 'x' } }));
        expect(handle.propose(changeSet(ops))).toEqual({ status: 'staged' });
        expect(handle.apply(changeSet(ops))).toEqual({ status: 'applied' });
    });

    it('does not excuse new errors by existing ones', () => {
        const { handle, changeSet } = on(task({ timeout: { a: 1 }, outputs: [null] }));
        const refused = { status: 'rejected', error: { code: 'malformed' } };
        expect(handle.apply(changeSet([config({ outputs: [null, null] })]))).toMatchObject(refused);
        expect(handle.apply(changeSet([config({ title: {} })]))).toMatchObject(refused);
        const again = { id: 'h', type: 'human-task', name: 'H', config: malformed({ timeout: {} }) } as const;
        expect(handle.apply(changeSet([{ op: 'renameNode', id: 'h', newId: 'old' }, { op: 'addNode', node: again }])))
            .toMatchObject(refused);
    });

    it('cannot be bypassed by accepting a proposal', () => {
        const { state, dispatch, changeSet } = on(task());
        const bad = changeSet([config({ timeout: {} })]);
        // Staged behind the handle's back: the reducer checks again on acceptance.
        dispatch({ type: 'propose', changeSet: bad, preview: task({ timeout: {} }) });
        dispatch({ type: 'acceptProposal' });
        expect(state().document).toEqual(task());
    });

    it('names the element that prevents editing, not another problem', () => {
        const base = workflow();
        const nodes = [{ ...base.nodes[0], config: { inputs: 'x' } }, ...base.nodes.slice(1), null];
        const { handle, changeSet } = on(malformed({ ...base, nodes }) as Workflow);
        expect(handle.apply(changeSet([{ op: 'metadata', patch: { name: 'New' } }]))).toMatchObject(
            { error: { reason: expect.stringMatching(/cannot be edited: nodes\[2\] must be an object/) } });
    });

    it.each<[string, Record<string, unknown>]>([
        ['null elements', { nodes: [...workflow().nodes, null], edges: [null, ...workflow().edges] }],
        ['nodes that are not a list', { nodes: { a: 1 } }],
        ['edges that are not a list', { edges: 'x' }],
    ])('replace keeps a document with %s as supplied and does not throw', (_, extra) => {
        const { handle, state, changeSet, dispatch } = on(workflow());
        const bad = malformed({ ...workflow(), ...extra }) as Workflow;
        handle.replace(bad);
        expect(handle.getSnapshot().workflow).toEqual(bad);
        expect(state().nodes).toHaveLength(Array.isArray(extra.nodes) || !extra.nodes ? 2 : 0);
        handle.select({ nodeId: 's' });
        expect(handle.apply(changeSet([{ op: 'metadata', patch: { name: 'New' } }]))).toMatchObject(
            { status: 'rejected', error: { code: 'malformed', reason: expect.stringContaining('cannot be edited') } });
        dispatch({ type: 'undo' });
        expect(state().document).toEqual(workflow());
        handle.replace(bad);
        handle.replace(workflow());
        expect(handle.apply(changeSet([{ op: 'metadata', patch: { name: 'New' } }]))).toEqual({ status: 'applied' });
    });
});
