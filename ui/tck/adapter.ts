import { pathToFileURL } from 'node:url';
import { classifyExpression, ElEvaluationError, evaluateCondition, resolveExpression, type ElScope }
    from '../src/simulation/elEvaluator.ts';
import { classifyTextTemplate, parseTextTemplate, renderTextTemplate } from '../src/simulation/textTemplate.ts';
import { resumeSimulation, runSimulation, startSimulation, stepSimulation, type SimState }
    from '../src/simulation/simulate.ts';
import { analyzeParallelRegions } from '../src/simulation/parallelRegions.ts';
import { validateWorkflow } from '../src/validation/validateWorkflow.ts';
import { normalizeWorkflow } from '../src/validation/workflowShape.ts';
import { serializeWorkflow } from '../src/utils/workflowIo.ts';
import { computeContentRevision } from '../src/changeset/contentRevision.ts';
import { applyChangeSet, applyChangeSetChecked } from '../src/changeset/applyChangeSet.ts';
import { type ChangeSet } from '../src/changeset/types.ts';
import { type Workflow } from '../src/types/workflow.ts';
import { normalizedError, normalizeSimulation, problems, typedValue, type JsonObject } from './observations.ts';
import { BROWSER_PROFILE, handleRequestLine, serve } from './protocol.ts';

/**
 * Browser-simulation TCK adapter. Every command calls the production browser modules under `ui/src`
 * directly; simulator failures become error observations, while commands this profile cannot express
 * become `unsupportedCommand` harness errors rather than being dropped.
 */

/** A validated `execute` request (protocol.schema.json `executeRequest`). */
export interface ExecuteRequest extends JsonObject {
    protocolVersion: 1;
    requestId: string;
    operation: 'execute';
    caseId: string;
    program: JsonObject[];
    host: JsonObject;
}

/** An observation or protocol response. */
export type AdapterResponse = JsonObject;

type ExecutionMode = 'run' | 'step';

/** Safety bound for `step.untilSettled`; far above any advancement budget. */
const MAX_SETTLE_STEPS = 100_000;

/** Signals a command or input the browser profile cannot express. */
class UnsupportedCommand extends Error {}

/** Signals an adapter-level fault (e.g. a simulation command before start). */
class AdapterFailure extends Error {}

function isObject(value: unknown): value is JsonObject {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function objectOrEmpty(value: unknown): Record<string, unknown> {
    return isObject(value) ? value : {};
}

/** Returns whether a scripted host section actually scripts something. */
function scripts(value: unknown): boolean {
    if (Array.isArray(value)) return value.length > 0;
    if (isObject(value)) return Object.keys(value).length > 0;
    return value !== undefined;
}

/** One isolated request: a fresh workflow, simulation state and execution mode. */
class Session {
    private workflow?: Workflow;
    private state?: SimState;
    private mode: ExecutionMode = 'run';
    readonly harnessErrors: JsonObject[] = [];

    /** Records a harness error for a command. */
    harnessError(kind: string, message: string, commandId?: string): void {
        const error: JsonObject = { kind, message };
        if (commandId !== undefined) error.commandId = commandId;
        this.harnessErrors.push(error);
    }

    /** Runs one command, writing its observation. */
    run(command: JsonObject, observation: JsonObject): void {
        switch (command.op) {
            case 'expression': return this.expression(command, observation);
            case 'template': return this.template(command, observation);
            case 'validate':
                observation.problems = problems(validateWorkflow(command.workflow));
                return;
            case 'definitionRoundTrip': {
                const workflow = this.parse(command.workflow, observation);
                if (workflow) observation.document = JSON.parse(serializeWorkflow(workflow));
                return;
            }
            case 'topology': return this.topology(command, observation);
            case 'revision':
                observation.revision = computeContentRevision(command.document as Workflow);
                return;
            case 'applyChanges': return this.applyChanges(command, observation);
            case 'start': return this.start(command, observation);
            case 'step': return this.advance(observation, state => this.step(state, command.untilSettled === true));
            case 'run': return this.advance(observation, state => runSimulation(this.requireWorkflow(), state));
            case 'complete': return this.complete(command, observation);
            case 'roundTrip': return this.advance(observation, state => JSON.parse(JSON.stringify(state)) as SimState);
            default:
                throw new UnsupportedCommand(`${BROWSER_PROFILE} does not implement '${String(command.op)}'`);
        }
    }

    private expression(command: JsonObject, observation: JsonObject): void {
        const source = String(command.source);
        const scope: ElScope = { context: objectOrEmpty(command.context) };
        if (isObject(command.event)) scope.event = command.event;
        observation.classification = classifyExpression(source);
        try {
            const value = resolveExpression(source, scope);
            const typed = typedValue(value);
            if (typed) {
                observation.value = typed;
            } else {
                this.harnessError('unrepresentableValue', `expression produced a value with no JSON form: ${typeof value}`,
                    String(command.id));
            }
            observation.condition = evaluateCondition(source, scope);
        } catch (error) {
            if (!(error instanceof ElEvaluationError)) throw error;
            observation.error = normalizedError('expression', { expression: error.expression, message: error.message });
        }
    }

    private template(command: JsonObject, observation: JsonObject): void {
        const source = String(command.source);
        observation.classification = classifyTextTemplate(source);
        let segments;
        try {
            segments = parseTextTemplate(source);
        } catch (error) {
            observation.text = null;
            observation.error = normalizedError('template-syntax', { message: (error as Error).message });
            return;
        }
        observation.segments = segments.map(segment => ({ kind: segment.expression ? 'expression' : 'literal',
            text: segment.text }));
        const context = objectOrEmpty(command.context);
        try {
            observation.text = renderTextTemplate(source, expression => resolveExpression(expression, { context }));
        } catch (error) {
            if (!(error instanceof ElEvaluationError)) throw error;
            observation.text = null;
            observation.error = normalizedError('expression', { expression: error.expression, message: error.message });
        }
    }

    private topology(command: JsonObject, observation: JsonObject): void {
        const workflow = this.parse(command.workflow, observation);
        if (!workflow) return;
        const regions = analyzeParallelRegions(workflow);
        const forks: JsonObject[] = [];
        const joins: string[] = [];
        const joinArrivals: Record<string, string[]> = {};
        for (const node of workflow.nodes) {
            if (regions.isFork(node.id)) forks.push({ nodeId: node.id, joinNodeId: regions.joinFor(node.id) ?? null });
            if (regions.isJoin(node.id)) {
                joins.push(node.id);
                const incoming = regions.incomingEdgeIds(node.id);
                joinArrivals[node.id] = workflow.edges.filter(edge => incoming.has(edge.id)).map(edge => edge.id);
            }
        }
        observation.topology = { forks, joins, joinArrivals,
            problems: regions.problems.map(problem => ({ code: problem.code, nodeId: problem.nodeId ?? null })) };
    }

    private applyChanges(command: JsonObject, observation: JsonObject): void {
        const document = command.document as Workflow;
        const changeSet = command.changeSet as ChangeSet;
        const result = isObject(changeSet) && 'baseRevision' in changeSet
            ? applyChangeSetChecked(document, changeSet) : applyChangeSet(document, changeSet);
        if (result.ok) {
            observation.document = result.workflow;
            return;
        }
        observation.document = document;
        observation.error = normalizedError('change-set', { code: result.error.code,
            field: result.error.opIndex === undefined ? undefined : `ops/${result.error.opIndex}`,
            message: result.error.reason });
    }

    private start(command: JsonObject, observation: JsonObject): void {
        // start.instanceId is identity metadata; the simulator has none, so it is ignored (controller ruling).
        const workflow = this.parse(command.workflow, observation);
        if (!workflow) return;
        this.workflow = workflow;
        this.mode = command.executionMode === 'step' ? 'step' : 'run';
        const started = startSimulation(workflow, objectOrEmpty(command.context));
        this.observe(this.mode === 'run' ? runSimulation(workflow, started) : started, observation);
    }

    /** Takes one step, or keeps stepping while the simulation is running when `untilSettled` is set. */
    private step(state: SimState, untilSettled: boolean): SimState {
        const workflow = this.requireWorkflow();
        let next = stepSimulation(workflow, state);
        for (let steps = 1; untilSettled && next.status === 'running'; steps++) {
            if (steps >= MAX_SETTLE_STEPS) throw new AdapterFailure(`simulation still running after ${steps} steps`);
            next = stepSimulation(workflow, next);
        }
        return next;
    }

    private complete(command: JsonObject, observation: JsonObject): void {
        const result = objectOrEmpty(command.result);
        if (result.status !== 'completed') {
            throw new UnsupportedCommand(`${BROWSER_PROFILE} mocks only completed results; `
                + `'${String(result.status)}' results require runtime host capabilities`);
        }
        if ('error' in result) {
            throw new UnsupportedCommand(`${BROWSER_PROFILE} mocks carry no error; complete.result.error cannot be delivered`);
        }
        const nodeId = typeof command.nodeId === 'string' ? command.nodeId : undefined;
        const output = isObject(result.output) ? result.output : undefined;
        this.advance(observation, state => {
            const workflow = this.requireWorkflow();
            const resumed = resumeSimulation(workflow, state, { output }, nodeId);
            return this.mode === 'run' ? runSimulation(workflow, resumed) : resumed;
        });
    }

    private advance(observation: JsonObject, next: (state: SimState) => SimState): void {
        if (!this.state) throw new AdapterFailure('simulation commands require a started simulation');
        this.observe(next(this.state), observation);
    }

    private observe(state: SimState, observation: JsonObject): void {
        this.state = state;
        observation.state = normalizeSimulation(state);
        if (process.env.TCK_DEBUG) {
            process.stderr.write(`${JSON.stringify({ commandId: observation.commandId, simState: state })}\n`);
        }
    }

    private requireWorkflow(): Workflow {
        if (!this.workflow) throw new AdapterFailure('simulation commands require a started simulation');
        return this.workflow;
    }

    private parse(raw: unknown, observation: JsonObject): Workflow | undefined {
        const normalized = normalizeWorkflow(raw);
        if (!normalized.workflow) {
            observation.error = normalizedError('definition', { message: normalized.problems[0]?.message });
        }
        return normalized.workflow;
    }
}

/**
 * Executes a complete case program against the browser simulation in a fresh session.
 *
 * @param request the validated execute request
 * @returns the observation response, one observation per command
 */
export function executeRequest(request: ExecuteRequest): AdapterResponse {
    const session = new Session();
    const scripted = Object.entries(request.host).filter(([, value]) => scripts(value)).map(([key]) => key);
    if (scripted.length > 0) {
        session.harnessError('unsupportedCommand',
            `${BROWSER_PROFILE} has no scripted host; cannot install: ${scripted.join(', ')}`);
    }
    const observations = request.program.map(command => {
        const commandId = String(command.id);
        const observation: JsonObject = { commandId };
        try {
            session.run(command, observation);
        } catch (error) {
            if (error instanceof UnsupportedCommand) {
                session.harnessError('unsupportedCommand', error.message, commandId);
            } else {
                observation.error = normalizedError('harness', { message: String(error) });
                session.harnessError('adapterFailure',
                    `${String(command.op)} failed in the adapter: ${String(error)}`, commandId);
            }
        }
        return observation;
    });
    const response: JsonObject = { protocolVersion: 1, requestId: request.requestId, observations };
    if (session.harnessErrors.length > 0) response.harnessErrors = session.harnessErrors;
    return response;
}

/**
 * Handles one protocol request line.
 *
 * @param line the raw request
 * @returns the response object
 */
export function handleLine(line: string): AdapterResponse {
    return handleRequestLine(line, request => executeRequest(request as ExecuteRequest));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    void serve(handleLine);
}
