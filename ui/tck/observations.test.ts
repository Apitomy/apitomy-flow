import { describe, expect, it } from 'vitest';
import { type SimState } from '../src/simulation/simulate.ts';
import { normalizeSimulation, typedValue } from './observations.ts';

const blocked: SimState = {
    status: 'blocked',
    activeBranches: [{ branchId: 'b1', nodeId: 'a' }, { branchId: 'b2', nodeId: 'b' }],
    currentNodeId: '',
    parkedBranchIds: ['b1'],
    joinArrivals: { join: ['e1'] },
    context: { x: 1 },
    visitedNodeIds: ['start', 'a', 'b'],
    history: [
        { nodeId: 'start', nodeName: 'Start', enteredOn: 't', completedOn: 't', output: { x: 1 } },
        { nodeId: 'a', nodeName: 'A', edgeId: 'e1', enteredOn: 't', branchId: 'b1', input: { y: 2 }, title: 'T',
            body: 'B', assignees: ['alice'] },
    ],
    edgeEvaluations: {},
    blockedOn: { nodeId: 'a', kind: 'action' },
    transitions: 3,
};

describe('normalizeSimulation', () => {
    it('maps a SimState onto the checkpoint shape, normalizing blocked to waiting', () => {
        expect(normalizeSimulation(blocked)).toEqual({
            status: 'waiting',
            currentNodeId: '',
            context: { x: 1 },
            activeBranches: [{ branchId: 'b1', nodeId: 'a' }, { branchId: 'b2', nodeId: 'b' }],
            joinArrivals: { join: ['e1'] },
            failureReason: null,
            history: [
                { nodeId: 'start', branchId: null, edgeId: null, completed: true, output: { x: 1 } },
                { nodeId: 'a', branchId: 'b1', edgeId: 'e1', completed: false, output: null, input: { y: 2 },
                    title: 'T', body: 'B', assignees: ['alice'] },
            ],
        });
    });

    it('reports the simulation error message as the failure reason', () => {
        const failed: SimState = { ...blocked, status: 'failed', error: { message: 'boom', nodeId: 'a' } };
        expect(normalizeSimulation(failed)).toEqual(expect.objectContaining({ status: 'failed', failureReason: 'boom' }));
    });
});

describe('typedValue', () => {
    it('tags JSON and non-finite values and refuses values without a JSON form', () => {
        expect(typedValue({ a: [1, 'x', null, true] })).toEqual({ kind: 'json', value: { a: [1, 'x', null, true] } });
        expect(typedValue(-Infinity)).toEqual({ kind: 'nonFinite', value: '-Infinity' });
        expect(typedValue(undefined)).toBeUndefined();
        expect(typedValue({ a: NaN })).toBeUndefined();
        expect(typedValue(() => 1)).toBeUndefined();
    });
});
