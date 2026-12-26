import { Children, isValidElement, type ReactElement, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { Position, ReactFlowProvider, type EdgeProps, type NodeProps } from '@xyflow/react';
import type { Workflow, WorkflowNode } from '../types/workflow.ts';
import { toReactFlowEdges, toReactFlowNodes } from '../utils/conversion.ts';
import { getNodeDefinition } from '../utils/nodeDefinition.ts';
import { nodeInputRows } from '../utils/nodeInputs.ts';
import { diffWorkflows, resolveWorkflowLabel } from '../diff/workflowDiff.ts';
import { analyzeParallelRegions } from '../simulation/parallelRegions.ts';
import { ConditionalEdge } from './edges/ConditionalEdge.tsx';
import { HumanTaskNode } from './nodes/HumanTaskNode.tsx';
import { ReceiveEventNode } from './nodes/ReceiveEventNode.tsx';
import { PropertiesPanel } from './panels/PropertiesPanel.tsx';
import { AssigneesEditor } from './panels/AssigneesEditor.tsx';
import { DefaultValueEditor, OptionsEditor } from './panels/HumanTaskOutputFields.tsx';
import { WorkflowDiffViewer } from './WorkflowDiffViewer.tsx';

// PatternFly's CommonJS CSS requires cannot run in the project's Node-only Vitest environment.
vi.mock('@patternfly/react-core', () => ({}));
vi.mock('@patternfly/react-icons', () => ({ UserIcon: () => null, EnvelopeIcon: () => null, OutlinedClockIcon: () => null }));
// Edge labels render into a portal that needs a mounted canvas.
vi.mock('@xyflow/react', async importActual => ({ ...await importActual<object>(),
    EdgeLabelRenderer: ({ children }: { children: ReactNode }) => children }));

const BAD = { bad: 1 };
const BAD_TEXT = '{&quot;bad&quot;:1}';
const node = (type: string, config: unknown, name: unknown = 'N') =>
    ({ id: 'n', type, name, config, position: { x: 0, y: 0 } }) as unknown as WorkflowNode;
const ignore = () => {};
const panelProps = (value: WorkflowNode, onNodeChange: (id: string, data: { config?: unknown }) => void = ignore) =>
    ({ selectedNode: toReactFlowNodes([value])[0], onNodeChange, onNodeIdChange: ignore, onEdgeChange: ignore });

/** Collects the elements a hook-free component returns, without rendering nested components. */
function elements(tree: ReactNode): ReactElement<Record<string, unknown>>[] {
    return Children.toArray(tree).flatMap(child => isValidElement<Record<string, unknown>>(child)
        ? [child, ...elements(child.props.children as ReactNode)] : []);
}
const byTitle = (tree: ReactNode, title: string) => elements(tree).filter(element => element.props.title === title);
const click = (element: ReactElement<Record<string, unknown>>) => (element.props.onClick as () => void)();
const type = (element: ReactElement<Record<string, unknown>>, value: string) =>
    (element.props.onChange as (event: unknown) => void)({ target: { value } });

const LISTS: [string, string][] = [['start', 'inputs'], ['action', 'outputs'], ['human-task', 'outputs'],
    ['human-task', 'assignees'], ['receive-event', 'match'], ['receive-event', 'outputs']];

describe('malformed values in the properties panel', () => {
    it.each([...LISTS, ['receive-event', 'correlationKey'], ['action', 'inputs'], ['human-task', 'inputs']])(
        'shows a wrongly shaped %s %s instead of its editor', (kind, key) => {
            const wrong = ['inputs', 'correlationKey'].includes(key) && kind !== 'start' ? [BAD] : BAD;
            const markup = renderToStaticMarkup(<PropertiesPanel {...panelProps(node(kind, { [key]: wrong }))} />);
            expect(markup).toContain('Malformed value');
            expect(markup).toContain(BAD_TEXT);
        });

    it.each(LISTS)('shows malformed entries of %s %s in place', (kind, key) => {
        const markup = renderToStaticMarkup(<PropertiesPanel {...panelProps(node(kind, { [key]: [null, ['odd']] }))} />);
        expect(markup.split('Malformed value')).toHaveLength(3);
        expect(markup).toContain('[&quot;odd&quot;]');
    });

    it.each([['human-task', ['title', 'description', 'body', 'timeout']], ['wait', ['duration']],
        ['receive-event', ['eventType', 'timeout', 'lookback']]] as const)('shows %s text fields as JSON', (kind, keys) => {
        for (const key of keys) {
            expect(renderToStaticMarkup(<PropertiesPanel {...panelProps(node(kind, { [key]: BAD }))} />)).toContain(BAD_TEXT);
        }
    });

    it('shows malformed names, entry fields, edges and whole configs', () => {
        const markup = (value: WorkflowNode) => renderToStaticMarkup(<PropertiesPanel {...panelProps(value)} />);
        expect(markup(node('end', {}, BAD))).toContain(BAD_TEXT);
        expect(markup(node('action', { outputs: [{ name: BAD, contextKey: BAD }] }))).not.toContain('[object Object]');
        expect(markup(node('receive-event', 'abc'))).toContain('value="abc"');
        const [edge] = toReactFlowEdges([{ id: 'e', source: 'a', target: 'b', label: BAD, condition: BAD } as never]);
        expect(renderToStaticMarkup(<PropertiesPanel selectedEdge={edge} onNodeChange={ignore} onNodeIdChange={ignore}
            onEdgeChange={ignore} />).split(BAD_TEXT)).toHaveLength(3);
        expect(renderToStaticMarkup(<OptionsEditor options={[null, { label: BAD }] as never} onChange={ignore} />))
            .toContain(BAD_TEXT);
    });

    it('keeps malformed neighbours when an entry is edited, added or removed', () => {
        const good = { contextKey: 'k', 'x-host': 1 };
        const onNodeChange = vi.fn();
        const tree = PropertiesPanel(panelProps(node('receive-event', { outputs: [null, good, 'odd'] }), onNodeChange));
        const outputs = () => (onNodeChange.mock.lastCall![1] as { config: { outputs: unknown } }).config.outputs;
        type(elements(tree).find(element => element.props.value === 'k')!, 'renamed');
        expect(outputs()).toEqual([null, { ...good, contextKey: 'renamed' }, 'odd']);
        click(byTitle(tree, 'Remove output')[0]);
        expect(outputs()).toEqual([null, 'odd']);
        click(elements(tree).filter(element => element.props.className === 'properties-panel__match-add').at(-1)!);
        expect(outputs()).toEqual([null, good, 'odd', { contextKey: '', expression: '' }]);
    });

    it('keeps a number that is too large for JSON out of the document', () => {
        const onChange = vi.fn();
        const field = (declared: 'object' | 'number') => elements(DefaultValueEditor({ output: { type: declared }, onChange }))[0];
        type(field('object'), '{"a":1e999}');
        expect(onChange).toHaveBeenLastCalledWith('{"a":1e999}');
        type(field('object'), '{"a":1e99}');
        expect(onChange).toHaveBeenLastCalledWith({ a: 1e99 });
        type(field('number'), '7');
        type(field('number'), '1e999');
        expect(onChange).toHaveBeenLastCalledWith(7);
        type(field('number'), '');
        expect(onChange).toHaveBeenLastCalledWith(undefined);

        const onEdgeChange = vi.fn();
        const [edge] = toReactFlowEdges([{ id: 'e', source: 'a', target: 'b', priority: 3, isDefault: false }]);
        const priority = elements(PropertiesPanel({ selectedEdge: edge, onNodeChange: ignore, onNodeIdChange: ignore,
            onEdgeChange })).find(element => element.props.type === 'number')!;
        type(priority, '9'.repeat(400));
        expect(onEdgeChange).not.toHaveBeenCalled();
        type(priority, '4');
        expect(onEdgeChange).toHaveBeenLastCalledWith('e', { priority: 4 });
        type(priority, '');
        expect(onEdgeChange).toHaveBeenLastCalledWith('e', { priority: 0 });
    });

    it('offers the assignees editor malformed entries, so they are not dropped by an edit', () => {
        const entries = [null, "'alice'", 4];
        const tree = PropertiesPanel(panelProps(node('human-task', { assignees: entries })));
        expect(elements(tree).find(element => element.type === AssigneesEditor)!.props.entries).toEqual(entries);
    });
});

describe('malformed values on the canvas and in the viewers', () => {
    it('shows edge labels and conditions as JSON', () => {
        for (const extra of [{ label: BAD }, { condition: BAD }]) {
            const [{ data }] = toReactFlowEdges([{ id: 'e', source: 'a', target: 'b', ...extra } as never]);
            const props = { id: 'e', source: 'a', target: 'b', sourceX: 0, sourceY: 0, targetX: 9, targetY: 0,
                sourcePosition: Position.Right, targetPosition: Position.Left, data } as unknown as EdgeProps;
            expect(renderToStaticMarkup(<ReactFlowProvider><ConditionalEdge {...props} /></ReactFlowProvider>)).toContain(BAD_TEXT);
        }
    });

    it('shows node names and timeouts as JSON without changing the definition', () => {
        const authored = node('human-task', { timeout: BAD }, BAD);
        const [{ data }] = toReactFlowNodes([authored]);
        expect(data.definition).toBe(authored);
        const markup = renderToStaticMarkup(<ReactFlowProvider>
            <HumanTaskNode {...{ id: 'n', data, selected: false } as unknown as NodeProps} /></ReactFlowProvider>);
        expect(markup.split(BAD_TEXT)).toHaveLength(4); // the name, the timeout and its tooltip
    });

    it.each([undefined, null, '', 0])('draws blocking nodes whose id is %s', id => {
        for (const [kind, Component] of [['human-task', HumanTaskNode], ['receive-event', ReceiveEventNode]] as const) {
            const [{ data }] = toReactFlowNodes([{ ...node(kind, { timeout: 'PT1H' }), id } as unknown as WorkflowNode]);
            const props = { id, data, selected: false } as unknown as NodeProps;
            expect(renderToStaticMarkup(<ReactFlowProvider><Component {...props} /></ReactFlowProvider>)).toContain('PT1H');
        }
    });

    it('describes malformed definitions with text only', () => {
        const entry = { name: BAD, label: BAD, type: BAD, description: BAD, contextKey: BAD, expression: BAD };
        for (const [kind, key] of LISTS) {
            for (const value of [BAD, 'x', [null, 'x', entry]]) {
                const definition = getNodeDefinition(node(kind, { [key]: value, lookback: BAD, actionType: BAD }));
                for (const field of definition.sections.flatMap(section => section.fields)) {
                    expect([field.label, field.value ?? '', field.badge ?? ''].map(text => typeof text))
                        .toEqual(['string', 'string', 'string']);
                }
            }
        }
        expect(getNodeDefinition(node('wait', 'abc')).sections).toEqual(
            [{ label: 'Config', fields: [{ label: 'config', value: 'abc' }] }]);
        expect(nodeInputRows(node('start', { inputs: [null, { name: BAD }] }), null))
            .toEqual([{ name: '{"bad":1}', typeLabel: 'string?', hasValue: false }]);
    });

    const workflow = (extra: object = {}) => ({ id: 'w', name: 'W', nodes: [node('start', {}, BAD)],
        edges: [{ id: 'e', source: 'n', target: 'n', label: BAD, condition: BAD }], ...extra }) as unknown as Workflow;

    it('diffs malformed values by content', () => {
        expect(diffWorkflows(workflow(), structuredClone(workflow())).summary).toMatchObject(
            { nodes: { unchanged: 1 }, edges: { unchanged: 1 } });
        expect(resolveWorkflowLabel(workflow({ name: BAD, version: BAD }))).toBe('{"bad":1} (v{"bad":1})');
    });

    it.each([{ nodes: [null] }, { nodes: BAD }, { edges: [null] }, { edges: 'x' }, { name: BAD }, { version: Infinity }])(
        'renders the diff viewer for %j', extra => {
            const markup = renderToStaticMarkup(<WorkflowDiffViewer baseWorkflow={workflow()} compareWorkflow={workflow(extra)} />);
            expect(markup).toContain('workflow-diff-viewer__canvas');
        });

    it('treats a malformed condition as a condition when looking for forks', () => {
        const edges = ['x', 'y'].map(target => ({ id: target, source: 'n', target, condition: BAD }));
        expect(analyzeParallelRegions(workflow({ edges })).isFork('n')).toBe(false);
    });
});
