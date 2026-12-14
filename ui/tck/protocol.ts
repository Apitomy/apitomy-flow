import { execFileSync } from 'node:child_process';
import { createInterface } from 'node:readline';
import { type JsonObject } from './observations.ts';

/**
 * JSON Lines protocol handling for the browser-simulation TCK adapter: one request per input line, exactly
 * one response line per request. Expected simulator failures are observations; only malformed, unknown or
 * profile-incompatible requests yield protocol errors.
 */

/** Profile declared by this adapter. */
export const BROWSER_PROFILE = 'browser-simulation-v1';

/** Capabilities whose status is `required` for `browser-simulation-v1` in profiles.json. */
export const BROWSER_CAPABILITIES: readonly string[] = ['definition-v1', 'expression-common-v1',
    'expression-subset-v1', 'template-v1', 'validation-v1', 'routing-pending-v1', 'parallel-v1',
    'simulation-step-v1', 'document-tools-v1'];

const RUN_FIELDS = ['protocolVersion', 'requestId', 'operation', 'caseId', 'program', 'host'];
const FIELDS: Record<string, string[]> = {
    describe: ['protocolVersion', 'requestId', 'operation'],
    execute: RUN_FIELDS,
    export: RUN_FIELDS,
    import: [...RUN_FIELDS, 'workflow', 'instance'],
};

/** Executes a validated `execute` request and returns its observation response. */
export type ExecuteHandler = (request: JsonObject) => JsonObject;

function isObject(value: unknown): value is JsonObject {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * Builds a protocol error response.
 *
 * @param requestId the request ID, or `null` when unknown
 * @param code the machine-readable error code
 * @param message a human-readable explanation
 * @returns the `protocolErrorResponse`
 */
export function protocolError(requestId: string | null, code: string, message: string): JsonObject {
    return { protocolVersion: 1, requestId, protocolError: { code, message } };
}

/** The source revision: `TCK_REVISION` when set, else the git HEAD, else `unknown`. */
function sourceRevision(): string {
    if (process.env.TCK_REVISION) return process.env.TCK_REVISION;
    try {
        return execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
            .trim() || 'unknown';
    } catch {
        return 'unknown';
    }
}

/**
 * Builds the describe response.
 *
 * @param requestId the request ID
 * @returns the `describeResponse`
 */
export function describe(requestId: string): JsonObject {
    return { protocolVersion: 1, requestId, implementation: 'apitomy-flow-browser-simulation',
        revision: sourceRevision(), profile: BROWSER_PROFILE,
        capabilities: [...BROWSER_CAPABILITIES] };
}

/**
 * Handles one request line.
 *
 * @param line the raw request
 * @param execute runs a validated execute request
 * @returns the response object
 */
export function handleRequestLine(line: string, execute: ExecuteHandler): JsonObject {
    let request: unknown;
    try {
        request = JSON.parse(line);
    } catch (error) {
        return protocolError(null, 'malformed-request', `request is not JSON: ${(error as Error).message}`);
    }
    if (!isObject(request) || typeof request.requestId !== 'string') {
        return protocolError(null, 'malformed-request', 'request must be an object with a string requestId');
    }
    const requestId = request.requestId;
    if (request.protocolVersion !== 1) {
        return protocolError(requestId, 'unsupported-protocol-version', 'only protocol version 1 is supported');
    }
    const operation = typeof request.operation === 'string' ? request.operation : '';
    const allowed = Object.hasOwn(FIELDS, operation) ? FIELDS[operation] : undefined;
    if (!allowed) {
        return protocolError(requestId, 'unknown-operation', `unknown operation '${operation}'`);
    }
    const unknown = Object.keys(request).find(name => !allowed.includes(name));
    if (unknown) return protocolError(requestId, 'invalid-request', `unknown field '${unknown}'`);
    const missing = allowed.find(name => !(name in request));
    if (missing) return protocolError(requestId, 'invalid-request', `missing field '${missing}'`);
    if (operation === 'describe') return describe(requestId);
    if (operation !== 'execute') {
        return protocolError(requestId, 'unsupported-operation',
            `${BROWSER_PROFILE} has no runtime wire; '${operation}' is not supported`);
    }
    if (!Array.isArray(request.program) || !isObject(request.host)) {
        return protocolError(requestId, 'invalid-request', 'program must be an array and host an object');
    }
    return execute(request);
}

/**
 * Serves requests from standard input until end of input; standard output carries only responses.
 *
 * @param handle handles one request line
 * @returns a promise settled when input closes
 */
export async function serve(handle: (line: string) => JsonObject): Promise<void> {
    const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
    for await (const line of lines) {
        if (line.trim() === '') continue;
        process.stdout.write(`${JSON.stringify(handle(line))}\n`);
    }
}
