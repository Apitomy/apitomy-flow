import { type SimState } from '../src/simulation/simulate.ts';
import { type ValidationProblem } from '../src/types/validation.ts';

/** A JSON object as exchanged on the TCK protocol. */
export type JsonObject = Record<string, unknown>;

/**
 * Converts actual browser-simulation values into protocol observation JSON (conformance/tck/v1
 * protocol.schema.json `$defs`). Every field is read from the real value; nothing is derived from
 * topology or expected results.
 */

/**
 * Returns whether a value survives a JSON round trip unchanged (no non-finite numbers, functions, symbols,
 * bigints, `undefined` or non-plain objects anywhere inside it).
 */
function isJson(value: unknown): boolean {
    if (value === null || typeof value === 'string' || typeof value === 'boolean') return true;
    if (typeof value === 'number') return Number.isFinite(value);
    if (Array.isArray(value)) return value.every(isJson);
    if (typeof value === 'object') {
        const prototype = Object.getPrototypeOf(value);
        if (prototype !== Object.prototype && prototype !== null) return false;
        return Object.values(value as JsonObject).every(isJson);
    }
    return false;
}

/**
 * Encodes an expression result as a `typedValue`, capturing non-finite numbers before JSON serialization.
 *
 * @param value the evaluated value
 * @returns the tagged value, or `undefined` when the value has no JSON form (an `unrepresentableValue`)
 */
export function typedValue(value: unknown): JsonObject | undefined {
    if (typeof value === 'number' && !Number.isFinite(value)) {
        return { kind: 'nonFinite', value: Number.isNaN(value) ? 'NaN' : value > 0 ? 'Infinity' : '-Infinity' };
    }
    return isJson(value) ? { kind: 'json', value } : undefined;
}

/**
 * Serializes validation problems; the browser carries no `field`, and absent identities are explicit `null`.
 *
 * @param problems the actual problems, in validator order
 * @returns the `validationProblem` array
 */
export function problems(problems: ValidationProblem[]): JsonObject[] {
    return problems.map(problem => ({ code: problem.code, severity: problem.severity,
        nodeId: problem.nodeId ?? null, edgeId: problem.edgeId ?? null, field: null }));
}

/**
 * Exports a behavioral checkpoint of a simulation. `blocked` is normalized to `waiting`; everything else,
 * including the browser's empty `currentNodeId` for zero/multiple branches and missing root `branchId`s, is
 * reported as the simulator recorded it so profile-specific assertions can see the differences.
 *
 * @param state the actual simulation state
 * @returns the `checkpoint` object
 */
export function normalizeSimulation(state: SimState): JsonObject {
    return {
        status: state.status === 'blocked' ? 'waiting' : state.status,
        currentNodeId: state.currentNodeId,
        context: state.context,
        activeBranches: state.activeBranches.map(branch => ({ branchId: branch.branchId, nodeId: branch.nodeId })),
        joinArrivals: state.joinArrivals,
        failureReason: state.error?.message ?? null,
        history: state.history.map(entry => {
            const visit: JsonObject = { nodeId: entry.nodeId, branchId: entry.branchId ?? null,
                edgeId: entry.edgeId ?? null, completed: entry.completedOn != null, output: entry.output ?? null };
            if (entry.input !== undefined) visit.input = entry.input;
            if (entry.title !== undefined) visit.title = entry.title;
            if (entry.body !== undefined) visit.body = entry.body;
            if (entry.assignees !== undefined) visit.assignees = entry.assignees;
            return visit;
        }),
    };
}

/**
 * Builds a normalized error, omitting absent optional fields.
 *
 * @param category the closed error category
 * @param fields optional identity fields and message
 * @returns the `normalizedError` object
 */
export function normalizedError(category: string, fields: Record<string, string | undefined> = {}): JsonObject {
    const error: JsonObject = { category };
    for (const [key, value] of Object.entries(fields)) {
        if (value !== undefined) error[key] = value;
    }
    return error;
}
