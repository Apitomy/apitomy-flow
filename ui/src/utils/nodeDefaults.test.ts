import { describe, expect, it } from 'vitest';
import { computeContentRevision } from '../changeset/contentRevision.ts';
import { applyChangeSetChecked } from '../changeset/applyChangeSet.ts';
import { createEditorHandle } from '../hooks/editorHandle.ts';
import { createDocumentPublisher } from '../hooks/editorNotifications.ts';
import { createEditorState, editorReducer, type EditorCommand } from '../hooks/editorState.ts';
import { resumeSimulation, runSimulation, startSimulation } from '../simulation/simulate.ts';
import type { Workflow } from '../types/workflow.ts';
import { validateWorkflow } from '../validation/validateWorkflow.ts';
import { toReactFlowNodes } from './conversion.ts';
import { withNodeDefaults } from './nodeDefaults.ts';

const TYPES = ['start', 'action', 'human-task', 'receive-event', 'wait', 'end'];
const FIELDS = { missing: {}, null: { name: null, config: null }, filled: { name: '', config: {} } };

/** One node of every kind in a line, with `name` and `config` represented as `kind` says. */
function bare(kind: keyof typeof FIELDS, positioned = true): Workflow {
    return {
        id: 'w', name: 'W',
        nodes: TYPES.map((type, i) => ({ id: type, type, ...FIELDS[kind],
            ...(positioned ? { position: { x: i * 200, y: 0 } } : {}) })),
        edges: TYPES.slice(1).map((target, i) => ({ id: `e${i}`, source: TYPES[i], target, priority: 0, isDefault: false })),
    } as unknown as Workflow; // Deliberately outside the TypeScript model, inside the wire schema.
}

describe('missing node fields', () => {
    it('fills name and config only, keeping identity when there is nothing to fill', () => {
        const complete = bare('filled').nodes;
        expect(withNodeDefaults(complete)).toBe(complete);
        const positionless = bare('missing', false).nodes;
        const filled = withNodeDefaults([...positionless, complete[0]]);
        expect(filled.slice(0, -1)).toEqual(bare('filled', false).nodes);
        expect(filled.at(-1)).toBe(complete[0]);
        expect(filled.slice(0, -1).every(node => !('position' in node))).toBe(true);
        expect(positionless).toEqual(bare('missing', false).nodes);
    });

    it('gives every canvas node a name and config while retaining the authored definition', () => {
        for (const kind of ['missing', 'null'] as const) {
            const { nodes } = bare(kind);
            const canvas = toReactFlowNodes(nodes);
            expect(canvas.map(node => [node.data.name, node.data.config])).toEqual(TYPES.map(() => ['', {}]));
            canvas.forEach((node, i) => expect(node.data.definition).toBe(nodes[i]));
        }
    });

    it('mounts without an edit and keeps untouched nodes and the content revision as authored', () => {
        for (const kind of ['missing', 'null'] as const) {
            const authored = bare(kind);
            const state = createEditorState(authored);
            const emitted: Workflow[] = [];
            const publish = createDocumentPublisher();
            publish(state, document => emitted.push(document));
            expect(emitted).toEqual([]);
            expect(state.past).toEqual([]);
            expect(JSON.stringify(state.document)).toBe(JSON.stringify(authored));
            expect(state.contentRevision).toBe(computeContentRevision(authored));

            const edited = editorReducer(state, { type: 'nodeData', id: 'wait', data: { config: { duration: 'PT1M' } } });
            const expected = structuredClone(authored);
            Object.assign(expected.nodes[4], { config: { duration: 'PT1M' } });
            expect(JSON.stringify(edited.document.nodes[2])).toBe(JSON.stringify(authored.nodes[2]));
            expect(edited.document).toEqual(expected);
            const undone = editorReducer(edited, { type: 'undo' });
            expect(JSON.stringify(undone.document)).toBe(JSON.stringify(authored));
            expect(undone.contentRevision).toBe(state.contentRevision);
        }
    });

    it('replaces and applies change sets against the revision a host computed on its own document', () => {
        for (const kind of ['missing', 'null'] as const) {
            const authored = bare(kind);
            let state = createEditorState(bare('filled'));
            const handle = createEditorHandle({ state: () => state, readOnly: () => false, problems: () => [],
                dispatch: (command: EditorCommand) => { state = editorReducer(state, command); } });
            handle.replace(authored);
            expect(handle.getSnapshot().workflow).toEqual(authored);
            const changeSet = { id: 'cs', baseRevision: computeContentRevision(authored), author: 'agent:t' as const,
                summary: 'Configure', ops: [{ op: 'updateNode' as const, id: 'wait', patch: { config: { duration: 'PT1M' } } }] };
            expect(applyChangeSetChecked(authored, changeSet).ok).toBe(true);
            expect(handle.apply(changeSet)).toEqual({ status: 'applied' });
            expect(state.document.nodes[4].config).toEqual({ duration: 'PT1M' });
            expect(state.document.nodes[2]).toEqual(authored.nodes[2]);
        }
    });

    it('clones a nameless node without inventing a name', () => {
        const state = editorReducer(createEditorState(bare('missing')), { type: 'cloneNode', id: 'wait', newId: 'copy' });
        expect(state.document.nodes.at(-1)?.name).toBe(' (copy)');
    });

    it('simulates and validates exactly like empty configs', () => {
        const run = (workflow: Workflow) => {
            let state = runSimulation(workflow, startSimulation(workflow, {}));
            const blockedAt: string[] = [];
            while (state.status === 'blocked') {
                blockedAt.push(state.currentNodeId);
                state = runSimulation(workflow, resumeSimulation(workflow, state, {}));
            }
            return { blockedAt, status: state.status, visited: state.visitedNodeIds,
                names: state.history.map(entry => entry.nodeName) };
        };
        const expected = run(bare('filled'));
        expect(expected.status).toBe('completed');
        expect(expected.visited).toEqual(TYPES);
        for (const kind of ['missing', 'null'] as const) {
            expect(run(bare(kind))).toEqual(expected);
            expect(validateWorkflow(bare(kind))).toEqual(validateWorkflow(bare('filled')));
        }
    });
});
