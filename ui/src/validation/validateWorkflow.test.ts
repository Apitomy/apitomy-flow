import { describe, it, expect } from 'vitest';
import { validateWorkflow } from './validateWorkflow.ts';
import { type Workflow, type WorkflowNode, type WorkflowEdge } from '../types/workflow.ts';

function node(id: string, type: WorkflowNode['type'], config: Record<string, unknown> = {}): WorkflowNode {
  // Intentionally malformed configs exercise validation rather than TypeScript assignability.
  return { id, type, name: id, config, position: { x: 0, y: 0 } } as WorkflowNode;
}

function edge(id: string, source: string, target: string, opts: Partial<WorkflowEdge> = {}): WorkflowEdge {
  return { id, source, target, priority: 0, isDefault: false, ...opts };
}

function workflow(nodes: WorkflowNode[], edges: WorkflowEdge[]): Workflow {
  return { id: 'test', name: 'Test', nodes, edges };
}

function hasProblem(problems: ReturnType<typeof validateWorkflow>, code: string): boolean {
  return problems.some(p => p.code === code);
}

describe('validateWorkflow', () => {
  describe('structural rules', () => {
    it('NO_START_NODE when no start', () => {
      const w = workflow([node('end', 'end')], []);
      expect(hasProblem(validateWorkflow(w), 'NO_START_NODE')).toBe(true);
    });

    it('MULTIPLE_START_NODES', () => {
      const w = workflow(
        [node('s1', 'start'), node('s2', 'start'), node('end', 'end')],
        [edge('e1', 's1', 'end'), edge('e2', 's2', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MULTIPLE_START_NODES')).toBe(true);
    });

    it('NO_END_NODE', () => {
      const w = workflow([node('start', 'start')], []);
      expect(hasProblem(validateWorkflow(w), 'NO_END_NODE')).toBe(true);
    });

    it('INVALID_EDGE_SOURCE', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'missing', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_EDGE_SOURCE')).toBe(true);
    });

    it('INVALID_EDGE_TARGET', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'missing')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_EDGE_TARGET')).toBe(true);
    });

    it('DUPLICATE_NODE_ID', () => {
      const w = workflow([node('dup', 'start'), node('dup', 'end')], []);
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_NODE_ID')).toBe(true);
    });

    it('DUPLICATE_EDGE_ID', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('dup', 'start', 'end'), edge('dup', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_EDGE_ID')).toBe(true);
    });

    it('START_HAS_INCOMING', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'start'), edge('e3', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'START_HAS_INCOMING')).toBe(true);
    });

    it('END_HAS_OUTGOING', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end'), node('a', 'action', { actionType: 'x' })],
        [edge('e1', 'start', 'end'), edge('e2', 'end', 'a')],
      );
      expect(hasProblem(validateWorkflow(w), 'END_HAS_OUTGOING')).toBe(true);
    });

    it('MISSING_ACTION_TYPE', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action'), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_ACTION_TYPE')).toBe(true);
    });
  });

  describe('connectivity rules', () => {
    it('DISCONNECTED_NODE', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end'), node('orphan', 'action', { actionType: 'x' })],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DISCONNECTED_NODE')).toBe(true);
    });

    it('NO_OUTGOING_EDGES', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('end', 'end')],
        [edge('e1', 'start', 'a')],
      );
      expect(hasProblem(validateWorkflow(w), 'NO_OUTGOING_EDGES')).toBe(true);
    });
  });

  describe('edge/condition rules', () => {
    it('NO_DEFAULT_EDGE with conditional edges', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('b', 'action', { actionType: 'y' }), node('end', 'end')],
        [
          edge('e1', 'start', 'a', { condition: 'context.x == 1', priority: 1 }),
          edge('e2', 'start', 'b', { condition: 'context.x == 2', priority: 2 }),
          edge('e3', 'a', 'end'),
          edge('e4', 'b', 'end'),
        ],
      );
      expect(hasProblem(validateWorkflow(w), 'NO_DEFAULT_EDGE')).toBe(true);
    });

    it('MULTIPLE_DEFAULT_EDGES', () => {
      const w = workflow(
        [node('start', 'start'), node('end1', 'end'), node('end2', 'end')],
        [
          edge('e1', 'start', 'end1', { isDefault: true }),
          edge('e2', 'start', 'end2', { isDefault: true }),
        ],
      );
      expect(hasProblem(validateWorkflow(w), 'MULTIPLE_DEFAULT_EDGES')).toBe(true);
    });

    it('INVALID_CONDITION for unbalanced parentheses', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: '(context.x == 1' })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(true);
    });

    it('INVALID_CONDITION for unclosed string literal', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: "context.x == 'hello" })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(true);
    });

    it('INVALID_CONDITION for unbalanced brackets', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: 'context.items[0' })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(true);
    });

    it('no INVALID_CONDITION for valid expression', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: "context.x == 1 && (context.y == 'hello')" })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(false);
    });

    it('no INVALID_CONDITION for escaped quote inside string', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: "context.x == 'it\\'s ok'" })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(false);
    });

    it('no INVALID_CONDITION for escaped backslash before closing quote', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: "context.x == 'hello\\\\'" })],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_CONDITION')).toBe(false);
    });

    it('no DUPLICATE_EDGE_PRIORITY when default edge shares priority with conditional', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('end', 'end')],
        [
          edge('e1', 'start', 'a', { condition: 'context.x == 1', priority: 0 }),
          edge('e2', 'start', 'end', { isDefault: true, priority: 0 }),
          edge('e3', 'a', 'end'),
        ],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_EDGE_PRIORITY')).toBe(false);
    });
  });

  describe('semantic rules', () => {
    it('MISSING_EVENT_TYPE', () => {
      const w = workflow(
        [node('start', 'start'), node('r', 'receive-event'), node('end', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_EVENT_TYPE')).toBe(true);
    });

    it.each(['forever', 'PT0S', 'P0D', '-PT5M', 'P1M', 'PT'])('INVALID_LOOKBACK for %s', lookback => {
      const w = workflow(
        [node('start', 'start'), node('r', 'receive-event', { eventType: 't', lookback }), node('end', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_LOOKBACK')).toBe(true);
    });

    it.each(['run-start', 'none', 'PT10M', 'P1DT2H', 'PT0.5S'])('accepts lookback %s', lookback => {
      const w = workflow(
        [node('start', 'start'), node('r', 'receive-event', { eventType: 't', lookback }), node('end', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_LOOKBACK')).toBe(false);
    });

    it('MISSING_START_INPUTS', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_START_INPUTS')).toBe(true);
    });

    it('EMPTY_ACTION_INPUT_EXPRESSION when action input has empty expression', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test', inputs: { url: '', method: 'context.method' }, outputs: [] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'EMPTY_ACTION_INPUT_EXPRESSION')).toBe(true);
      expect(problems.filter(p => p.code === 'EMPTY_ACTION_INPUT_EXPRESSION')).toHaveLength(1);
    });

    it('no EMPTY_ACTION_INPUT_EXPRESSION when all expressions filled', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test', inputs: { url: 'context.url', method: 'context.method' }, outputs: [] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'EMPTY_ACTION_INPUT_EXPRESSION')).toBe(false);
    });

    it('EMPTY_TASK_INPUT_EXPRESSION when human task input has empty expression', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('t', 'human-task', { description: 'Do it', inputs: { score: '' }, outputs: [{ name: 'decision', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'EMPTY_TASK_INPUT_EXPRESSION')).toBe(true);
    });

    it('no EMPTY_TASK_INPUT_EXPRESSION when all expressions filled', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('t', 'human-task', { description: 'Do it', inputs: { score: 'context.score' }, outputs: [{ name: 'decision', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'EMPTY_TASK_INPUT_EXPRESSION')).toBe(false);
    });

    it('INVALID_TASK_BODY_EXPRESSION warning for a malformed or unterminated body', () => {
      for (const body of ["Hi ${'a' +=}", 'Hi ${context.name']) {
        const w = workflow(
          [
            node('start', 'start'),
            node('t', 'human-task', { body, description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
            node('end', 'end'),
          ],
          [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
        );
        const found = validateWorkflow(w).find(p => p.code === 'INVALID_TASK_BODY_EXPRESSION');
        expect(found?.severity).toBe('warning');
        expect(found?.nodeId).toBe('t');
      }
    });

    it('accepts a valid markdown body template', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { body: "## ${context.id}\n\n{braces} **${'x' += context.y}**", description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      const codes = validateWorkflow(w).map(p => p.code);
      expect(codes).not.toContain('INVALID_TASK_BODY_EXPRESSION');
      expect(codes).not.toContain('UNSUPPORTED_EXPRESSION_DIALECT');
    });

    it('warns about malformed and blank assignees only', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { assignees: ["'alice'", 'context.owner', "'a' +=", ' '], description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(validateWorkflow(w).filter(p => p.nodeId === 't').map(p => [p.severity, p.code])).toEqual([
        ['warning', 'INVALID_TASK_ASSIGNEE_EXPRESSION'], ['warning', 'EMPTY_TASK_ASSIGNEE'],
      ]);
    });

    it('INVALID_TASK_TITLE_EXPRESSION warning for malformed title', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { title: "'Review ' +=", description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      const found = validateWorkflow(w).find(p => p.code === 'INVALID_TASK_TITLE_EXPRESSION');
      expect(found?.severity).toBe('warning');
      expect(found?.nodeId).toBe('t');
    });

    it('accepts a concatenating title expression', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { title: "'Review ' += context.id", description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      const codes = validateWorkflow(w).map(p => p.code);
      expect(codes).not.toContain('INVALID_TASK_TITLE_EXPRESSION');
      expect(codes).not.toContain('UNSUPPORTED_EXPRESSION_DIALECT');
    });

    it('UNSUPPORTED_EXPRESSION_DIALECT for a title using engine-only syntax', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { title: "context.id.toUpperCase()", description: 'd', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'UNSUPPORTED_EXPRESSION_DIALECT')).toBe(true);
    });

    it('MISSING_TASK_DESCRIPTION for whitespace-only description', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('t', 'human-task', { description: '   ', outputs: [{ name: 'x', type: 'string', required: true }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_TASK_DESCRIPTION')).toBe(true);
    });

    it('rejects object match configs before checking duplicate receivers', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r1', 'receive-event', { eventType: 'deploy', match: { repo: 'a', branch: 'main' } }),
          node('r2', 'receive-event', { eventType: 'deploy', match: { branch: 'main', repo: 'a' } }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r1'), edge('e2', 'r1', 'end'), edge('e3', 'start', 'r2'), edge('e4', 'r2', 'end')],
      );
      expect(validateWorkflow(w)).toEqual(expect.arrayContaining([
        expect.objectContaining({ code: 'INVALID_MATCH_TYPE', severity: 'error', nodeId: 'r1' }),
        expect.objectContaining({ code: 'INVALID_MATCH_TYPE', severity: 'error', nodeId: 'r2' }),
      ]));
    });
  });

  describe('valid workflows', () => {
    it('valid workflow has no errors', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test' }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      const errors = validateWorkflow(w).filter(p => p.severity === 'error');
      expect(errors).toHaveLength(0);
    });
  });

  // ========================================================================
  // New validation rules
  // ========================================================================

  describe('workflow identity', () => {
    it('MISSING_WORKFLOW_ID when id is empty', () => {
      const w: Workflow = { id: '', name: 'Test', nodes: [node('start', 'start'), node('end', 'end')], edges: [edge('e1', 'start', 'end')] };
      expect(hasProblem(validateWorkflow(w), 'MISSING_WORKFLOW_ID')).toBe(true);
    });

    it('MISSING_WORKFLOW_NAME when name is empty', () => {
      const w: Workflow = { id: 'test', name: '', nodes: [node('start', 'start'), node('end', 'end')], edges: [edge('e1', 'start', 'end')] };
      expect(hasProblem(validateWorkflow(w), 'MISSING_WORKFLOW_NAME')).toBe(true);
    });
  });

  describe('empty workflow', () => {
    it('EMPTY_WORKFLOW when no nodes', () => {
      const w = workflow([], []);
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'EMPTY_WORKFLOW')).toBe(true);
      expect(hasProblem(problems, 'NO_START_NODE')).toBe(false);
      expect(hasProblem(problems, 'NO_END_NODE')).toBe(false);
    });
  });

  describe('node identity', () => {
    it('MISSING_NODE_ID when id is empty', () => {
      const w = workflow(
        [{ id: '', type: 'action' as const, name: 'A', config: { actionType: 'x' }, position: { x: 0, y: 0 } },
         node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_NODE_ID')).toBe(true);
    });

    it('MISSING_NODE_NAME when name is empty', () => {
      const w = workflow(
        [node('start', 'start'), { id: 'a', type: 'action' as const, name: '', config: { actionType: 'x' }, position: { x: 0, y: 0 } }, node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_NODE_NAME')).toBe(true);
    });
  });

  describe('edge identity', () => {
    it('MISSING_EDGE_ID when id is empty', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [{ id: '', source: 'start', target: 'end', priority: 0, isDefault: false }],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_EDGE_ID')).toBe(true);
    });
  });

  describe('self-loop edge', () => {
    it('SELF_LOOP_EDGE when source equals target', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'a'), edge('e3', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'SELF_LOOP_EDGE')).toBe(true);
    });
  });

  describe('duplicate edge', () => {
    it('DUPLICATE_EDGE when same source and target', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end'), edge('e2', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_EDGE')).toBe(true);
    });

    it('no DUPLICATE_EDGE when a timeout edge shares a target with a normal edge', () => {
      const w = workflow(
        [node('start', 'start'), node('recv', 'receive-event', { timeout: 'PT5M' }), node('work', 'end')],
        [
          edge('e0', 'start', 'recv'),
          edge('e1', 'recv', 'work', { isDefault: true }),
          edge('e2', 'recv', 'work', { isTimeout: true }),
        ],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_EDGE')).toBe(false);
    });

    it('no DUPLICATE_EDGE when the timeout edge comes first', () => {
      const w = workflow(
        [node('start', 'start'), node('recv', 'receive-event', { timeout: 'PT5M' }), node('work', 'end')],
        [
          edge('e0', 'start', 'recv'),
          edge('e1', 'recv', 'work', { isTimeout: true }),
          edge('e2', 'recv', 'work', { isDefault: true }),
        ],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_EDGE')).toBe(false);
    });

    it('DUPLICATE_EDGE still reported for two normal edges alongside a timeout edge', () => {
      const w = workflow(
        [node('start', 'start'), node('recv', 'receive-event', { timeout: 'PT5M' }), node('work', 'end')],
        [
          edge('e0', 'start', 'recv'),
          edge('e1', 'recv', 'work', { isTimeout: true }),
          edge('e2', 'recv', 'work', { isDefault: true }),
          edge('e3', 'recv', 'work'),
        ],
      );
      const dupes = validateWorkflow(w).filter(p => p.code === 'DUPLICATE_EDGE');
      expect(dupes.map(p => p.edgeId)).toEqual(['e3']);
    });
  });

  describe('action type value', () => {
    it('INVALID_ACTION_TYPE_VALUE when actionType is a number', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 42 }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_ACTION_TYPE_VALUE')).toBe(true);
    });

    it('INVALID_ACTION_TYPE_VALUE when actionType is blank', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: '  ' }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_ACTION_TYPE_VALUE')).toBe(true);
    });
  });

  describe('invalid inputs type', () => {
    it('INVALID_INPUTS_TYPE when inputs is a string', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'test', inputs: 'not-a-map' }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_INPUTS_TYPE')).toBe(true);
    });

    it('INVALID_INPUTS_TYPE when inputs is an array', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'test', inputs: ['a', 'b'] }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_INPUTS_TYPE')).toBe(true);
    });
  });

  describe('invalid outputs type', () => {
    it('INVALID_OUTPUTS_TYPE when outputs is a string', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'test', outputs: 'not-a-list' }), node('end', 'end')],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_OUTPUTS_TYPE')).toBe(true);
    });
  });

  describe('default edge with condition', () => {
    it('DEFAULT_EDGE_WITH_CONDITION', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { isDefault: true, condition: 'context.x == 1' })],
      );
      expect(hasProblem(validateWorkflow(w), 'DEFAULT_EDGE_WITH_CONDITION')).toBe(true);
    });
  });

  describe('single conditional edge', () => {
    it('SINGLE_CONDITIONAL_EDGE when only edge has condition', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { condition: 'context.x == 1' })],
      );
      expect(hasProblem(validateWorkflow(w), 'SINGLE_CONDITIONAL_EDGE')).toBe(true);
    });

    it('no SINGLE_CONDITIONAL_EDGE when edge is unconditional', () => {
      const w = workflow(
        [node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'SINGLE_CONDITIONAL_EDGE')).toBe(false);
    });
  });

  describe('redundant default edge', () => {
    const recv = () => node('r', 'receive-event', { eventType: 'payment', timeout: 'PT1H' });

    it('REDUNDANT_DEFAULT_EDGE on the edge when the only outgoing edge is an unconditional default', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { isDefault: true })],
      );
      const found = validateWorkflow(w).filter(p => p.code === 'REDUNDANT_DEFAULT_EDGE');
      expect(found).toHaveLength(1);
      expect(found[0].severity).toBe('warning');
      expect(found[0].edgeId).toBe('e1');
      expect(found[0].message).toBe(
        "Default edge is the node's only outgoing edge; a default is only needed as the fallback for conditional edges.");
    });

    it('no REDUNDANT_DEFAULT_EDGE when the only default edge has a condition', () => {
      const w = workflow(
        [node('start', 'start'), node('end', 'end')],
        [edge('e1', 'start', 'end', { isDefault: true, condition: 'context.x == 1' })],
      );
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'REDUNDANT_DEFAULT_EDGE')).toBe(false);
      expect(hasProblem(problems, 'DEFAULT_EDGE_WITH_CONDITION')).toBe(true);
    });

    it('no REDUNDANT_DEFAULT_EDGE when the default is a fallback for other edges', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'end'), node('b', 'end')],
        [edge('e1', 'start', 'a', { condition: 'context.x == 1' }), edge('e2', 'start', 'b', { isDefault: true })],
      );
      expect(hasProblem(validateWorkflow(w), 'REDUNDANT_DEFAULT_EDGE')).toBe(false);
    });

    it('no REDUNDANT_DEFAULT_EDGE for a single non-default edge', () => {
      const w = workflow([node('start', 'start'), node('end', 'end')], [edge('e1', 'start', 'end')]);
      expect(hasProblem(validateWorkflow(w), 'REDUNDANT_DEFAULT_EDGE')).toBe(false);
    });

    it('timeout edges do not count as outgoing edges', () => {
      const w = workflow(
        [node('start', 'start'), recv(), node('done', 'end'), node('expired', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'done', { isDefault: true }),
          edge('t', 'r', 'expired', { isTimeout: true })],
      );
      const found = validateWorkflow(w).filter(p => p.code === 'REDUNDANT_DEFAULT_EDGE');
      expect(found.map(p => p.edgeId)).toEqual(['e2']);
    });

    it('never flags a timeout edge', () => {
      const w = workflow(
        [node('start', 'start'), recv(), node('done', 'end'), node('expired', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'done'),
          edge('t', 'r', 'expired', { isTimeout: true, isDefault: true })],
      );
      expect(hasProblem(validateWorkflow(w), 'REDUNDANT_DEFAULT_EDGE')).toBe(false);
    });
  });

  describe('invalid event type value', () => {
    it('INVALID_EVENT_TYPE_VALUE when eventType is a number', () => {
      const w = workflow(
        [node('start', 'start'), node('r', 'receive-event', { eventType: 42 }), node('end', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_EVENT_TYPE_VALUE')).toBe(true);
    });

    it('INVALID_EVENT_TYPE_VALUE when eventType is blank', () => {
      const w = workflow(
        [node('start', 'start'), node('r', 'receive-event', { eventType: '  ' }), node('end', 'end')],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_EVENT_TYPE_VALUE')).toBe(true);
    });
  });

  describe('invalid wait duration', () => {
    it('INVALID_WAIT_DURATION when duration is not ISO 8601', () => {
      const w = workflow(
        [node('start', 'start'), node('w', 'wait', { duration: '30 minutes' }), node('end', 'end')],
        [edge('e1', 'start', 'w'), edge('e2', 'w', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_WAIT_DURATION')).toBe(true);
    });

    it('no INVALID_WAIT_DURATION for valid ISO 8601', () => {
      const w = workflow(
        [node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
         node('w', 'wait', { duration: 'PT30M' }), node('end', 'end')],
        [edge('e1', 'start', 'w'), edge('e2', 'w', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_WAIT_DURATION')).toBe(false);
    });
  });

  describe('input definition validation', () => {
    it('INVALID_INPUT_DEFINITION when input has no name', () => {
      const w = workflow(
        [node('start', 'start', { inputs: [{ type: 'string', required: true }] }), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_INPUT_DEFINITION')).toBe(true);
    });

    it('INVALID_INPUT_DEFINITION when input name is blank', () => {
      const w = workflow(
        [node('start', 'start', { inputs: [{ name: '  ', type: 'string', required: true }] }), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_INPUT_DEFINITION')).toBe(true);
    });
  });

  describe('duplicate input name', () => {
    it('DUPLICATE_INPUT_NAME when start has duplicate inputs', () => {
      const w = workflow(
        [node('start', 'start', { inputs: [
          { name: 'x', type: 'string', required: true },
          { name: 'x', type: 'number', required: false },
        ] }), node('end', 'end')],
        [edge('e1', 'start', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_INPUT_NAME')).toBe(true);
    });
  });

  describe('start input default value', () => {
    function startWith(inputs: unknown[]): Workflow {
      return workflow([node('start', 'start', { inputs }), node('end', 'end')], [edge('e1', 'start', 'end')]);
    }

    it('DEFAULT_VALUE_TYPE_MISMATCH when a start input default does not match its type', () => {
      const problems = validateWorkflow(startWith([{ name: 'n', type: 'number', defaultValue: 'abc' }]));
      const p = problems.find(x => x.code === 'DEFAULT_VALUE_TYPE_MISMATCH');
      expect(p?.message).toBe('Input "n" default value does not match declared type "number"');
      expect(p?.nodeId).toBe('start');
    });

    it('treats an untyped start input as string', () => {
      expect(hasProblem(validateWorkflow(startWith([{ name: 's', defaultValue: 5 }])),
        'DEFAULT_VALUE_TYPE_MISMATCH')).toBe(true);
    });

    it('no DEFAULT_VALUE_TYPE_MISMATCH when start input defaults match their types', () => {
      const w = startWith([
        { name: 'a', type: 'string', defaultValue: 'x' },
        { name: 'b', type: 'number', defaultValue: 0 },
        { name: 'c', type: 'boolean', defaultValue: false },
        { name: 'd', type: 'object', defaultValue: { k: 1 } },
        { name: 'e', type: 'string', defaultValue: null },
      ]);
      expect(hasProblem(validateWorkflow(w), 'DEFAULT_VALUE_TYPE_MISMATCH')).toBe(false);
    });
  });

  describe('duplicate output name', () => {
    it('DUPLICATE_OUTPUT_NAME on action node', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test', outputs: [
            { name: 'result', type: 'string', required: true },
            { name: 'result', type: 'number', required: false },
          ] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_OUTPUT_NAME')).toBe(true);
    });

    it('DUPLICATE_OUTPUT_NAME on human task node', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('t', 'human-task', { description: 'Do it', outputs: [
            { name: 'decision', type: 'string', required: true },
            { name: 'decision', type: 'boolean', required: false },
          ] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_OUTPUT_NAME')).toBe(true);
    });

    it('DUPLICATE_OUTPUT_NAME when a contextKey alias collides with another output', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test', outputs: [
            { name: 'result', type: 'string', required: true },
            { name: 'other', type: 'number', required: false, contextKey: 'result' },
          ] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_OUTPUT_NAME')).toBe(true);
    });

    it('no DUPLICATE_OUTPUT_NAME when contextKeys are distinct', () => {
      const w = workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('a', 'action', { actionType: 'test', outputs: [
            { name: 'result', type: 'string', required: true, contextKey: 'firstResult' },
            { name: 'result', type: 'number', required: false, contextKey: 'secondResult' },
          ] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'a'), edge('e2', 'a', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_OUTPUT_NAME')).toBe(false);
    });
  });

  describe('receive-event output mappings', () => {
    it('MISSING_OUTPUT_CONTEXT_KEY when a mapping has no contextKey', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', { eventType: 'order.created', outputs: [{ expression: 'event.id' }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_OUTPUT_CONTEXT_KEY')).toBe(true);
    });

    it('MISSING_OUTPUT_EXPRESSION when a mapping has no expression', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', { eventType: 'order.created', outputs: [{ contextKey: 'orderId' }] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_OUTPUT_EXPRESSION')).toBe(true);
    });

    const keyed = (correlationKey: unknown) => workflow(
      [
        node('start', 'start'),
        node('r', 'receive-event', { eventType: 'order.created', correlationKey } as never),
        node('end', 'end'),
      ],
      [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
    );

    it('accepts a complete correlationKey', () => {
      const problems = validateWorkflow(keyed({ subscriptionKey: 'context.orderId', eventKey: 'event.data.orderId' }));
      expect(problems.some(p => p.code.includes('CORRELATION'))).toBe(false);
    });

    it('MISSING_CORRELATION_KEY_EXPRESSION when an expression is absent', () => {
      expect(hasProblem(validateWorkflow(keyed({ subscriptionKey: 'context.orderId' })),
        'MISSING_CORRELATION_KEY_EXPRESSION')).toBe(true);
    });

    it('INVALID_CORRELATION_KEY_EXPRESSION when an expression does not parse', () => {
      expect(hasProblem(validateWorkflow(keyed({ subscriptionKey: '(((unbalanced', eventKey: 'event.id' })),
        'INVALID_CORRELATION_KEY_EXPRESSION')).toBe(true);
    });

    it('INVALID_CORRELATION_KEY when correlationKey is not an object', () => {
      expect(hasProblem(validateWorkflow(keyed('context.orderId')), 'INVALID_CORRELATION_KEY')).toBe(true);
    });

    it('INVALID_OUTPUT_EXPRESSION when a mapping\'s expression is not valid EL', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [{ contextKey: 'orderId', expression: '(((unbalanced' }],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_OUTPUT_EXPRESSION')).toBe(true);
    });

    it('DUPLICATE_OUTPUT_NAME when two mappings on the same node share a contextKey', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [
              { contextKey: 'orderId', expression: 'event.id' },
              { contextKey: 'orderId', expression: 'event.otherId' },
            ],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'DUPLICATE_OUTPUT_NAME')).toBe(true);
    });

    it('no output-mapping problems for a valid mapping', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [{ contextKey: 'orderId', expression: 'event.id' }],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'MISSING_OUTPUT_CONTEXT_KEY')).toBe(false);
      expect(hasProblem(problems, 'MISSING_OUTPUT_EXPRESSION')).toBe(false);
      expect(hasProblem(problems, 'INVALID_OUTPUT_EXPRESSION')).toBe(false);
      expect(hasProblem(problems, 'DUPLICATE_OUTPUT_NAME')).toBe(false);
    });

    it('INVALID_OUTPUT_EXPRESSION for a malformed expression that is delimiter-balanced', () => {
      // Balanced parens/brackets/quotes but not valid EL syntax — must be caught by real
      // syntax parsing, not the delimiter-balance heuristic used for the pre-existing (and
      // out-of-scope) edge-condition check.
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [{ contextKey: 'orderId', expression: 'event. .id !!!' }],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'INVALID_OUTPUT_EXPRESSION')).toBe(true);
    });

    it('MISSING_OUTPUT_CONTEXT_KEY when contextKey is not a string', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [{ contextKey: 42, expression: 'event.id' }],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_OUTPUT_CONTEXT_KEY')).toBe(true);
    });

    it('MISSING_OUTPUT_EXPRESSION when expression is not a string', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', {
            eventType: 'order.created',
            outputs: [{ contextKey: 'answer', expression: 42 }],
          }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_OUTPUT_EXPRESSION')).toBe(true);
    });

    it('MISSING_OUTPUT_CONTEXT_KEY when a mapping entry is not an object', () => {
      const w = workflow(
        [
          node('start', 'start'),
          node('r', 'receive-event', { eventType: 'order.created', outputs: [null] }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 'r'), edge('e2', 'r', 'end')],
      );
      expect(hasProblem(validateWorkflow(w), 'MISSING_OUTPUT_CONTEXT_KEY')).toBe(true);
    });
  });

  describe('human-task output metadata', () => {
    function humanTask(outputs: unknown[]): Workflow {
      return workflow(
        [
          node('start', 'start', { inputs: [{ name: 'x', type: 'string', required: true }] }),
          node('t', 'human-task', { description: 'Do it', outputs }),
          node('end', 'end'),
        ],
        [edge('e1', 'start', 't'), edge('e2', 't', 'end')],
      );
    }

    it('SELECT_MISSING_OPTIONS when select widget has no options', () => {
      const w = humanTask([{ name: 'choice', type: 'string', widget: 'select' }]);
      expect(hasProblem(validateWorkflow(w), 'SELECT_MISSING_OPTIONS')).toBe(true);
    });

    it('no SELECT_MISSING_OPTIONS when select widget has options', () => {
      const w = humanTask([{ name: 'choice', type: 'string', widget: 'select', options: [{ label: 'A', value: 'a' }] }]);
      expect(hasProblem(validateWorkflow(w), 'SELECT_MISSING_OPTIONS')).toBe(false);
    });

    it('MALFORMED_OUTPUT_OPTION when an option has no value', () => {
      const w = humanTask([{ name: 'choice', type: 'string', widget: 'select', options: [{ label: 'A' }] }]);
      expect(hasProblem(validateWorkflow(w), 'MALFORMED_OUTPUT_OPTION')).toBe(true);
    });

    it('WIDGET_TYPE_MISMATCH when widget set on a non-string type', () => {
      const w = humanTask([{ name: 'n', type: 'number', widget: 'select', options: [{ label: 'A', value: 'a' }] }]);
      expect(hasProblem(validateWorkflow(w), 'WIDGET_TYPE_MISMATCH')).toBe(true);
    });

    it('DEFAULT_VALUE_TYPE_MISMATCH when default does not match type', () => {
      const w = humanTask([{ name: 'n', type: 'number', defaultValue: 'not-a-number' }]);
      expect(hasProblem(validateWorkflow(w), 'DEFAULT_VALUE_TYPE_MISMATCH')).toBe(true);
    });

    it('no DEFAULT_VALUE_TYPE_MISMATCH when default matches type', () => {
      const w = humanTask([{ name: 'n', type: 'number', defaultValue: 42 }]);
      expect(hasProblem(validateWorkflow(w), 'DEFAULT_VALUE_TYPE_MISMATCH')).toBe(false);
    });

    it('minimal output (name/type/required only) produces no metadata warnings', () => {
      const w = humanTask([{ name: 'decision', type: 'string', required: true }]);
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'SELECT_MISSING_OPTIONS')).toBe(false);
      expect(hasProblem(problems, 'MALFORMED_OUTPUT_OPTION')).toBe(false);
      expect(hasProblem(problems, 'WIDGET_TYPE_MISMATCH')).toBe(false);
      expect(hasProblem(problems, 'DEFAULT_VALUE_TYPE_MISMATCH')).toBe(false);
    });
  });

  describe('parallel structure', () => {
    // start -> f(fork) -> a, b ; a -> j, b -> j ; j -> end
    function wellFormedForkJoin(): Workflow {
      return workflow(
        [node('start', 'start'), node('f', 'wait'), node('a', 'action', { actionType: 'x' }), node('b', 'action', { actionType: 'y' }),
          node('j', 'wait'), node('end', 'end')],
        [edge('s', 'start', 'f'), edge('fa', 'f', 'a'), edge('fb', 'f', 'b'),
          edge('aj', 'a', 'j'), edge('bj', 'b', 'j'), edge('je', 'j', 'end')],
      );
    }

    it('no longer emits the retired UNCONDITIONAL_MULTIPLE_EDGES warning', () => {
      expect(hasProblem(validateWorkflow(wellFormedForkJoin()), 'UNCONDITIONAL_MULTIPLE_EDGES'))
        .toBe(false);
    });

    it('a well-formed structured fork/join produces no parallel-structure errors', () => {
      const problems = validateWorkflow(wellFormedForkJoin());
      expect(hasProblem(problems, 'MIXED_FORK_EDGES')).toBe(false);
      expect(hasProblem(problems, 'FORK_WITHOUT_JOIN')).toBe(false);
      expect(hasProblem(problems, 'PARALLEL_BRANCH_REACHES_END')).toBe(false);
    });

    it('MIXED_FORK_EDGES when a node mixes unconditional and conditional edges', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'end'), node('b', 'end')],
        [edge('ea', 'start', 'a'), edge('eb', 'start', 'b', { condition: 'context.x == 1' })],
      );
      expect(hasProblem(validateWorkflow(w), 'MIXED_FORK_EDGES')).toBe(true);
    });

    it('PARALLEL_BRANCH_REACHES_END when a branch can hit END before the join', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('b', 'action', { actionType: 'y' }),
          node('j', 'wait'), node('end1', 'end'), node('end2', 'end')],
        [edge('fa', 'start', 'a'), edge('fb', 'start', 'b'),
          edge('aj', 'a', 'j'), edge('be', 'b', 'end2'), edge('je', 'j', 'end1')],
      );
      expect(hasProblem(validateWorkflow(w), 'PARALLEL_BRANCH_REACHES_END')).toBe(true);
    });

    it('skips parallel analysis when there are edge-reference errors', () => {
      const w = workflow(
        [node('start', 'start'), node('a', 'action', { actionType: 'x' }), node('end', 'end')],
        [edge('fa', 'start', 'a'), edge('fb', 'start', 'nonexistent'), edge('ae', 'a', 'end')],
      );
      const problems = validateWorkflow(w);
      expect(hasProblem(problems, 'INVALID_EDGE_TARGET')).toBe(true);
      // With a dangling target the graph is unsafe to traverse; no parallel-structure errors are added.
      expect(hasProblem(problems, 'FORK_WITHOUT_JOIN')).toBe(false);
      expect(hasProblem(problems, 'PARALLEL_BRANCH_REACHES_END')).toBe(false);
    });
  });
});
