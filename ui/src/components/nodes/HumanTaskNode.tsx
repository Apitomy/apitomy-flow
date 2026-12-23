import { Handle, Position, type NodeProps } from '@xyflow/react';
import { UserIcon } from '@patternfly/react-icons';
import { type FlowNodeData } from '../../utils/conversion.ts';
import { TimeoutPort } from './TimeoutPort.tsx';
import './HumanTaskNode.css';

/**
 * Human-task node. When `config.timeout` is set, an extra bottom `timeout` source port is shown;
 * edges drawn from it become the node's timeout edge (`isTimeout: true`).
 */
export function HumanTaskNode({ id, data, selected }: NodeProps) {
  const nodeData = data as FlowNodeData;
  const assignees = nodeData.assignees?.join(', ');
  const timeout = nodeData.nodeType === 'human-task' ? nodeData.config.timeout : undefined;

  return (
    <div className={`flow-node-human-task ${selected ? 'selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <UserIcon />
      <span>{nodeData.name}</span>
      {assignees && (
        <span className="flow-node-human-task__assignees" title={`Assigned to ${assignees}`}>{assignees}</span>
      )}
      <Handle type="source" position={Position.Right} />
      <TimeoutPort nodeId={id} timeout={timeout} classPrefix="flow-node-human-task" />
    </div>
  );
}
