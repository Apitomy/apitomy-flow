import { describe, it, expect } from 'vitest';
import type { WorkflowNode } from '../types/workflow.ts';
import type { HistoryEntry } from '../types/instance.ts';
import { humanTaskSummary, parkedAssignees } from './humanTaskSummary.ts';

function node(type: WorkflowNode['type'], config: Record<string, unknown> = {}): WorkflowNode {
  return { id: 'n', type, name: 'Review Task', config, position: { x: 0, y: 0 } } as WorkflowNode;
}

function visit(extra: Partial<HistoryEntry> = {}): HistoryEntry {
  return { nodeId: 'n', nodeName: 'Review Task', enteredOn: '2026-01-01T00:00:00Z', ...extra };
}

describe('humanTaskSummary', () => {
  it('shows the recorded title and the description', () => {
    expect(humanTaskSummary(node('human-task', { description: 'Check it' }), visit({ title: 'Review A-1' })))
      .toEqual({ title: 'Review A-1', description: 'Check it' });
  });

  it('falls back to the node name for history recorded without a title', () => {
    expect(humanTaskSummary(node('human-task'), visit())).toEqual({ title: 'Review Task' });
  });

  it('omits the title when the node was not visited, and a blank description', () => {
    expect(humanTaskSummary(node('human-task', { description: '  ' }), null)).toEqual({});
  });

  it('returns null for other node types', () => {
    expect(humanTaskSummary(node('action'), visit())).toBeNull();
  });

  it('includes the body recorded on the visit as raw text', () => {
    expect(humanTaskSummary(node('human-task', { body: '## ${context.id}' }), visit({ title: 'T', body: '## A-1' })))
      .toEqual({ title: 'T', body: '## A-1' });
  });

  it('omits the body when the visit recorded none or the node was not visited', () => {
    expect(humanTaskSummary(node('human-task', { body: 'x' }), visit({ title: 'T' }))).toEqual({ title: 'T' });
    expect(humanTaskSummary(node('human-task', { body: 'x' }), null)).toEqual({});
  });

  it('includes recorded assignees and omits an empty list', () => {
    expect(humanTaskSummary(node('human-task'), visit({ title: 'T', assignees: ['alice'] })))
      .toEqual({ title: 'T', assignees: ['alice'] });
    expect(humanTaskSummary(node('human-task'), visit({ title: 'T', assignees: [] }))).toEqual({ title: 'T' });
  });
});

describe('parkedAssignees', () => {
  it('uses open visits of active nodes only, combining branches without repeats', () => {
    const history = [
      visit({ assignees: ['old'], completedOn: '2026-01-02T00:00:00Z' }),
      visit({ assignees: ['alice', 'bob'], branchId: 'root.0' }),
      visit({ assignees: ['bob', 'carol'], branchId: 'root.1' }),
      visit({ nodeId: 'inactive', assignees: ['dave'] }),
      visit({ nodeId: 'unassigned' }),
    ];
    expect([...parkedAssignees(history, new Set(['n', 'unassigned']))]).toEqual([['n', ['alice', 'bob', 'carol']]]);
  });
});
