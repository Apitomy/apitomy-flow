import { describe, expect, it } from 'vitest';
import { createDocumentPublisher, createProposalPublisher, createSelectionPublisher, selectionOf } from './editorNotifications.ts';
import { createEditorState, editorReducer, type EditorState } from './editorState.ts';
import type { Workflow } from '../types/workflow.ts';

const workflow: Workflow = {
    id: 'test', name: 'Test', nodes: [
        { id: 'a', type: 'start', name: 'A', config: {}, position: { x: 0, y: 0 } },
        { id: 'b', type: 'end', name: 'B', config: {}, position: { x: 200, y: 0 } },
    ], edges: [{ id: 'ab', source: 'a', target: 'b', priority: 0, isDefault: false }],
};

describe('committed document notifications', () => {
    it('suppresses mount, presentation, and replay notifications while publishing complete transactions', () => {
        const publish = createDocumentPublisher();
        const received: Workflow[] = [];
        const onChange = (document: Workflow) => received.push(document);
        let state = createEditorState(workflow);
        publish(state, onChange);
        state = editorReducer(state, { type: 'nodesChange', changes: [{ type: 'select', id: 'a', selected: true }] });
        publish(state, onChange);
        expect(received).toEqual([]);
        state = editorReducer(state, { type: 'renameNode', id: 'a', newId: 'renamed' });
        publish(state, onChange);
        publish(state, document => received.push(document)); // effect replay / changed callback identity
        expect(received).toHaveLength(1);
        expect(received[0].nodes[0].id).toBe('renamed');
        expect(received[0].edges[0].source).toBe('renamed');
        state = editorReducer(state, { type: 'delete', nodeIds: ['renamed'] });
        publish(state, onChange);
        expect(received[1].nodes.map(node => node.id)).toEqual(['b']);
        expect(received[1].edges).toEqual([]);
        state = editorReducer(state, { type: 'undo' });
        publish(state, onChange);
        expect(received[2]).toEqual(received[0]);
    });

    it('isolates host mutation from both current document and undo history', () => {
        const publish = createDocumentPublisher();
        const state = editorReducer(createEditorState(workflow), { type: 'nodeData', id: 'a', data: { name: 'New' } });
        publish(state, document => {
            document.nodes[0].name = 'Host mutation';
            document.nodes[0].config.external = true;
            document.edges.length = 0;
        });
        expect(state.document.nodes[0]).toMatchObject({ name: 'New', config: {} });
        expect(state.document.edges).toHaveLength(1);
        expect(editorReducer(state, { type: 'undo' }).document).toEqual(workflow);
    });

    it('publishes mount fallback layout once without making it undoable', () => {
        const publish = createDocumentPublisher();
        const received: Workflow[] = [];
        const state = createEditorState({ ...workflow, nodes: workflow.nodes.map(node => ({ ...node, position: { x: 0, y: 0 } })) });
        publish(state, document => received.push(document));
        publish(state, document => received.push(document));
        expect(received).toHaveLength(1);
        expect(received[0].nodes[1].position!.x).toBeGreaterThan(received[0].nodes[0].position!.x);
        expect(editorReducer(state, { type: 'undo' })).toBe(state);
    });

    it('publishes each proposal resolution once', () => {
        const resolved: string[] = [];
        const publish = createProposalPublisher();
        const state = { ...createEditorState(workflow), proposalSeq: 2, proposalEvents: [
            { seq: 1, id: 'a', outcome: 'withdrawn' as const }, { seq: 2, id: 'b', outcome: 'accepted' as const }] };
        publish(state, (id, outcome) => resolved.push(`${id}:${outcome}`));
        publish(state, (id, outcome) => resolved.push(`${id}:${outcome}`));
        expect(resolved).toEqual(['a:withdrawn', 'b:accepted']);
    });

    it('publishes selection only when it changes', () => {
        const seen: unknown[] = [];
        const publish = createSelectionPublisher();
        const initial = createEditorState(workflow);
        publish(initial, selection => seen.push(selection));
        const nodeId = initial.document.nodes[0].id;
        const selected = editorReducer(initial, { type: 'select', nodeId });
        publish(selected, selection => seen.push(selection));
        publish(selected, selection => seen.push(selection));
        expect(seen).toEqual([{ nodeIds: [nodeId], edgeIds: [] }]);
    });
});

describe('selectionOf', () => {
    const three: Workflow = { ...workflow, nodes: [...workflow.nodes,
        { id: 'c', type: 'end', name: 'C', config: {}, position: { x: 400, y: 0 } }] };
    const highlight = (state: EditorState, flags: Record<string, boolean>) => editorReducer(state, {
        type: 'nodesChange',
        changes: Object.entries(flags).map(([id, selected]) => ({ type: 'select', id, selected })),
    });

    it('leaves out the focused node once a box selection highlights others', () => {
        let state = editorReducer(createEditorState(three), { type: 'select', nodeId: 'a' });
        state = highlight(state, { a: true });
        expect(selectionOf(state)).toEqual({ nodeIds: ['a'], edgeIds: [] });
        state = highlight(state, { a: false, b: true, c: true });
        expect(selectionOf(state)).toEqual({ nodeIds: ['b', 'c'], edgeIds: [] });
    });

    it('leaves out a node that Ctrl-click focused while removing it from the selection', () => {
        let state = highlight(createEditorState(three), { a: true, b: true, c: true });
        state = highlight(state, { c: false });
        state = editorReducer(state, { type: 'select', nodeId: 'c' });
        expect(selectionOf(state)).toEqual({ nodeIds: ['a', 'b'], edgeIds: [] });
    });

    it('leaves out a focused edge once only nodes are highlighted', () => {
        let state = editorReducer(createEditorState(three), { type: 'select', edgeId: 'ab' });
        state = highlight(state, { b: true, c: true });
        expect(selectionOf(state)).toEqual({ nodeIds: ['b', 'c'], edgeIds: [] });
    });

    it('keeps a node and an edge that a host selected together', () => {
        let state = editorReducer(createEditorState(three), { type: 'select', nodeId: 'a', edgeId: 'ab' });
        state = highlight(state, { a: true });
        expect(selectionOf(state)).toEqual({ nodeIds: ['a'], edgeIds: ['ab'] });
        state = highlight(state, { c: true });
        expect(selectionOf(state)).toEqual({ nodeIds: ['a', 'c'], edgeIds: [] });
    });
});
