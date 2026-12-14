import { describe, expect, it } from 'vitest';
import { executeRequest, type ExecuteRequest } from './adapter.ts';
import { type JsonObject } from './observations.ts';
import { classifyTextTemplate } from '../src/simulation/textTemplate.ts';
import { validateMessage } from './schemaSupport.ts';

/** Builds an execute request with the given commands and optional host. */
function request(program: JsonObject[], host: JsonObject = {}): ExecuteRequest {
    return { protocolVersion: 1, requestId: 'req', operation: 'execute', caseId: 'case.test', program, host };
}

/** Executes a program and asserts the response conforms to the observation schema. */
function execute(program: JsonObject[], host: JsonObject = {}): JsonObject {
    const response = executeRequest(request(program, host));
    expect(validateMessage('observationResponse', response)).toEqual([]);
    return response;
}

function observation(response: JsonObject, index: number): JsonObject {
    return (response.observations as JsonObject[])[index];
}

const linear: JsonObject = {
    id: 'wf', name: 'wf',
    nodes: [
        { id: 'start', type: 'start', name: 'Start', config: {}, position: { x: 0, y: 0 } },
        { id: 'work', type: 'action', name: 'Work', config: { actionType: 'demo' }, position: { x: 1, y: 0 } },
        { id: 'end', type: 'end', name: 'End', config: {}, position: { x: 2, y: 0 } },
    ],
    edges: [
        { id: 'e1', source: 'start', target: 'work', priority: 0, isDefault: false },
        { id: 'e2', source: 'work', target: 'end', priority: 0, isDefault: false },
    ],
};

const eventWorkflow: JsonObject = {
    id: 'wf', name: 'wf',
    nodes: [
        { id: 'start', type: 'start', name: 'Start', config: {} },
        { id: 'recv', type: 'receive-event', name: 'Recv', config: { eventType: 'x',
            outputs: [{ contextKey: 'got', expression: 'event.value' }] } },
        { id: 'end', type: 'end', name: 'End', config: {} },
    ],
    edges: [
        { id: 'e1', source: 'start', target: 'recv', priority: 0, isDefault: false },
        { id: 'e2', source: 'recv', target: 'end', priority: 0, isDefault: false },
    ],
};

describe('browser TCK adapter: expressions and templates', () => {
    it('evaluates expressions with the browser evaluator', () => {
        const response = execute([{ id: 'e', op: 'expression', source: 'context.amount + 2', context: { amount: '40' } }]);
        expect(observation(response, 0)).toEqual({ commandId: 'e', classification: 'supported',
            value: { kind: 'json', value: 42 }, condition: false });
        expect(response.harnessErrors).toBeUndefined();
    });

    it('tags non-finite results before JSON serialization', () => {
        const response = execute([{ id: 'e', op: 'expression', source: '1 / 0' }]);
        expect(observation(response, 0).value).toEqual({ kind: 'nonFinite', value: 'Infinity' });
        const nan = execute([{ id: 'e', op: 'expression', source: '0 / 0' }]);
        expect(observation(nan, 0).value).toEqual({ kind: 'nonFinite', value: 'NaN' });
    });

    it('reports evaluation failures as expression errors', () => {
        const response = execute([{ id: 'e', op: 'expression', source: 'context.a +' }]);
        const observed = observation(response, 0);
        expect(observed.classification).toBe('invalid');
        expect(observed.error).toEqual(expect.objectContaining({ category: 'expression', expression: 'context.a +' }));
        expect(observed.value).toBeUndefined();
    });

    it('parses and renders templates', () => {
        const response = execute([{ id: 't', op: 'template', source: 'Hi ${context.name}!', context: { name: 'Ann' } }]);
        expect(observation(response, 0)).toEqual({ commandId: 't', classification: 'supported',
            segments: [{ kind: 'literal', text: 'Hi ' }, { kind: 'expression', text: 'context.name' },
                { kind: 'literal', text: '!' }], text: 'Hi Ann!' });
    });

    it('reports template syntax errors', () => {
        const source = 'Hi ${context.name';
        expect(classifyTextTemplate(source)).toBe('invalid');
        const response = execute([{ id: 't', op: 'template', source }]);
        expect(observation(response, 0)).toEqual({ commandId: 't', classification: classifyTextTemplate(source),
            text: null,
            error: expect.objectContaining({ category: 'template-syntax' }) });
    });
});

describe('browser TCK adapter: definitions and documents', () => {
    it('reports validation problems with explicit null identities', () => {
        const response = execute([{ id: 'v', op: 'validate', workflow: { id: 'wf', name: 'wf', nodes: [], edges: [] } }]);
        const problems = observation(response, 0).problems as JsonObject[];
        expect(problems.length).toBeGreaterThan(0);
        for (const problem of problems) {
            expect(problem).toHaveProperty('nodeId');
            expect(problem).toHaveProperty('edgeId');
            expect(problem.field).toBeNull();
        }
    });

    it('round-trips definitions through workflow IO and rejects unreadable definitions', () => {
        const response = execute([{ id: 'r', op: 'definitionRoundTrip', workflow: linear },
            { id: 'bad', op: 'definitionRoundTrip', workflow: { nodes: 3 } }]);
        expect(observation(response, 0).document).toEqual(linear);
        expect(observation(response, 1).error).toEqual(expect.objectContaining({ category: 'definition' }));
    });

    it('reports topology from the parallel region analysis', () => {
        const forked: JsonObject = {
            id: 'wf', name: 'wf',
            nodes: ['start', 'a', 'b', 'join', 'end'].map(id => ({ id, type: id === 'start' || id === 'end' ? id
                : id === 'join' ? 'wait' : 'action', name: id, config: id === 'join' ? { duration: 'PT1S' } : {} })),
            edges: [
                { id: 'sa', source: 'start', target: 'a', priority: 0, isDefault: false },
                { id: 'sb', source: 'start', target: 'b', priority: 1, isDefault: false },
                { id: 'aj', source: 'a', target: 'join', priority: 0, isDefault: false },
                { id: 'bj', source: 'b', target: 'join', priority: 0, isDefault: false },
                { id: 'je', source: 'join', target: 'end', priority: 0, isDefault: false },
            ],
        };
        const response = execute([{ id: 'p', op: 'topology', workflow: forked }]);
        expect(observation(response, 0).topology).toEqual({ forks: [{ nodeId: 'start', joinNodeId: 'join' }],
            joins: ['join'], joinArrivals: { join: ['aj', 'bj'] }, problems: [] });
    });

    it('computes revisions and applies change sets', () => {
        const revision = observation(execute([{ id: 'r', op: 'revision', document: linear }]), 0).revision as string;
        expect(revision).toMatch(/^sha256:[0-9a-f]{64}$/);
        const applied = execute([{ id: 'c', op: 'applyChanges', document: linear, changeSet: { id: 'cs',
            baseRevision: revision, author: 'host', summary: 's', ops: [{ op: 'metadata', patch: { name: 'renamed' } }] } }]);
        expect((observation(applied, 0).document as JsonObject).name).toBe('renamed');
        const rejected = execute([{ id: 'c', op: 'applyChanges', document: linear, changeSet: { id: 'cs',
            author: 'host', summary: 's', ops: [{ op: 'removeNode', id: 'missing' }] } }]);
        expect(observation(rejected, 0).error).toEqual(expect.objectContaining({ category: 'change-set',
            code: 'target-missing', field: 'ops/0' }));
        expect(observation(rejected, 0).document).toEqual(linear);
    });
});

describe('browser TCK adapter: simulation', () => {
    it('start runs to the first parked node and normalizes blocked to waiting', () => {
        const state = observation(execute([{ id: 's', op: 'start', workflow: linear, context: { a: 1 } }]), 0)
            .state as JsonObject;
        expect(state.status).toBe('waiting');
        expect(state.currentNodeId).toBe('work');
        expect(state.activeBranches).toEqual([{ branchId: 'root', nodeId: 'work' }]);
        expect(state.failureReason).toBeNull();
        expect((state.history as JsonObject[]).map(visit => visit.nodeId)).toEqual(['start', 'work']);
    });

    it('step mode exposes the raw start then explicit steps and runs', () => {
        const response = execute([
            { id: 's', op: 'start', workflow: linear, executionMode: 'step' },
            { id: 'one', op: 'step' },
            { id: 'run', op: 'run' },
        ]);
        expect((observation(response, 0).state as JsonObject).status).toBe('running');
        expect((observation(response, 0).state as JsonObject).currentNodeId).toBe('start');
        expect((observation(response, 1).state as JsonObject).currentNodeId).toBe('work');
        expect((observation(response, 2).state as JsonObject).status).toBe('waiting');
    });

    it('step untilSettled keeps stepping while running and accepts parkActions', () => {
        const response = execute([
            { id: 's', op: 'start', workflow: linear, executionMode: 'step', parkActions: true },
            { id: 'settle', op: 'step', untilSettled: true },
        ]);
        expect(response.harnessErrors).toBeUndefined();
        const state = observation(response, 1).state as JsonObject;
        expect(state.status).toBe('waiting');
        expect((state.history as JsonObject[]).map(visit => visit.nodeId)).toEqual(['start', 'work']);
    });

    it('complete delivers a completed mock and runs to the end in run mode', () => {
        const response = execute([
            { id: 's', op: 'start', workflow: linear },
            { id: 'c', op: 'complete', nodeId: 'work', result: { status: 'completed', output: { done: true } } },
        ]);
        const state = observation(response, 1).state as JsonObject;
        expect(state.status).toBe('completed');
        expect(state.context).toEqual({ done: true });
        expect(response.harnessErrors).toBeUndefined();
    });

    it('complete in step mode only resumes the parked branch', () => {
        const response = execute([
            { id: 's', op: 'start', workflow: linear, executionMode: 'step' },
            { id: 'r', op: 'run' },
            { id: 'c', op: 'complete', result: { status: 'completed', output: { done: true } } },
        ]);
        const state = observation(response, 2).state as JsonObject;
        expect(state.status).toBe('running');
        expect(state.currentNodeId).toBe('work');
    });

    it('maps complete output to receive-event mapping input', () => {
        const response = execute([
            { id: 's', op: 'start', workflow: eventWorkflow },
            { id: 'c', op: 'complete', result: { status: 'completed', output: { value: 7 } } },
        ]);
        expect((observation(response, 1).state as JsonObject).context).toEqual({ got: 7 });
    });

    it('rejects pending, failed and error-carrying results instead of dropping them', () => {
        for (const result of [{ status: 'pending' }, { status: 'failed' }, { status: 'completed', error: 'x' }]) {
            const response = execute([{ id: 's', op: 'start', workflow: linear }, { id: 'c', op: 'complete', result }]);
            expect(observation(response, 1).state).toBeUndefined();
            expect(response.harnessErrors).toEqual([expect.objectContaining({ kind: 'unsupportedCommand',
                commandId: 'c' })]);
        }
    });

    it('rejects runtime-only commands and scripted hosts', () => {
        const response = execute([{ id: 's', op: 'start', workflow: linear }, { id: 'x', op: 'cancel' },
            { id: 'k', op: 'eventKey', nodeId: 'work', event: {} }]);
        expect((response.harnessErrors as JsonObject[]).map(error => error.commandId)).toEqual(['x', 'k']);
        const hosted = execute([{ id: 'e', op: 'expression', source: '1' }],
            { executors: { demo: { responses: [] } } });
        expect(hosted.harnessErrors).toEqual([expect.objectContaining({ kind: 'unsupportedCommand' })]);
    });

    it('ignores start.instanceId and reports no instance identity', () => {
        const response = execute([{ id: 's', op: 'start', workflow: linear, instanceId: 'inst-1' }]);
        expect(response.harnessErrors).toBeUndefined();
        const state = observation(response, 0).state as JsonObject;
        expect(state.status).toBe('waiting');
        expect(state).not.toHaveProperty('instanceId');
    });

    it('round-trips SimState through JSON in the same engine', () => {
        const response = execute([{ id: 's', op: 'start', workflow: linear }, { id: 'rt', op: 'roundTrip' },
            { id: 'c', op: 'complete', result: { status: 'completed' } }]);
        expect(observation(response, 1).state).toEqual(observation(response, 0).state);
        expect((observation(response, 2).state as JsonObject).status).toBe('completed');
    });

    it('requires a started simulation for simulation commands', () => {
        const response = execute([{ id: 'x', op: 'step' }]);
        expect(response.harnessErrors).toEqual([expect.objectContaining({ kind: 'adapterFailure', commandId: 'x' })]);
    });
});
