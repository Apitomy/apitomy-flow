import { Handle, Position } from '@xyflow/react';
import { OutlinedClockIcon } from '@patternfly/react-icons';
import { TIMEOUT_HANDLE } from '../../utils/conversion.ts';

interface TimeoutPortProps {
  /** The node's authored ISO-8601 timeout; nothing is rendered when it is absent or blank. */
  timeout?: string | null;
  /** The node's CSS class, used as the prefix of the port's element classes. */
  classPrefix: string;
}

/**
 * Timeout text plus an extra bottom `timeout` source port. Edges drawn from the port become the node's
 * timeout edge (`isTimeout: true`).
 */
export function TimeoutPort({ timeout, classPrefix }: TimeoutPortProps) {
  if (!timeout) return null;
  return (
    <>
      <span className={`${classPrefix}__timeout`} title="Timeout"><OutlinedClockIcon /> {timeout}</span>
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
