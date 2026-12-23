import { Handle, Position, type NodeProps } from '@xyflow/react';
import { EnvelopeIcon } from '@patternfly/react-icons';
import { type FlowNodeData } from '../../utils/conversion.ts';
import { TimeoutPort } from './TimeoutPort.tsx';
import './ReceiveEventNode.css';

/**
 * Receive-event node. When `config.timeout` is set, an extra bottom `timeout` source port is shown;
 * edges drawn from it become the node's timeout edge (`isTimeout: true`).
 */
export function ReceiveEventNode({ id, data, selected }: NodeProps) {
  const nodeData = data as FlowNodeData;
  const timeout = nodeData.nodeType === 'receive-event' ? nodeData.config.timeout : undefined;

  return (
    <div className={`flow-node-receive-event ${selected ? 'selected' : ''}`}>
      <Handle type="target" position={Position.Left} />
      <EnvelopeIcon />
      <span>{nodeData.name}</span>
      <Handle type="source" position={Position.Right} />
      <TimeoutPort nodeId={id} timeout={timeout} classPrefix="flow-node-receive-event" />
    </div>
  );
}
