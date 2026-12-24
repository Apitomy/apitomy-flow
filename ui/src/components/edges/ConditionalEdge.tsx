import { useCallback, useMemo } from 'react';
import {
  BaseEdge, EdgeLabelRenderer, getBezierPath, useEdgesStore, useNodesStore, useShallow,
  type EdgeProps, type EdgesStore, type NodesStore,
} from '@xyflow/react';
import { isLoopBack, loopBackPath } from './loopBackRouting.ts';
import { computeLaneY, edgeTopology, parseEdgeTopology } from './loopBackLane.ts';
import { fieldText } from '../../utils/malformed.ts';
import { resolveEdgeStyle, type SimEdgeStyle } from './edgeStyle.ts';
import './ConditionalEdge.css';

/** Per-simulation-outcome stroke styling for the edge, keyed by the transient `data.simState`. */
const SIM_EDGE_STYLE: Record<string, SimEdgeStyle | undefined> = {
  matched: { stroke: 'var(--flow-status-success, #3e8635)', strokeWidth: 3 },
  true: { stroke: 'var(--flow-status-success, #3e8635)', strokeWidth: 2.5 },
  false: { stroke: 'var(--flow-status-danger, #c9190b)', strokeWidth: 1.5, opacity: 0.6, strokeDasharray: '4 3' },
  skipped: { opacity: 0.25 },
  error: { stroke: 'var(--flow-status-danger, #c9190b)', strokeWidth: 2.5 },
};

const NO_EDGES: string[] = [];

export function ConditionalEdge({
  id, source, target, sourceX, sourceY, targetX, targetY,
  sourcePosition, targetPosition, data, style, markerEnd, selected,
}: EdgeProps) {
  const loopBack = isLoopBack(sourceX, targetX);
  // Only loop-back edges subscribe, and only to derived values, so forward edges never re-render on
  // unrelated node moves. Nodes and edges live in separate stores (React Flow 13): the edge
  // subscription is a shallow-compared topology so selecting or restyling an edge is not a change.
  const topology = useEdgesStore(useShallow(
    (s: EdgesStore) => (loopBack ? edgeTopology(s.edges) : NO_EDGES),
  ));
  const laneEdges = useMemo(() => parseEdgeTopology(topology), [topology]);
  const laneY = useNodesStore(useCallback(
    (s: NodesStore) => (loopBack
      ? computeLaneY(s.nodeLookup, laneEdges, id, source, target, sourceY, targetY) : 0),
    [loopBack, laneEdges, id, source, target, sourceY, targetY],
  ));
  const [edgePath, labelX, labelY] = loopBack
    ? loopBackPath(sourceX, sourceY, targetX, targetY, laneY)
    : getBezierPath({
      sourceX, sourceY, sourcePosition,
      targetX, targetY, targetPosition,
    });

  const condition = fieldText(data?.condition);
  const isDefault = data?.isDefault as boolean | undefined;
  const isTimeout = data?.isTimeout as boolean | undefined;
  const label = fieldText(data?.label);
  // Transient routing outcome written by the editor during a simulation run. It is never
  // persisted (toWorkflowEdges only saves condition/priority/isDefault/label).
  const simState = data?.simState as
    | 'matched' | 'true' | 'false' | 'skipped' | 'error' | undefined;

  const displayText = label || (isTimeout ? 'timeout' : isDefault ? 'default' : condition);
  const badgeClass = [loopBack ? 'is-loop-back' : '', isDefault ? 'is-default' : '', isTimeout ? 'is-timeout' : '', simState ? `sim-${simState}` : '']
    .filter(Boolean)
    .join(' ');

  const simStroke = SIM_EDGE_STYLE[simState ?? ''];
  const edgeStyle = resolveEdgeStyle({ hostStyle: style, sim: simStroke, selected, loopBack, isTimeout });
  // The shared default arrowhead is grey; give coloured lines a matching arrowhead.
  const markerColor = typeof edgeStyle.stroke === 'string' ? edgeStyle.stroke : undefined;
  const markerId = `flow-edge-arrow-${id}`;

  return (
    <>
      {markerColor && (
        <defs>
          <marker
            id={markerId}
            viewBox="-10 -10 20 20"
            markerWidth="12.5"
            markerHeight="12.5"
            orient="auto-start-reverse"
            refX="0"
            refY="0"
          >
            <polyline
              style={{ stroke: markerColor, fill: markerColor, strokeWidth: 1 }}
              strokeLinecap="round"
              strokeLinejoin="round"
              points="-5,-4 0,0 -5,4 -5,-4"
            />
          </marker>
        </defs>
      )}
      <BaseEdge
        id={id}
        path={edgePath}
        style={edgeStyle}
        markerEnd={markerColor ? `url(#${markerId})` : markerEnd}
      />
      {(displayText || loopBack) && (
        <EdgeLabelRenderer>
          <div
            className={`edge-condition-badge ${badgeClass}`}
            style={{
              position: 'absolute',
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
              pointerEvents: 'all',
            }}
          >
            {loopBack && (
              <span className="edge-loop-icon" role="img" aria-label="Loops back" title="Loops back to an earlier step">
                ↻
              </span>
            )}
            {loopBack && displayText ? <span className="edge-badge-text">{displayText}</span> : displayText}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
