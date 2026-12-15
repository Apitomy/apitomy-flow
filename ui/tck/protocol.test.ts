import { describe, expect, it } from 'vitest';
import { handleLine } from './adapter.ts';
import { BROWSER_CAPABILITIES } from './protocol.ts';
import { loadProfiles, validateMessage } from './schemaSupport.ts';

/** Protocol-level tests: describe, capability claims, and request rejection. */
describe('browser TCK adapter protocol', () => {
    it('describes the browser-simulation-v1 profile with exactly its required capabilities', () => {
        const response = handleLine(JSON.stringify({ protocolVersion: 1, requestId: 'd', operation: 'describe' }));
        expect(validateMessage('describeResponse', response)).toEqual([]);
        expect(response.profile).toBe('browser-simulation-v1');
        const profile = loadProfiles().profiles['browser-simulation-v1'].capabilities;
        const required = Object.keys(profile).filter(id => profile[id].status === 'required').sort();
        expect([...(response.capabilities as string[])].sort()).toEqual(required);
        expect(BROWSER_CAPABILITIES).not.toContain('runtime-recovery-v1');
        expect(response.capabilities).not.toContain('runtime-recovery-v1');
        expect(response.capabilities).not.toContain('runtime-wire-v1');
    });

    it('rejects malformed JSON with a protocol error and null requestId', () => {
        const response = handleLine('{nope');
        expect(validateMessage('protocolErrorResponse', response)).toEqual([]);
        expect(response.requestId).toBeNull();
        expect((response.protocolError as { code: string }).code).toBe('malformed-request');
    });

    it('rejects an unsupported protocol version', () => {
        const response = handleLine(JSON.stringify({ protocolVersion: 2, requestId: 'r', operation: 'describe' }));
        expect((response.protocolError as { code: string }).code).toBe('unsupported-protocol-version');
    });

    it('rejects unknown operations', () => {
        const response = handleLine(JSON.stringify({ protocolVersion: 1, requestId: 'r', operation: 'shell' }));
        expect((response.protocolError as { code: string }).code).toBe('unknown-operation');
    });

    it('rejects unknown and missing request fields', () => {
        const extra = handleLine(JSON.stringify({ protocolVersion: 1, requestId: 'r', operation: 'describe', x: 1 }));
        expect((extra.protocolError as { code: string }).code).toBe('invalid-request');
        const missing = handleLine(JSON.stringify({ protocolVersion: 1, requestId: 'r', operation: 'execute',
            caseId: 'a.b', program: [] }));
        expect((missing.protocolError as { code: string }).code).toBe('invalid-request');
    });

    it('reports an unknown command as an unsupportedCommand harness error', () => {
        const response = handleLine(JSON.stringify({ protocolVersion: 1, requestId: 'r', operation: 'execute',
            caseId: 'a.b', program: [{ id: 'x', op: 'shell', source: 'rm' }], host: {} }));
        expect(validateMessage('observationResponse', response)).toEqual([]);
        expect(response.observations).toEqual([{ commandId: 'x' }]);
        expect(response.harnessErrors).toEqual([expect.objectContaining({ kind: 'unsupportedCommand', commandId: 'x' })]);
    });

    it('refuses runtime-wire export and import requests', () => {
        for (const operation of ['export', 'import']) {
            const request: Record<string, unknown> = { protocolVersion: 1, requestId: 'r', operation, caseId: 'a.b',
                program: [{ id: 'e', op: 'expression', source: '1' }], host: {} };
            if (operation === 'import') Object.assign(request, { workflow: {}, instance: {} });
            const response = handleLine(JSON.stringify(request));
            expect(validateMessage('protocolErrorResponse', response)).toEqual([]);
            expect((response.protocolError as { code: string }).code).toBe('unsupported-operation');
        }
    });
});
