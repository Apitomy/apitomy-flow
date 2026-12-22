import { Handle, Position, type NodeProps } from '@xyflow/react';
import { UserIcon } from '@patternfly/react-icons';
import { type FlowNodeData } from '../../utils/conversion.ts';
import './HumanTaskNode.css';

export function HumanTaskNode({ data, selected }: NodeProps) {
  const nodeData = data as FlowNodeData;
  const assignees = nodeData.assignees?.join(', ');

  return (
    <div className={`flow-node-human-task ${selected ? 'selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <UserIcon />
      <span>{nodeData.name}</span>
      {assignees && (
        <span className="flow-node-human-task__assignees" title={`Assigned to ${assignees}`}>{assignees}</span>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
