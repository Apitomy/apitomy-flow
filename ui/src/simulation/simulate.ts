import { type Workflow, type WorkflowEdge, type WorkflowNode, type NodeType } from '../types/workflow.ts';
import { type HistoryEntry, type ActiveBranch } from '../types/instance.ts';
import { evaluateCondition, ElEvaluationError, resolveExpression, type ElScope } from './elEvaluator.ts';
import { analyzeParallelRegions, type ParallelAnalysis } from './parallelRegions.ts';
import { renderTextTemplate } from './textTemplate.ts';
import { withNodeDefault } from '../utils/nodeDefaults.ts';

/**
 * Pure, side-effect-free simulation of a workflow's routing logic, mirroring the Java
 * {@code WorkflowEngine} (`advance` / `selectEdge`) and {@code Workflow.getOutgoingEdges} — but
 * without executing real host {@code NodeExecutor}s. Instead, the author supplies mock outputs (or
 * event payloads) where a node would block, so the graph's routing can be exercised entirely at
 * authoring time.
 *
 * The module is deliberately React-free so its behavior is unit-testable and can be pinned to the
 * engine. The UI drives it with {@link startSimulation}, {@link stepSimulation},
 * {@link runSimulation}, and {@link resumeSimulation}.
 */

/** Guard against infinite loops, matching {@code WorkflowEngine.MAX_TRANSITIONS}. */
export const MAX_TRANSITIONS = 100;

/** Node types that pause the simulation to collect a mock output / event payload. */
const BLOCKING_KINDS: ReadonlySet<NodeType> = new Set<NodeType>(['action', 'human-task', 'receive-event']);

export type SimStatus = 'running' | 'blocked' | 'completed' | 'failed';

/** The evaluation outcome for a single edge during the most recent routing decision. */
export type EdgeResult = 'matched' | 'true' | 'false' | 'skipped' | 'error';

/** How a single edge fared the last time its source node made a routing decision. */
export interface EdgeEvaluation {
    edgeId: string;
    condition?: string;
    isDefault: boolean;
    result: EdgeResult;
    /** Present when `result === 'error'` — the evaluation failure message. */
    error?: string;
}

/** A surfaced simulation error, tied to the offending node and/or edge. */
export interface SimError {
    message: string;
    nodeId?: string;
    edgeId?: string;
}

/** The complete, serializable state of a simulation run. */
export interface SimState {
    status: SimStatus;
    /** Live branch positions (tokens). Replaces the single cursor; mirrors the engine. */
    activeBranches: ActiveBranch[];
    /**
     * Derived, back-compat: the sole active node's id when exactly one branch is active, else `''`
     * (empty) when zero or multiple branches are active. Keeps existing single-path consumers working.
     */
    currentNodeId: string;
    /** Branch ids currently parked on a blocking node, awaiting a mock (not runnable). */
    parkedBranchIds: string[];
    /** Arrived incoming-edge ids per join node, awaiting the remaining branches. */
    joinArrivals: Record<string, string[]>;
    /** The evolving instance context (start context plus merged mock outputs). */
    context: Record<string, unknown>;
    /** Nodes entered so far, in order (may contain repeats for loops / multiple branches). */
    visitedNodeIds: string[];
    /** History entries, shaped like a real {@code WorkflowInstance} history (branch-attributed). */
    history: HistoryEntry[];
    /** Last routing evaluation per edge id, for the canvas overlay. */
    edgeEvaluations: Record<string, EdgeEvaluation>;
    /** Derived, back-compat: the first parked branch's node/kind when `status === 'blocked'`. */
    blockedOn?: { nodeId: string; kind: NodeType };
    /** Set when `status === 'failed'`. */
    error?: SimError;
    /** Transitions across all branches in this advancement; resets when a parked node is resumed. */
    transitions: number;
}

/** A mock delivered to a blocked node to unblock the simulation. */
export interface SimMock {
    /** Context contributions this node produces (merged into context, like a real node output). */
    output?: Record<string, unknown>;
    /** Optional event payload (informational; routing is context-driven, matching the engine). */
    event?: Record<string, unknown>;
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

/** Starts a simulation, rejecting unsupported parallel topology before entering any node. */
export function startSimulation(workflow: Workflow, context: Record<string, unknown>): SimState {
    const authoredStart = workflow.nodes.find(n => n.type === 'start');
    const startNode = authoredStart && withNodeDefault(authoredStart);
    const problem = startNode ? analyzeParallelRegions(workflow).problems[0] : undefined;
    if (!startNode || problem) {
        return {
            status: 'failed',
            activeBranches: [],
            currentNodeId: '',
            parkedBranchIds: [],
            joinArrivals: {},
            context: { ...context },
            visitedNodeIds: [],
            history: [],
            edgeEvaluations: {},
            error: problem
                ? { message: `Invalid parallel structure: ${problem.code}`, nodeId: problem.nodeId }
                : { message: 'No start node found' },
            transitions: 0,
        };
    }
    const initial = applyStartInputDefaults(startNode, context);
    return {
        status: 'running',
        activeBranches: [{ branchId: 'root', nodeId: startNode.id }],
        currentNodeId: startNode.id,
        parkedBranchIds: [],
        joinArrivals: {},
        context: initial,
        visitedNodeIds: [startNode.id],
        history: [{ ...enterEntry(startNode, undefined, initial), branchId: 'root' }],
        edgeEvaluations: {},
        transitions: 0,
    };
}

/**
 * Returns a copy of the start context where every declared start input that is absent from the
 * supplied context (the key is not present at all) takes its authored `defaultValue`. Explicitly
 * supplied values, including `null`, are never overridden; inputs without a default stay absent.
 *
 * @param startNode the workflow's start node
 * @param context the caller-supplied start context
 * @return a new context object with defaults applied
 */
export function applyStartInputDefaults(startNode: WorkflowNode, context: Record<string, unknown>): Record<string, unknown> {
    const result: Record<string, unknown> = { ...context };
    const declared = startNode.type === 'start' && Array.isArray(startNode.config.inputs) ? startNode.config.inputs : [];
    for (const input of declared) {
        if (typeof input?.name === 'string' && input.defaultValue !== undefined
            && !Object.prototype.hasOwnProperty.call(result, input.name)) {
            result[input.name] = structuredClone(input.defaultValue);
        }
    }
    return result;
}

/**
 * Advances the simulation by a single step: picks the first runnable branch and resolves its outgoing
 * edge, moving it to (and entering) the target. When no branch is runnable the state quiesces to a
 * blocked/terminal status. A no-op when the simulation is not `running`.
 */
export function stepSimulation(workflow: Workflow, state: SimState): SimState {
    if (state.status !== 'running') {
        return state;
    }
    if (state.transitions >= MAX_TRANSITIONS) {
        return derive(workflow, fail(state, {
            message: `Exceeded transition limit (${MAX_TRANSITIONS}) — possible infinite loop`,
            nodeId: state.currentNodeId || undefined,
        }));
    }
    const branch = runnableBranch(workflow, state);
    if (!branch) {
        return quiesce(workflow, state);
    }
    const node = findNode(workflow, branch.nodeId);
    if (!node) {
        return derive(workflow, fail(state, {
            message: `Current node not found: ${branch.nodeId}`, nodeId: branch.nodeId,
        }));
    }

    const regions = analyzeParallelRegions(workflow);

    // Fork: retire this branch and fan out one child branch per outgoing edge.
    if (regions.isFork(node.id)) {
        const forkEdges = workflow.edges
            .filter(e => e.source === node.id && !e.isTimeout)
            .sort((a, b) => a.priority - b.priority);
        const forkEvals: EdgeEvaluation[] = forkEdges.map(e => ({
            edgeId: e.id, condition: e.condition, isDefault: false, result: 'matched',
        }));
        let next: SimState = {
            ...state,
            history: completeBranchEntry(state.history, branch.branchId, node.id),
            edgeEvaluations: mergeEvaluations(state.edgeEvaluations, forkEvals),
            activeBranches: state.activeBranches.filter(b => b.branchId !== branch.branchId),
        };
        let childIndex = 0;
        for (const edge of forkEdges) {
            // Match the driver's queued MOVE units: selection itself is free, and an
            // unentered child must not appear in branches/history when the budget fails.
            if (next.transitions >= MAX_TRANSITIONS) {
                return derive(workflow, fail(next, {
                    message: `Exceeded transition limit (${MAX_TRANSITIONS}) — possible infinite loop`,
                    nodeId: node.id,
                }));
            }
            const childBranchId = `${branch.branchId}.${childIndex++}`;
            next = { ...next, transitions: next.transitions + 1,
                activeBranches: [...next.activeBranches, { branchId: childBranchId, nodeId: node.id }] };
            next = moveBranch(workflow, next, childBranchId, edge, regions);
            if (next.status !== 'running') {
                return derive(workflow, next); // END/failure inside a branch cancels the rest
            }
        }
        return quiesce(workflow, next);
    }

    // Resolve the single outgoing edge (fork handling is added in Task 5).
    let selection: EdgeSelection;
    try {
        selection = selectEdge(workflow, node, { context: state.context });
    } catch (e) {
        if (e instanceof EdgeConditionError) {
            return derive(workflow, {
                ...fail(state, { message: e.message, nodeId: node.id, edgeId: e.edgeId }),
                edgeEvaluations: mergeEvaluations(state.edgeEvaluations, e.evaluations),
            });
        }
        throw e;
    }
    const edgeEvaluations = mergeEvaluations(state.edgeEvaluations, selection.evaluations);
    if (!selection.edge) {
        return derive(workflow, {
            ...fail(state, {
                message: `No matching outgoing edge from node: ${node.name || node.id}`,
                nodeId: node.id,
            }),
            edgeEvaluations,
        });
    }

    const history = completeBranchEntry(state.history, branch.branchId, node.id);
    const moved = moveBranch(
        workflow,
        { ...state, history, edgeEvaluations, transitions: state.transitions + 1 },
        branch.branchId,
        selection.edge,
        regions,
    );
    return quiesce(workflow, moved);
}

/**
 * Runs the simulation forward until it blocks, completes, or fails. A no-op when not `running`.
 */
export function runSimulation(workflow: Workflow, state: SimState): SimState {
    let current = state;
    while (current.status === 'running') {
        const next = stepSimulation(workflow, current);
        if (next === current) {
            break;
        }
        current = next;
    }
    return current;
}

/**
 * Delivers a mock output/event to a parked (blocking) branch, merges any output into context (as a
 * real node would), and marks that branch runnable so the next step routes it onward. When `nodeId`
 * is given the matching parked branch is targeted; otherwise the first parked branch is resumed. A
 * no-op unless the simulation is `blocked`. A successful resume begins a fresh transition budget,
 * matching the engine's advancement call; stepping/running within that advancement never resets it.
 */
export function resumeSimulation(
    workflow: Workflow,
    state: SimState,
    mock: SimMock,
    nodeId?: string,
): SimState {
    if (state.status !== 'blocked') {
        return state;
    }
    const parked = state.activeBranches.filter(b => state.parkedBranchIds.includes(b.branchId));
    const target = nodeId ? parked.find(b => b.nodeId === nodeId) : parked[0];
    if (!target) {
        return state;
    }
    const targetNode = findNode(workflow, target.nodeId);
    let output: Record<string, unknown>;
    try {
        output = resolveMergeOutput(targetNode, state.context, mock.output ?? {});
    } catch (e) {
        if (e instanceof ElEvaluationError) {
            return derive(workflow, fail(state, { message: e.message, nodeId: target.nodeId }));
        }
        throw e;
    }
    const context = { ...state.context, ...output };
    const history = recordOutputOnBranch(state.history, target.branchId, target.nodeId, output);
    const parkedBranchIds = state.parkedBranchIds.filter(id => id !== target.branchId);
    return derive(workflow, { ...state, status: 'running', context, history, parkedBranchIds, transitions: 0 });
}

/**
 * Resolves what should actually be merged into context for a node's raw mock output: a
 * `receive-event` node writes only its `config.outputs` mappings, each evaluated against the event
 * and the current (pre-merge) context, and writes nothing when no mappings are declared; every other
 * node falls through to {@link resolveContextKeys}. Mirrors the Java engine's
 * `NodeValueResolver.mergeOutput`.
 */
function resolveMergeOutput(
    node: WorkflowNode | undefined,
    context: Record<string, unknown>,
    rawOutput: Record<string, unknown>,
): Record<string, unknown> {
    if (node?.type === 'receive-event') {
        const outputs = Array.isArray(node.config.outputs) ? node.config.outputs : [];
        return applyEventOutputMappings(outputs, context, rawOutput);
    }
    return resolveContextKeys(node, rawOutput);
}

/**
 * Evaluates each raw `{contextKey, expression}` mapping entry against the given `event` and
 * `context`, building the map of resolved values keyed by `contextKey`. Entries missing either
 * field, or with a non-string `contextKey`/`expression`, are skipped (flagged separately by
 * validation) rather than coerced, matching the Java engine's equivalent runtime check. Uses a
 * null-prototype accumulator so a `contextKey` of `"__proto__"` lands as an own property instead
 * of being swallowed by the inherited prototype setter.
 */
function applyEventOutputMappings(
    outputDefs: import('../types/workflow.ts').EventOutputMapping[],
    context: Record<string, unknown>,
    event: Record<string, unknown>,
): Record<string, unknown> {
    const mapped: Record<string, unknown> = Object.create(null);
    for (const def of outputDefs) {
        if (typeof def !== 'object' || def === null) continue;
        const contextKey = def.contextKey;
        const expression = def.expression;
        if (typeof contextKey === 'string' && contextKey.trim() !== '' && typeof expression === 'string' && expression.trim() !== '') {
            mapped[contextKey] = resolveExpression(expression, { context, event });
        }
    }
    return mapped;
}

/**
 * Remaps a node's raw mock output so each value is keyed by its declared output's effective
 * context key (the `contextKey` override when present, else the declared `name`), mirroring the
 * Java engine's merge behavior. Keys not matching any declared output (or when the node declares
 * no `outputs`) pass through unchanged.
 */
function resolveContextKeys(
    node: WorkflowNode | undefined,
    rawOutput: Record<string, unknown>,
): Record<string, unknown> {
    if (node?.type !== 'action' && node?.type !== 'human-task') return rawOutput;
    const outputDefs = node.config.outputs;
    if (!Array.isArray(outputDefs) || outputDefs.length === 0) {
        return rawOutput;
    }
    const renames = new Map<string, string>();
    for (const def of outputDefs) {
        if (typeof def === 'object' && def !== null) {
            const name = def.name;
            const contextKey = def.contextKey;
            if (typeof name === 'string' && typeof contextKey === 'string'
                && contextKey.trim() !== '' && contextKey !== name) {
                renames.set(name, contextKey);
            }
        }
    }
    if (renames.size === 0) {
        return rawOutput;
    }
    const remapped: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(rawOutput)) {
        remapped[renames.get(key) ?? key] = value;
    }
    return remapped;
}

// ---------------------------------------------------------------------------
// Internals
// ---------------------------------------------------------------------------

interface EdgeSelection {
    edge: WorkflowEdge | null;
    evaluations: EdgeEvaluation[];
}

/** Thrown when an edge condition fails to evaluate, carrying the evaluations gathered so far. */
class EdgeConditionError extends Error {
    readonly edgeId: string;
    readonly evaluations: EdgeEvaluation[];

    constructor(message: string, edgeId: string, evaluations: EdgeEvaluation[]) {
        super(message);
        this.name = 'EdgeConditionError';
        this.edgeId = edgeId;
        this.evaluations = evaluations;
    }
}

/**
 * Mirrors {@code WorkflowEngine.selectEdge} + {@code Workflow.getOutgoingEdges}: outgoing edges are
 * sorted by priority ascending; the first non-default edge whose condition is true is chosen; the
 * default edge is the fallback. Records an {@link EdgeEvaluation} for every edge so the canvas can
 * show which matched, which were false, and which were skipped.
 */
function selectEdge(workflow: Workflow, node: WorkflowNode, scope: ElScope): EdgeSelection {
    // Timeout edges are only followed when the host reports a timeout (never simulated).
    const outgoing = workflow.edges
        .filter(e => e.source === node.id && !e.isTimeout)
        .sort((a, b) => a.priority - b.priority);

    const evaluations: EdgeEvaluation[] = [];
    let defaultEdge: WorkflowEdge | null = null;
    let selected: WorkflowEdge | null = null;
    let matchedFound = false;

    for (const edge of outgoing) {
        if (edge.isDefault) {
            defaultEdge = edge;
            // Recorded after the loop as either the matched fallback or skipped.
            continue;
        }
        if (matchedFound) {
            // The engine stops at the first true edge; later edges are never evaluated.
            evaluations.push({ edgeId: edge.id, condition: edge.condition, isDefault: false, result: 'skipped' });
            continue;
        }
        try {
            const matched = evaluateCondition(edge.condition, scope);
            if (matched) {
                evaluations.push({ edgeId: edge.id, condition: edge.condition, isDefault: false, result: 'matched' });
                selected = edge;
                matchedFound = true;
            } else {
                evaluations.push({ edgeId: edge.id, condition: edge.condition, isDefault: false, result: 'false' });
            }
        } catch (e) {
            const message = e instanceof ElEvaluationError ? e.message
                : e instanceof Error ? e.message : String(e);
            evaluations.push({ edgeId: edge.id, condition: edge.condition, isDefault: false, result: 'error', error: message });
            throw new EdgeConditionError(message, edge.id, evaluations);
        }
    }

    if (defaultEdge) {
        if (selected) {
            evaluations.push({ edgeId: defaultEdge.id, condition: defaultEdge.condition, isDefault: true, result: 'skipped' });
        } else {
            evaluations.push({ edgeId: defaultEdge.id, condition: defaultEdge.condition, isDefault: true, result: 'matched' });
            selected = defaultEdge;
        }
    }

    return { edge: selected, evaluations };
}

/** @returns the first branch that is runnable (not parked, not sitting on an end node), or undefined. */
function runnableBranch(workflow: Workflow, state: SimState): ActiveBranch | undefined {
    return state.activeBranches.find(b =>
        !state.parkedBranchIds.includes(b.branchId) && findNode(workflow, b.nodeId)?.type !== 'end');
}

/**
 * Moves a branch across a single edge to its target and enters it. (Join synchronization is added in
 * Task 5.)
 */
function moveBranch(
    workflow: Workflow,
    state: SimState,
    branchId: string,
    edge: WorkflowEdge,
    regions: ParallelAnalysis,
): SimState {
    const target = findNode(workflow, edge.target);
    if (!target) {
        return fail(state, { message: `Edge target not found: ${edge.target}`, edgeId: edge.id });
    }

    if (regions.isJoin(target.id)) {
        // Record arrival; retire the arriving branch.
        const arrived = [...(state.joinArrivals[target.id] ?? []), edge.id];
        const withArrival: SimState = {
            ...state,
            joinArrivals: { ...state.joinArrivals, [target.id]: arrived },
            activeBranches: state.activeBranches.filter(b => b.branchId !== branchId),
            parkedBranchIds: state.parkedBranchIds.filter(id => id !== branchId),
        };
        const required = regions.incomingEdgeIds(target.id);
        const arrivedSet = new Set(arrived);
        const allArrived = [...required].every(id => arrivedSet.has(id));
        if (!allArrived) {
            return withArrival; // absorbed; wait for the remaining branches
        }
        // All branches converged: one continuing branch enters the join. Clear this join's arrivals
        // so a legitimate loop-back to the same region starts clean.
        const clearedArrivals = { ...withArrival.joinArrivals };
        delete clearedArrivals[target.id];
        const continuingId = `${target.id}#join`;
        const fired: SimState = {
            ...withArrival,
            joinArrivals: clearedArrivals,
            activeBranches: [...withArrival.activeBranches, { branchId: continuingId, nodeId: target.id }],
        };
        return enterNode(fired, workflow, continuingId, target, edge);
    }

    // Sequential / fork-child arrival at a normal node.
    const activeBranches = state.activeBranches
        .filter(b => b.branchId !== branchId)
        .concat({ branchId, nodeId: target.id });
    return enterNode({ ...state, activeBranches }, workflow, branchId, target, edge);
}

/** Applies the type-specific behavior when a branch enters a node, recording branch-attributed history. */
function enterNode(
    state: SimState,
    workflow: Workflow,
    branchId: string,
    node: WorkflowNode,
    viaEdge?: WorkflowEdge,
): SimState {
    void workflow;
    const history = state.history.concat({ ...enterEntry(node, viaEdge, state.context), branchId });
    const visitedNodeIds = [...state.visitedNodeIds, node.id];
    const base: SimState = { ...state, history, visitedNodeIds };

    if (node.type === 'end') {
        // END completes the whole run and cancels siblings. Keep the end node as the terminal
        // `currentNodeId` (branches are cleared, so `derive` preserves it for terminal states).
        return {
            ...base,
            status: 'completed',
            currentNodeId: node.id,
            history: completeBranchEntry(base.history, branchId, node.id),
            activeBranches: [],
            parkedBranchIds: [],
            joinArrivals: {},
        };
    }
    if (node.type === 'start') {
        return fail(base, { message: 'Cannot transition to a start node', nodeId: node.id });
    }
    if (BLOCKING_KINDS.has(node.type)) {
        return { ...base, parkedBranchIds: [...base.parkedBranchIds, branchId] };
    }
    // 'wait' — routable in the simulation; the branch stays runnable and the next step routes it.
    return base;
}

/**
 * Derives the instance status once no branch is runnable: `blocked` when a branch is parked, a
 * defensive `failed` on an empty non-terminal state, otherwise `running`. Always recomputes the
 * derived `currentNodeId`/`blockedOn`.
 */
function quiesce(workflow: Workflow, state: SimState): SimState {
    if (state.status !== 'running') {
        return derive(workflow, state);
    }
    if (runnableBranch(workflow, state)) {
        return derive(workflow, state);
    }
    if (state.activeBranches.length === 0) {
        return derive(workflow, fail(state, {
            message: 'No active branches and the simulation did not complete (parallel deadlock)',
        }));
    }
    return derive(workflow, { ...state, status: 'blocked' });
}

/**
 * Recomputes the derived back-compat fields (`currentNodeId`, `blockedOn`) from the branch set. During
 * a live run (`running`/`blocked`) `currentNodeId` is the sole active node or `''` (when 0 or ≥2
 * branches are active). At a terminal state (`completed`/`failed`) the branch set is empty, so the
 * terminal/failing node id already on the state is preserved (existing tests assert it).
 */
function derive(workflow: Workflow, state: SimState): SimState {
    let currentNodeId = state.currentNodeId;
    if (state.status === 'running' || state.status === 'blocked') {
        currentNodeId = state.activeBranches.length === 1 ? state.activeBranches[0].nodeId : '';
    }
    let blockedOn: SimState['blockedOn'];
    if (state.status === 'blocked') {
        const firstParked = state.activeBranches.find(b => state.parkedBranchIds.includes(b.branchId));
        const node = firstParked ? findNode(workflow, firstParked.nodeId) : undefined;
        if (node) {
            blockedOn = { nodeId: node.id, kind: node.type };
        }
    }
    return { ...state, currentNodeId, blockedOn };
}

/** Marks the open (not-yet-completed) history entry for `(branchId, nodeId)` completed. */
function completeBranchEntry(history: HistoryEntry[], branchId: string, nodeId: string): HistoryEntry[] {
    const copy = history.slice();
    for (let i = copy.length - 1; i >= 0; i--) {
        const e = copy[i];
        if (e.branchId === branchId && e.nodeId === nodeId && !e.completedOn) {
            copy[i] = { ...e, completedOn: new Date().toISOString() };
            return copy;
        }
    }
    return copy;
}

/** Records the produced output on the open history entry for `(branchId, nodeId)`. */
function recordOutputOnBranch(
    history: HistoryEntry[],
    branchId: string,
    nodeId: string,
    output: Record<string, unknown>,
): HistoryEntry[] {
    const copy = history.slice();
    for (let i = copy.length - 1; i >= 0; i--) {
        const e = copy[i];
        if (e.branchId === branchId && e.nodeId === nodeId && !e.completedOn) {
            copy[i] = { ...e, output: { ...(e.output ?? {}), ...output } };
            return copy;
        }
    }
    return copy;
}

/** Finds a node; hosts may pass definitions that omit names and configs, so those are filled in. */
function findNode(workflow: Workflow, nodeId: string): WorkflowNode | undefined {
    const node = workflow.nodes.find(n => n.id === nodeId);
    return node && withNodeDefault(node);
}

function fail(state: SimState, error: SimError): SimState {
    return { ...state, status: 'failed', error, blockedOn: undefined };
}

function mergeEvaluations(
    existing: Record<string, EdgeEvaluation>,
    updates: EdgeEvaluation[],
): Record<string, EdgeEvaluation> {
    const merged = { ...existing };
    for (const evaluation of updates) {
        merged[evaluation.edgeId] = evaluation;
    }
    return merged;
}

function enterEntry(node: WorkflowNode, edge: WorkflowEdge | undefined, context: Record<string, unknown>): HistoryEntry {
    const input = recordedInputs(node, context);
    const title = node.type === 'human-task' ? taskTitle(node, context) : undefined;
    const hasBody = node.type === 'human-task' && typeof node.config.body === 'string' && node.config.body.trim() !== '';
    const body = hasBody ? taskBody(node, context) : undefined;
    const assignees = taskAssignees(node, context);
    return {
        nodeId: node.id,
        nodeName: node.name,
        edgeId: edge?.id,
        edgeCondition: edge?.condition,
        enteredOn: new Date().toISOString(),
        ...(input ? { input } : {}),
        ...(title !== undefined ? { title } : {}),
        ...(body !== undefined ? { body } : {}),
        ...(assignees !== undefined ? { assignees } : {}),
    };
}

/**
 * Renders a human task's markdown body, mirroring the engine: embedded `${...}` expressions are resolved
 * against the context (a failing or null expression renders empty), and an absent, blank or unparseable
 * body falls back to the description. The result is raw, unescaped markdown.
 *
 * @param node the human-task node
 * @param context the context at entry time
 * @return the rendered body, or the description (`undefined` when neither is set)
 */
export function taskBody(node: WorkflowNode, context: Record<string, unknown>): string | undefined {
    if (node.type !== 'human-task') return undefined;
    const description = typeof node.config.description === 'string' ? node.config.description : undefined;
    const source = node.config.body;
    if (typeof source !== 'string' || source.trim() === '') return description;
    try {
        return renderTextTemplate(source, expression => {
            try {
                return resolveExpression(expression, { context });
            } catch {
                return null;
            }
        });
    } catch {
        return description;
    }
}

/**
 * Resolves a human task's assignee expressions, mirroring the engine: entries keep their authored order, and
 * one that fails or yields null, an object or an array is dropped.
 *
 * @param node the human-task node
 * @param context the context at entry time
 * @return the resolved assignees, or `undefined` when the node configures none
 */
export function taskAssignees(node: WorkflowNode, context: Record<string, unknown>): string[] | undefined {
    const entries = node.type === 'human-task' ? node.config.assignees : undefined;
    if (!Array.isArray(entries) || entries.length === 0) return undefined;
    return entries.flatMap(expression => {
        try {
            const value = resolveExpression(expression, { context });
            return value === null || value === undefined || typeof value === 'object' ? [] : [String(value)];
        } catch {
            return [];
        }
    });
}

/**
 * Computes a human task's title, mirroring the engine: the `title` expression resolved against the
 * context and converted to text, or the node name when the title is absent, blank, fails, or yields null.
 *
 * @param node the human-task node
 * @param context the context at entry time
 * @return the task title
 */
export function taskTitle(node: WorkflowNode, context: Record<string, unknown>): string {
    const expression = node.type === 'human-task' ? node.config.title : undefined;
    if (typeof expression !== 'string' || expression.trim() === '') return node.name;
    try {
        const value = resolveExpression(expression, { context });
        if (value === null || value === undefined) return node.name;
        return typeof value === 'object' ? JSON.stringify(value) : String(value);
    } catch {
        return node.name;
    }
}

/**
 * Resolves the input values recorded on a node's history entry at entry time, mirroring the engine's
 * {@code NodeValueResolver.recordedInputs}: declared workflow inputs (read from the context) for a start
 * node, and resolved `inputs` expressions (string values) or literals for action and human-task nodes.
 *
 * @param node the entered node
 * @param context the context at entry time
 * @return the input values, or `undefined` when the node takes no inputs or any expression fails to resolve
 */
export function recordedInputs(node: WorkflowNode, context: Record<string, unknown>): Record<string, unknown> | undefined {
    if (node.type === 'start') {
        const declared = Array.isArray(node.config.inputs) ? node.config.inputs : [];
        if (declared.length === 0) return undefined;
        return Object.fromEntries(declared
            .filter(field => typeof field?.name === 'string' && Object.prototype.hasOwnProperty.call(context, field.name))
            .map(field => [field.name, context[field.name]]));
    }
    if (node.type !== 'action' && node.type !== 'human-task') return undefined;
    const inputs = node.config.inputs;
    if (!inputs || typeof inputs !== 'object' || Array.isArray(inputs) || Object.keys(inputs).length === 0) {
        return undefined;
    }
    try {
        return Object.fromEntries(Object.entries(inputs).map(([key, value]) =>
            [key, typeof value === 'string' ? resolveExpression(value, { context }) : value]));
    } catch {
        return undefined;
    }
}
