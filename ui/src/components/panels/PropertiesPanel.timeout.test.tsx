import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { ReactFlowProvider, type NodeProps } from '@xyflow/react';
import { PropertiesPanel } from './PropertiesPanel.tsx';
import { HumanTaskNode } from '../nodes/HumanTaskNode.tsx';
import { toReactFlowNodes } from '../../utils/conversion.ts';
import { type WorkflowNode } from '../../types/workflow.ts';

// PatternFly's CommonJS CSS requires cannot run in the project's Node-only Vitest environment.
vi.mock('@patternfly/react-core', () => ({}));
vi.mock('@patternfly/react-icons', () => ({ UserIcon: () => null, OutlinedClockIcon: () => null }));

function task(timeout?: string) {
  const node: WorkflowNode = { id: 't', type: 'human-task', name: 'Review', config: { timeout }, position: { x: 0, y: 0 } };
  return toReactFlowNodes([node])[0];
}

function panel(timeout?: string): string {
  return renderToStaticMarkup(<PropertiesPanel selectedNode={task(timeout)}
    onNodeChange={() => {}} onNodeIdChange={() => {}} onEdgeChange={() => {}} />);
}

function canvasNode(timeout?: string): string {
  const props = { id: 't', data: task(timeout).data, selected: false } as unknown as NodeProps;
  return renderToStaticMarkup(<ReactFlowProvider><HumanTaskNode {...props} /></ReactFlowProvider>);
}

describe('human-task timeout editing', () => {
  it('shows the authored timeout and the port hint in the properties panel', () => {
    expect(panel('PT4H')).toContain('value="PT4H"');
    expect(panel('PT4H')).toContain('when nobody completes the task in time');
    expect(panel()).toContain('Timeout (ISO 8601, optional)');
    expect(panel()).not.toContain('when nobody completes the task in time');
  });

  it('shows a timeout port on the canvas node only when a timeout is set', () => {
    expect(canvasNode('PT4H')).toContain('data-handleid="timeout"');
    expect(canvasNode('PT4H')).toContain('PT4H');
    expect(canvasNode()).not.toContain('data-handleid="timeout"');
  });
});
