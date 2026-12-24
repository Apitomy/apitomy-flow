import { Handle, Position, useNodeConnections } from '@xyflow/react';
import { OutlinedClockIcon } from '@patternfly/react-icons';
import { TIMEOUT_HANDLE } from '../../utils/conversion.ts';
import { fieldText } from '../../utils/malformed.ts';

interface TimeoutPortProps {
  /** The canvas id of the node that owns the port. */
  nodeId: string;
  /** The node's authored ISO-8601 timeout; no text is rendered when it is absent or blank. */
  timeout?: string | null;
  /** The node's CSS class, used as the prefix of the port's element classes. */
  classPrefix: string;
}

/**
 * Timeout text plus an extra bottom `timeout` source port. Edges drawn from the port become the node's
 * timeout edge (`isTimeout: true`). A connected port stays when the timeout is cleared: ReactFlow does not
 * draw an edge whose port is missing, and the author must still be able to select and delete that edge.
 */
export function TimeoutPort({ nodeId, timeout: authoredTimeout, classPrefix }: TimeoutPortProps) {
  const timeout = fieldText(authoredTimeout);
  // The hook throws without an id, which malformed nodes may lack; no edge can be connected to those.
  const connected = useNodeConnections({ id: nodeId || ' ', handleType: 'source', handleId: TIMEOUT_HANDLE }).length > 0;
  if (!timeout && !connected) return null;
  return (
    <>
      {timeout && <span className={`${classPrefix}__timeout`} title={`Timeout: ${timeout}`}><OutlinedClockIcon /> {timeout}</span>}
      <Handle
        type="source"
        id={TIMEOUT_HANDLE}
        position={Position.Bottom}
        className={`${classPrefix}__timeout-handle`}
        title="Timeout path"
      />
    </>
  );
}
