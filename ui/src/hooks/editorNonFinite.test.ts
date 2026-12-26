import { describe, it, expect } from 'vitest';
import { createEditorState, editorReducer, type EditorCommand, type EditorState } from './editorState.ts';
import { createEditorHandle } from './editorHandle.ts';
import { computeContentRevision, documentRevision } from '../changeset/contentRevision.ts';
import { parseWorkflow } from '../utils/workflowIo.ts';
import { validateWorkflow } from '../validation/validateWorkflow.ts';
import type { ChangeOp } from '../changeset/types.ts';
import type { Workflow } from '../types/workflow.ts';

const workflow = (config: object = {}, extra: object = {}): Workflow => ({ id: 'w', name: 'W', nodes: [
    { id: 's', type: 'start', name: 'S', config: {}, position: { x: 0, y: 0 } },
    { id: 'a', type: 'action', name: 'A', config: { actionType: 'x', ...config }, position: { x: 200, y: 0 } },
    { id: 'e', type: 'end', name: 'E', config: {}, position: { x: 400, y: 0 } },
], edges: [
    { id: 'sa', source: 's', target: 'a', priority: 0, isDefault: false },
    { id: 'ae', source: 'a', target: 'e', priority: 0, isDefault: false },
], ...extra }) as Workflow;

const broken = () => workflow({ 'x-limit': { max: [Infinity] } });
const nonFinite = (raw: unknown) => validateWorkflow(raw).filter(problem => problem.code === 'NON_FINITE_NUMBER');

function harness(initial: Workflow) {
    let state = createEditorState(initial);
    const dispatch = (command: EditorCommand) => { state = editorReducer(state, command); };
    const handle = createEditorHandle({ state: () => state, dispatch, readOnly: () => false, problems: () => [] });
    const changeSet = (ops: ChangeOp[]) => ({ id: 'c', baseRevision: handle.getSnapshot().contentRevision,
        author: 'agent:t' as const, summary: 's', ops });
    return { handle, dispatch, changeSet, state: (): EditorState => state };
}

describe('content revision of a document with a non-finite number', () => {
    it('equals the public one for valid documents and tells non-finite values apart', () => {
        expect(documentRevision(workflow())).toBe(computeContentRevision(workflow()));
        const values = [null, 'Infinity', Infinity, -Infinity, NaN, 0];
        expect(new Set(values.map(value => documentRevision(workflow({ value })))).size).toBe(values.length);
        expect(() => computeContentRevision(broken())).toThrow(TypeError);
    });
});

describe('validation of non-finite numbers', () => {
    it('reports each one with its element and path', () => {
        const raw = { ...broken(), 'x-host': { rate: NaN } } as unknown as Workflow;
        (raw.edges[1] as unknown as Record<string, unknown>)['x-weight'] = -Infinity;
        expect(nonFinite(raw)).toEqual([
            { severity: 'error', code: 'NON_FINITE_NUMBER', message: 'x-host.rate must be a finite number' },
            { severity: 'error', code: 'NON_FINITE_NUMBER', nodeId: 'a',
                message: 'nodes[1].config.x-limit.max[0] must be a finite number' },
            { severity: 'error', code: 'NON_FINITE_NUMBER', edgeId: 'ae', message: 'edges[1].x-weight must be a finite number' },
        ]);
    });

    it('does not repeat a number that is already reported', () => {
        const raw = workflow({}, { version: Infinity });
        raw.nodes[1].position = { x: Infinity, y: 0 };
        raw.edges[0].priority = Infinity;
        expect(validateWorkflow(raw).map(problem => problem.code))
            .toEqual(['INVALID_WORKFLOW_VERSION', 'INVALID_NODE_POSITION', 'INVALID_EDGE_PRIORITY']);
    });

    it('rejects an import', () => {
        const text = JSON.stringify(workflow({ limit: 0 })).replace('"limit":0', '"limit":1e999');
        const result = parseWorkflow(text);
        expect(result.workflow).toBeUndefined();
        expect(result.error).toBe('nodes[1].config.limit must be a finite number');
    });
});

describe('editing a document with a non-finite number', () => {
    it('opens, edits, undoes and replaces it', () => {
        const { handle, dispatch, state } = harness(broken());
        const revision = state().contentRevision;
        dispatch({ type: 'nodeData', id: 's', data: { name: 'Begin' } });
        expect(state().contentRevision).not.toBe(revision);
        dispatch({ type: 'undo' });
        expect(state().contentRevision).toBe(revision);
        handle.replace(workflow());
        expect(state().contentRevision).toBe(computeContentRevision(workflow()));
        handle.replace(broken());
        expect(state().contentRevision).toBe(revision);
        expect(state().document).toEqual(broken());
    });

    it('sees a change between null and a non-finite number', () => {
        const { dispatch, state } = harness(workflow({ limit: Infinity }));
        dispatch({ type: 'nodeData', id: 'a', data: { config: { actionType: 'x', limit: null } as never } });
        expect(state().document).toEqual(workflow({ limit: null }));
        expect(state().contentRevision).toBe(computeContentRevision(workflow({ limit: null })));
    });

    it('does not take a layout change or a no-op for an edit when a value is NaN', () => {
        const { dispatch, state } = harness(workflow({ limit: NaN }));
        const initial = state();
        dispatch({ type: 'import', workflow: workflow({ limit: NaN }) });
        expect(state().past).toHaveLength(0);
        const moved = workflow({ limit: NaN });
        moved.nodes[0].position = { x: 5, y: 5 };
        dispatch({ type: 'import', workflow: moved });
        expect(state().past).toHaveLength(1);
        expect(state().semanticDocument).toBe(initial.semanticDocument);
    });
});

const INTRODUCED: [string, ChangeOp, string][] = [
    ['updateNode', { op: 'updateNode', id: 'a', patch: { config: { limit: Infinity } } }, 'Node "a": config.limit must be a finite number'],
    ['addNode', { op: 'addNode', node: { id: 'n', type: 'wait', name: 'N', config: { 'x-n': [NaN] } } as never }, 'Node "n": config.x-n[0] must be a finite number'],
    ['updateEdge', { op: 'updateEdge', id: 'sa', patch: { 'x-w': -Infinity } as never }, 'Edge "sa": x-w must be a finite number'],
    ['edge priority', { op: 'updateEdge', id: 'sa', patch: { priority: Infinity } }, 'Edge "sa": priority must be a 32-bit integer'],
    ['metadata', { op: 'metadata', patch: { version: Infinity } }, 'version must be a 32-bit integer'],
];

describe('change sets and non-finite numbers', () => {
    it.each(INTRODUCED)('rejects one introduced by %s', (_, op, reason) => {
        const { handle, changeSet, state } = harness(workflow());
        const before = state();
        const rejected = { status: 'rejected', error: { code: 'malformed', reason } };
        expect(handle.propose(changeSet([op]))).toEqual(rejected);
        expect(handle.apply(changeSet([op]))).toEqual(rejected);
        expect(state()).toBe(before);
    });

    it('can edit and repair a document that already has one', () => {
        const { handle, changeSet, state } = harness(broken());
        expect(handle.propose(changeSet([{ op: 'renameNode', id: 'a', newId: 'b' }]))).toEqual({ status: 'staged' });
        expect(handle.apply(changeSet([{ op: 'updateNode', id: 'a', unset: ['x-limit'] }]))).toEqual({ status: 'applied' });
        expect(state().contentRevision).toBe(computeContentRevision(workflow()));
    });
});
