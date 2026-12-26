import { StrictMode, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { WorkflowEditor, WorkflowViewer, WorkflowDiffViewer,
    type Workflow, type EditorSpi, type ActionTypeDescriptor, type ValidationProblem,
    type WorkflowEditorHandle, type ChangeSet, type FlowContext, type ContextAction } from '../src/index.ts';
import { workflow, bareWorkflow, configuredWorkflow, importedWorkflow, malformedWorkflow, nonFiniteWorkflow, instance } from './fixtures.ts';
import '@patternfly/patternfly/patternfly.css';
import '@xyflow/react/dist/style.css';
import './host.css';

const params = new URLSearchParams(location.search);
// `?bare=missing` or `?bare=null` supplies nodes without config or name.
const bare = params.get('bare') as 'missing' | 'null' | null;

function EditorHost({ id }: { id: string }) {
    const [document, setDocument] = useState(() => bare ? bareWorkflow(bare, !params.has('positionless'))
        : params.has('malformed') ? malformedWorkflow() : params.has('nonfinite') ? nonFiniteWorkflow()
        : params.has('configured') ? configuredWorkflow() : workflow(!params.has('positionless')));
    // `?features=import,simulate` lists features to switch off.
    const [disabledFeatures, setDisabledFeatures] = useState(() => (params.get('features') ?? '').split(',').filter(Boolean));
    const [changes, setChanges] = useState<Workflow[]>([]);
    const [mount, setMount] = useState(0);
    const [provider, setProvider] = useState(0);
    const [validationCount, setValidationCount] = useState(0);
    const [catalog, setCatalog] = useState<ActionTypeDescriptor[]>(() => [{ value: 'http', label: 'HTTP' },
        ...(params.has('configured') ? [CONFIGURED_ACTION] : [])]);
    const [openRequests, setOpenRequests] = useState<Parameters<NonNullable<EditorSpi['openActionType']>>[0][]>([]);
    const [pending] = useState(() => ({
        actions: [] as { generation: number; resolve: (value: ActionTypeDescriptor[]) => void; reject: () => void }[],
        validations: [] as { workflow: Workflow; resolve: (value: ValidationProblem[]) => void; reject: () => void }[],
    }));
    const asyncSpi = useMemo<EditorSpi | undefined>(() => params.has('async') ? {
        actionTypes: () => new Promise((resolve, reject) => {
            pending.actions.push({ generation: provider, resolve, reject: () => reject(new Error('Host unavailable')) });
        }),
        validate: workflow => new Promise((resolve, reject) => {
            pending.validations.push({ workflow: structuredClone(workflow), resolve,
                reject: () => reject(new Error('Host unavailable')) });
            setValidationCount(pending.validations.length);
        }),
    } : undefined, [pending, provider]);
    const [contextLog, setContextLog] = useState<unknown[]>([]);
    const contextActions = useMemo(() => (params.has('context') ? (context: FlowContext): ContextAction[] => {
        if (params.has('contextThrow')) throw new Error('Host context actions failed');
        if (params.has('contextEmpty')) return [];
        const record = (id: string) => (chosen: FlowContext) => setContextLog(previous => [...previous, {
            id, target: chosen.target, contentRevision: chosen.contentRevision, selection: chosen.selection,
            readOnly: chosen.readOnly, problems: chosen.problems.length, nodes: chosen.workflow.nodes.length,
            screenPosition: chosen.screenPosition,
        }]);
        return [
            { id: 'ask', label: `Ask AI about ${context.target.kind}`, onSelect: record('ask') },
            { id: 'later', label: 'Not available', disabled: true, onSelect: record('later') },
        ];
    } : undefined), []);
    const spi = useMemo<EditorSpi | undefined>(() => (asyncSpi || contextActions || params.has('catalog') || params.has('badValidator')
        ? {
            ...asyncSpi,
            ...(contextActions ? { contextActions } : {}),
            ...(params.has('badValidator') ? { validate: () => null as never } : {}),
            ...(params.has('catalog') ? {
                actionTypes: catalog,
                assigneeSuggestions: ASSIGNEES,
                ...(params.has('noOpen') ? {} : {
                    openActionType: (request) => setOpenRequests(previous => [...previous, request]),
                }),
            } : {}),
        } : undefined), [asyncSpi, contextActions, catalog]);
    const editorRef = useRef<WorkflowEditorHandle>(null);
    const [handleResults, setHandleResults] = useState<string[]>([]);
    const [resolutions, setResolutions] = useState<string[]>([]);
    const insertWait = (id: string): ChangeSet => ({ id, author: 'agent:demo', summary: 'Add a wait before End',
        baseRevision: editorRef.current!.getSnapshot().contentRevision, ops: [
            { op: 'removeEdge', id: 'he' },
            { op: 'addNode', node: { id: 'w', type: 'wait', name: 'Wait', config: { duration: 'PT1M' } } },
            { op: 'addEdge', edge: { id: 'hw', source: 'h', target: 'w', priority: 0, isDefault: false } },
            { op: 'addEdge', edge: { id: 'we', source: 'w', target: 'e', priority: 0, isDefault: false } },
        ] });
    const record = (result: unknown) => setHandleResults(previous => [...previous, JSON.stringify(result)]);
    return <section data-testid={id}>
        <nav aria-label={`${id} host controls`}>
            <button onClick={() => setDocument(importedWorkflow())}>Replace props</button>
            <button onClick={() => setMount(value => value + 1)}>Remount</button>
            <button onClick={() => setProvider(value => value + 1)}>Replace provider</button>
            <button onClick={() => pending.actions.filter(item => item.generation === provider).forEach(item => item.resolve([
                { value: 'noop', label: 'Current action', description: 'Current provider description' },
            ]))}>Resolve current actions</button>
            <button onClick={() => pending.actions.filter(item => item.generation === provider).forEach(item => item.resolve(
                Array.from({ length: Number(params.get('actionCount') ?? 9) }, (_, index) => ({
                    value: `action.${index}`, label: `Action ${index}`,
                    description: index === 0 ? 'Send a notification' : `Description ${index}`,
                })),
            ))}>Resolve action catalog</button>
            <button onClick={() => pending.actions.filter(item => item.generation !== provider).forEach(item => item.resolve([
                { value: 'noop', label: 'Stale action', description: 'Stale provider description' },
            ]))}>Resolve stale actions</button>
            <button onClick={() => pending.actions.forEach(item => item.reject())}>Reject actions</button>
            <button onClick={() => pending.validations.at(-1)?.resolve([
                { severity: 'warning', code: 'HOST', message: 'Current host warning', nodeId: 'a' },
            ])}>Resolve validation</button>
            <button onClick={() => pending.validations.slice(0, -1).forEach(item => item.resolve([
                { severity: 'error', code: 'STALE', message: 'Stale host warning', nodeId: 'a' },
            ]))}>Resolve stale validation</button>
            <button onClick={() => pending.validations.at(-1)?.reject()}>Reject validation</button>
            {params.has('catalog') && <button onClick={() => setCatalog(previous => [...previous, { value: 'noop', label: 'No-op' }])}>
                Add noop to catalog</button>}
            {params.has('features') && <button onClick={() => setDisabledFeatures(previous => [...previous, 'simulate'])}>
                Turn off simulate</button>}
            {params.has('replace') && <button onClick={() => editorRef.current!.replace(
                bareWorkflow(params.get('replace') as 'missing' | 'null'))}>Replace through handle</button>}
            {params.has('ai') && <>
                <button onClick={() => record(editorRef.current!.propose(insertWait('cs-1')))}>Propose change</button>
                <button onClick={() => record(editorRef.current!.propose({ ...insertWait('cs-5'),
                    ops: [{ op: 'renameNode', id: 'a', newId: 'renamed' }] }))}>Propose rename</button>
                <button onClick={() => record(editorRef.current!.apply(insertWait('cs-2')))}>Apply change</button>
                <button onClick={() => record(editorRef.current!.propose({ ...insertWait('cs-3'), baseRevision: 'sha256:old' }))}>
                    Propose stale change</button>
                <button onClick={() => record(editorRef.current!.apply({ ...insertWait('cs-4'), ops: [
                    { op: 'updateNode', id: 'h', patch: { config: { timeout: { duration: 'PT1H' } } } }] }))}>
                    Apply malformed change</button>
                <button onClick={() => { const broken = workflow(); editorRef.current!.replace({ ...broken,
                    nodes: [...broken.nodes, null as never] }); }}>Replace with malformed nodes</button>
                <button onClick={() => editorRef.current!.withdraw('cs-1')}>Withdraw change</button>
            </>}
        </nav>
        <div className="surface"><WorkflowEditor key={mount} workflow={document} spi={spi} ref={editorRef} readOnly={params.has('readonly')} propertiesDisplay={params.has('dialog') ? 'dialog' : 'panel'}
            features={params.has('features') ? Object.fromEntries(disabledFeatures.map(name => [name, false])) : undefined}
            onProposalResolved={(id, outcome) => setResolutions(previous => [...previous, `${id}:${outcome}`])} onChange={next => {
            setChanges(previous => [...previous, structuredClone(next)]);
            if (params.has('echo')) setDocument(next);
            if (params.has('mutate')) next.nodes.length = 0;
        }} /></div>
        <output data-testid="changes">{JSON.stringify(changes)}</output>
        <output data-testid="validation-count">{validationCount}</output>
        <output data-testid="validation-documents">{JSON.stringify(pending.validations.map(item => item.workflow))}</output>
        <output data-testid="handle-results">{JSON.stringify(handleResults)}</output>
        <output data-testid="proposal-resolutions">{JSON.stringify(resolutions)}</output>
        <output data-testid="context-log">{JSON.stringify(contextLog)}</output>
        <output data-testid="open-requests">{JSON.stringify(openRequests)}</output>
    </section>;
}

const CONFIGURED_ACTION: ActionTypeDescriptor = { value: 'noop', label: 'No-op',
    inputs: [{ name: 'first', type: 'string' }], outputs: [{ name: 'result', type: 'string' }] };
const ASSIGNEES = [{ value: 'alice', label: 'Alice' }];

function Viewers() {
    const [updated, setUpdated] = useState(false);
    const base = useMemo(() => {
        if (bare) return bareWorkflow(bare, false);
        if (params.has('malformed')) return malformedWorkflow();
        if (params.has('nonfinite')) return nonFiniteWorkflow();
        const definition = workflow(false);
        definition.edges.push({ id: 'loop', source: 'h', target: 'a', condition: 'context.retry',
            priority: 1, isDefault: false });
        return definition;
    }, []);
    const compare = useMemo(() => {
        const next = structuredClone(base);
        // The two sides represent the same absence differently.
        if (bare) next.nodes.forEach(node => Object.assign(node, { name: '', config: {} }));
        if (updated) next.nodes[1].name = 'Updated action';
        return next;
    }, [base, updated]);
    return <>
        <button onClick={() => setUpdated(value => !value)}>Update viewers</button>
        <div className="surface" data-testid="viewer"><WorkflowViewer workflow={bare ? base : compare} instance={instance(updated)} /></div>
        <div className="surface" data-testid="diff"><WorkflowDiffViewer baseWorkflow={base} compareWorkflow={compare} /></div>
    </>;
}

createRoot(document.getElementById('root')!).render(<StrictMode>
    <label>Host text <input aria-label="Host text" /></label>
    <div contentEditable suppressContentEditableWarning role="textbox" aria-label="Host rich text">Host rich text</div>
    {params.has('viewers') ? <Viewers /> : <><EditorHost id="one" />{params.has('two') && <EditorHost id="two" />}</>}
</StrictMode>);
