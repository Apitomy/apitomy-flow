import { useMemo, useState, useCallback, useRef } from 'react';
import { ReactFlow, Background, Controls, ReactFlowProvider, type Node } from '@xyflow/react';
import { AngleDoubleRightIcon, AngleDoubleLeftIcon } from '@patternfly/react-icons';
import { type HistoryEntry, type InstanceStatus } from '../types/instance.ts';
import { type Workflow } from '../types/workflow.ts';
import { type ActionTypeProvider } from '../types/spi.ts';
import { useActionTypeCatalog } from '../hooks/useActionTypeCatalog.ts';
import { actionAppearanceByNodeId } from '../utils/actionAppearance.ts';
import { type WorkflowInstance } from '../types/instance.ts';
import { toReactFlowNodes, toReactFlowEdges } from '../utils/conversion.ts';
import { withNodeDefaults } from '../utils/nodeDefaults.ts';
import { fieldText, objectsOf } from '../utils/malformed.ts';
import { nodeVisits, nodeVisitsByBranch, type NodeBranchVisits } from '../utils/nodeHistory.ts';
import { getNodeDefinition } from '../utils/nodeDefinition.ts';
import { nodeInputRows } from '../utils/nodeInputs.ts';
import { humanTaskSummary, parkedAssignees } from '../utils/humanTaskSummary.ts';
import { getNodeStatusBadge } from '../utils/nodeStatus.ts';
import { activeNodeIds, activeEdgeIds, traversedEdgeIds, parallelRole } from '../utils/parallelView.ts';
import { analyzeParallelRegions } from '../simulation/parallelRegions.ts';
import { type FlowTheme } from './WorkflowEditor.tsx';
import { nodeTypes } from './nodes/nodeTypes.ts';
import { edgeTypes } from './edges/edgeTypes.ts';
import { NodeActionMenu } from './NodeActionMenu.tsx';
import { ValueDisplay } from './common/ValueDisplay.tsx';
import { needsLayout, layoutWorkflow } from '../layout/layoutWorkflow.ts';
import { isNodeSelected } from './selectedNodeState.ts';
import './theme.css';
import './WorkflowViewer.css';

/**
 * A host-contributed action shown in a node's right-click context menu.
 */
export interface WorkflowViewerNodeMenuItem {
  /** Stable identifier, used as the React key. */
  id: string;
  /** Text displayed for the menu item. */
  label: string;
  /** Optional leading icon rendered before the label. */
  icon?: React.ReactNode;
  /** When true, the item is rendered using the danger (destructive) style. */
  danger?: boolean;
  /** Invoked with the clicked node's id when the item is selected. */
  onSelect: (nodeId: string) => void;
}

export interface WorkflowViewerProps {
  workflow: Workflow;
  instance: WorkflowInstance;
  theme?: FlowTheme;
  /**
   * Host-contributed actions for a node's right-click context menu. Provide a
   * static array, or a function to compute items per node (e.g. only offer
   * "Open trace" for nodes that ran). When omitted or resolving to an empty
   * list, no custom menu opens and the browser default is left untouched.
   */
  nodeContextMenuItems?:
    | WorkflowViewerNodeMenuItem[]
    | ((nodeId: string) => WorkflowViewerNodeMenuItem[]);
  /**
   * The Action Type catalog, used for Action node icons and colors. Pass the same value as the editor's
   * `spi.actionTypes` so both components render action types identically.
   */
  actionTypes?: ActionTypeProvider;
}

function WorkflowViewerInner({ workflow, instance, theme = 'light', nodeContextMenuItems, actionTypes }: WorkflowViewerProps) {
  const visitedNodeIds = useMemo(
    () => new Set(instance.history.map(h => h.nodeId)),
    [instance.history],
  );

  // Hosts may pass nodes without a name or config, or malformed elements, which are left out. Keyed on the node
  // and edge arrays so their identity stays stable.
  const workflowNodes = useMemo(() => withNodeDefaults(objectsOf(workflow.nodes)), [workflow.nodes]);
  const workflowEdges = useMemo(() => objectsOf(workflow.edges), [workflow.edges]);

  // Static fork/join structure, used for the Fork/Join badges and to fill in join arrival edges that a
  // single-edge history entry cannot record.
  const parallelAnalysis = useMemo(
    () => analyzeParallelRegions({ ...workflow, nodes: workflowNodes, edges: workflowEdges }),
    [workflow, workflowNodes, workflowEdges],
  );

  const visitedEdgeIds = useMemo(
    () => traversedEdgeIds(instance.history, instance.joinArrivals, parallelAnalysis),
    [instance.history, instance.joinArrivals, parallelAnalysis],
  );

  const isTerminal = instance.status === 'completed' || instance.status === 'failed' || instance.status === 'cancelled';

  // Compute layout only when topology changes, not on every instance/status
  // update, so live-updating viewers don't re-run dagre on each poll.
  const laidOutNodes = useMemo(
    () => (needsLayout(workflowNodes)
      ? layoutWorkflow(workflowNodes, workflowEdges)
      : workflowNodes),
    [workflowNodes, workflowEdges],
  );

  // Nodes where branches currently sit. At a terminal state the branch set is empty, so fall back to
  // the preserved terminal/failing node id to keep completed/failed highlighting unchanged.
  const activeIds = useMemo(
    () => (isTerminal
      ? new Set([instance.currentNodeId].filter((id): id is string => !!id))
      : activeNodeIds(instance.activeBranches)),
    [isTerminal, instance.currentNodeId, instance.activeBranches],
  );

  // Arrival edges of the currently-active branches (empty at terminal states).
  const activeEdges = useMemo(
    () => (isTerminal ? new Set<string>() : activeEdgeIds(instance.activeBranches, instance.history)),
    [isTerminal, instance.activeBranches, instance.history],
  );

  const [collapsed, setCollapsed] = useState(false);
  const [panelWidth, setPanelWidth] = useState(340);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  // Index of the visit shown in the node-detail panel. `null` means "follow the
  // most recent visit", which keeps live-updating viewers pinned to the latest
  // pass as new history entries arrive.
  const [selectedVisitIndex, setSelectedVisitIndex] = useState<number | null>(null);
  // Which detail view the node-detail panel shows. Persists across node selections so switching
  // between nodes keeps the reviewer's chosen view (e.g. staying on "Definition" while inspecting
  // several action nodes in a row).
  const [detailViewMode, setDetailViewMode] = useState<'state' | 'definition'>('state');
  const [contextMenu, setContextMenu] = useState<{ nodeId: string; x: number; y: number } | null>(null);
  const isResizing = useRef(false);

  const actionTypeCatalog = useActionTypeCatalog(actionTypes);
  const appearances = useMemo(() => actionAppearanceByNodeId(laidOutNodes, actionTypeCatalog),
    [laidOutNodes, actionTypeCatalog]);

  const assignees = useMemo(() => isTerminal ? new Map<string, string[]>() : parkedAssignees(instance.history, activeIds),
    [instance.history, activeIds, isTerminal]);

  const nodes = useMemo(() => {
    return toReactFlowNodes(laidOutNodes).map(node => {
      const isCurrent = activeIds.has(node.id);
      const isVisited = visitedNodeIds.has(node.id);
      let className: string;
      if (isCurrent && isTerminal) {
        className = instance.status === 'failed' ? 'flow-node-failed'
          : instance.status === 'cancelled' ? 'flow-node-cancelled'
          : 'flow-node-visited';
      } else if (isCurrent) {
        className = 'flow-node-current';
      } else if (isVisited) {
        className = 'flow-node-visited';
      } else {
        className = 'flow-node-unvisited';
      }
      return {
        ...node,
        data: {
          ...node.data,
          isCurrent: isCurrent && !isTerminal,
          actionAppearance: appearances.get(node.id),
          assignees: assignees.get(node.id),
          parallelRole: parallelRole(node.id, parallelAnalysis),
        },
        className,
        selected: isNodeSelected(node.id, selectedNodeId),
        draggable: false,
      };
    });
  }, [laidOutNodes, activeIds, instance.status, isTerminal, visitedNodeIds, selectedNodeId, appearances, assignees, parallelAnalysis]);

  const edges = useMemo(() => {
    return toReactFlowEdges(workflowEdges).map(edge => {
      const isVisited = visitedEdgeIds.has(edge.id);
      return {
        ...edge,
        style: {
          ...edge.style,
          strokeWidth: isVisited ? 2.5 : 1,
          // Same green as the Start node border, so it tracks the light/dark theme.
          stroke: isVisited ? 'var(--flow-node-start-border, #3e8635)' : undefined,
          opacity: isVisited ? 1 : 0.3,
        },
        animated: !isTerminal && activeEdges.has(edge.id),
      };
    });
  }, [workflowEdges, visitedEdgeIds, activeEdges, isTerminal]);

  const resolveMenuItems = useCallback((nodeId: string): WorkflowViewerNodeMenuItem[] => {
    if (!nodeContextMenuItems) return [];
    return typeof nodeContextMenuItems === 'function'
      ? nodeContextMenuItems(nodeId)
      : nodeContextMenuItems;
  }, [nodeContextMenuItems]);

  const selectedNodeVisits = useMemo(
    () => nodeVisits(instance.history, selectedNodeId),
    [selectedNodeId, instance.history],
  );

  const selectedNodeVisitsByBranch = useMemo(
    () => nodeVisitsByBranch(instance.history, selectedNodeId),
    [selectedNodeId, instance.history],
  );

  // Default to the most recent visit; honor an explicit selection when present.
  const effectiveVisitIndex = selectedVisitIndex ?? Math.max(0, selectedNodeVisits.length - 1);

  const selectedNodeHistory = selectedNodeVisits[effectiveVisitIndex] ?? null;

  const selectedWorkflowNode = useMemo(() => {
    if (!selectedNodeId) return null;
    return workflowNodes.find(n => n.id === selectedNodeId) ?? null;
  }, [selectedNodeId, workflowNodes]);

  const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    setSelectedNodeId(node.id);
    setSelectedVisitIndex(null);
    if (collapsed) setCollapsed(false);
  }, [collapsed]);

  const onPaneClick = useCallback(() => {
    setSelectedNodeId(null);
    setSelectedVisitIndex(null);
    setContextMenu(null);
  }, []);

  const onNodeContextMenu = useCallback((event: React.MouseEvent, node: Node) => {
    event.preventDefault();
    if (resolveMenuItems(node.id).length === 0) return;
    setContextMenu({ nodeId: node.id, x: event.clientX, y: event.clientY });
  }, [resolveMenuItems]);

  const onResizeStart = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    isResizing.current = true;
    const startX = e.clientX;
    const startWidth = panelWidth;

    const onMouseMove = (e: MouseEvent) => {
      if (!isResizing.current) return;
      const newWidth = Math.max(200, Math.min(600, startWidth + (startX - e.clientX)));
      setPanelWidth(newWidth);
    };

    const onMouseUp = () => {
      isResizing.current = false;
      document.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('mouseup', onMouseUp);
    };

    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
  }, [panelWidth]);

  return (
    <div className="workflow-viewer" data-flow-theme={theme}>
      <div className="workflow-viewer__canvas">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          nodesDraggable={false}
          nodesConnectable={false}
          forceColorMode={theme}
          // React Flow 13 raises selected edges above the label layer by default, which lets an edge's
          // invisible hit area cover its own condition badge; keep edges below their labels.
          elevateEdgesOnSelect={false}
          onNodeClick={onNodeClick}
          onNodeContextMenu={onNodeContextMenu}
          onPaneClick={onPaneClick}
          fitView
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
        {contextMenu && (
          <NodeActionMenu
            items={resolveMenuItems(contextMenu.nodeId)}
            nodeId={contextMenu.nodeId}
            position={{ x: contextMenu.x, y: contextMenu.y }}
            onClose={() => setContextMenu(null)}
          />
        )}
      </div>
      {collapsed ? (
        <div className="workflow-viewer__context-collapsed">
          <button
            className="workflow-viewer__expand-btn"
            title="Show instance context"
            onClick={() => setCollapsed(false)}
          >
            <AngleDoubleLeftIcon />
          </button>
        </div>
      ) : (
        <div className="workflow-viewer__context" style={{ width: panelWidth }}>
          <div className="workflow-viewer__resize-handle" onMouseDown={onResizeStart} />
          <div className="workflow-viewer__context-header">
            {selectedNodeId ? (selectedWorkflowNode?.name || fieldText(selectedNodeId)) : 'Instance Context'}
            <div className="workflow-viewer__context-actions">
              {!selectedNodeId && (
                <span className={`workflow-viewer__status workflow-viewer__status--${instance.status}`}>
                  {instance.status}
                </span>
              )}
              {selectedNodeId && (
                <div className="workflow-viewer__view-toggle" role="group" aria-label="Detail view">
                  <button
                    type="button"
                    className={`workflow-viewer__view-toggle-btn${detailViewMode === 'state' ? ' workflow-viewer__view-toggle-btn--active' : ''}`}
                    aria-pressed={detailViewMode === 'state'}
                    onClick={() => setDetailViewMode('state')}
                  >
                    State
                  </button>
                  <button
                    type="button"
                    className={`workflow-viewer__view-toggle-btn${detailViewMode === 'definition' ? ' workflow-viewer__view-toggle-btn--active' : ''}`}
                    aria-pressed={detailViewMode === 'definition'}
                    onClick={() => setDetailViewMode('definition')}
                  >
                    Definition
                  </button>
                </div>
              )}
              <button
                className="workflow-viewer__collapse-btn"
                title="Hide panel"
                onClick={() => setCollapsed(true)}
              >
                <AngleDoubleRightIcon />
              </button>
            </div>
          </div>
          {selectedNodeId ? (
            <NodeDetail
              node={selectedWorkflowNode}
              history={selectedNodeHistory}
              visits={selectedNodeVisits}
              visitsByBranch={selectedNodeVisitsByBranch}
              visitIndex={effectiveVisitIndex}
              onSelectVisit={setSelectedVisitIndex}
              isCurrent={selectedNodeId ? activeIds.has(selectedNodeId) : false}
              instanceStatus={instance.status}
              viewMode={detailViewMode}
              theme={theme}
            />
          ) : (
            <div className="workflow-viewer__context-entries">
              {Object.entries(instance.context).length === 0 ? (
                <div className="workflow-viewer__context-empty">No context values</div>
              ) : (
                Object.entries(instance.context).map(([key, value]) => (
                  <div key={key} className="workflow-viewer__context-entry">
                    <span className="workflow-viewer__context-key">{key}</span>
                    <ValueDisplay value={value} title={`Context: ${key}`} theme={theme} />
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function NodeDetail({ node, history, visits, visitsByBranch, visitIndex, onSelectVisit, isCurrent, instanceStatus, viewMode, theme }: {
  node: WorkflowViewerProps['workflow']['nodes'][number] | null;
  history: HistoryEntry | null;
  visits: HistoryEntry[];
  visitsByBranch: NodeBranchVisits[];
  visitIndex: number;
  onSelectVisit: (index: number) => void;
  isCurrent: boolean;
  instanceStatus: InstanceStatus;
  viewMode: 'state' | 'definition';
  theme: FlowTheme;
}) {
  if (!node) {
    return <div className="workflow-viewer__context-empty">Node not found</div>;
  }

  const wasVisited = !!history;
  const inputRows = nodeInputRows(node, history);
  const taskSummary = humanTaskSummary(node, history);

  // The node is only "current" for the visit actually in progress — i.e. the
  // most recent visit. An earlier visit of a looping node has completed, even
  // when the node happens to be the instance's current node.
  const isCurrentVisit = isCurrent && visitIndex >= visits.length - 1;
  const statusBadge = getNodeStatusBadge({ isCurrentVisit, wasVisited, instanceStatus });

  return (
    <div className="workflow-viewer__node-detail">
      {viewMode === 'state' && visits.length > 1 && (
        <select
          className="workflow-viewer__visit-select"
          value={visitIndex}
          onChange={(e) => onSelectVisit(Number(e.target.value))}
          aria-label="Select visit"
        >
          {visitsByBranch.length > 1
            ? visitsByBranch.map(group => (
                <optgroup key={group.branchId} label={`Branch ${group.branchId}`}>
                  {group.visits.map(visit => {
                    const index = visits.indexOf(visit);
                    return (
                      <option key={index} value={index}>
                        Visit {index + 1} of {visits.length} — {new Date(visit.enteredOn).toLocaleString()}
                      </option>
                    );
                  })}
                </optgroup>
              ))
            : visits.map((visit, index) => (
                <option key={index} value={index}>
                  Visit {index + 1} of {visits.length} — {new Date(visit.enteredOn).toLocaleString()}
                </option>
              ))}
        </select>
      )}
      <div className="workflow-viewer__context-entry">
        <span className="workflow-viewer__context-key">Type</span>
        <span className="workflow-viewer__context-value">{fieldText(node.type)}</span>
      </div>
      <div className="workflow-viewer__context-entry">
        <span className="workflow-viewer__context-key">Node ID</span>
        <span className="workflow-viewer__context-value">{fieldText(node.id)}</span>
      </div>
      {viewMode === 'definition' ? (
        <NodeDefinitionDetail node={node} />
      ) : (
        <>
          {history?.branchId && history.branchId !== 'root' && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Branch</span>
              <span className="workflow-viewer__context-value">{history.branchId}</span>
            </div>
          )}
          <div className="workflow-viewer__context-entry">
            <span className="workflow-viewer__context-key">Status</span>
            <span className={`workflow-viewer__status workflow-viewer__status--${statusBadge.key}`}>
              {statusBadge.label}
            </span>
          </div>
          {history?.enteredOn && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Entered</span>
              <span className="workflow-viewer__context-value">{new Date(history.enteredOn).toLocaleString()}</span>
            </div>
          )}
          {history?.completedOn && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Completed</span>
              <span className="workflow-viewer__context-value">{new Date(history.completedOn).toLocaleString()}</span>
            </div>
          )}
          {history?.edgeId && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Arrived via edge</span>
              <span className="workflow-viewer__context-value">
                {history.edgeCondition ? `${history.edgeId} (${history.edgeCondition})` : history.edgeId}
              </span>
            </div>
          )}
          {taskSummary?.title !== undefined && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Title</span>
              <ValueDisplay value={taskSummary.title} title="Title" theme={theme} />
            </div>
          )}
          {taskSummary?.assignees !== undefined && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Assignees</span>
              <span className="workflow-viewer__context-value">{taskSummary.assignees.join(', ')}</span>
            </div>
          )}
          {taskSummary?.description !== undefined && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Description</span>
              <ValueDisplay value={taskSummary.description} title="Description" theme={theme} />
            </div>
          )}
          {taskSummary?.body !== undefined && (
            <div className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">Body</span>
              <ValueDisplay value={taskSummary.body} title="Body" theme={theme} />
            </div>
          )}
          {inputRows.length > 0 && (
            <>
              <div className="workflow-viewer__section-label">Inputs</div>
              {inputRows.map((input) => (
                <div key={input.name} className="workflow-viewer__context-entry">
                  <span className="workflow-viewer__context-key">
                    {input.name}
                    {input.typeLabel && <> <span className="workflow-viewer__type-badge">{input.typeLabel}</span></>}
                  </span>
                  {input.hasValue && (
                    <ValueDisplay value={input.value} title={`Input: ${input.name}`} theme={theme} />
                  )}
                </div>
              ))}
            </>
          )}
          {history?.output && Object.keys(history.output).length > 0 && (
            <>
              <div className="workflow-viewer__section-label">Outputs</div>
              {Object.entries(history.output).map(([key, value]) => (
                <div key={key} className="workflow-viewer__context-entry">
                  <span className="workflow-viewer__context-key">{key}</span>
                  <ValueDisplay value={value} title={`Output: ${key}`} theme={theme} />
                </div>
              ))}
            </>
          )}
          {wasVisited && (!history?.output || Object.keys(history.output).length === 0) && (
            <div className="workflow-viewer__context-empty">No outputs recorded</div>
          )}
        </>
      )}
    </div>
  );
}

function NodeDefinitionDetail({ node }: { node: WorkflowViewerProps['workflow']['nodes'][number] }) {
  const definition = useMemo(() => getNodeDefinition(node), [node]);

  if (!definition.title && !definition.description && definition.sections.length === 0) {
    return <div className="workflow-viewer__context-empty">No definition details</div>;
  }

  return (
    <>
      {definition.title && (
        <div className="workflow-viewer__context-entry">
          <span className="workflow-viewer__context-key">Title (EL expression)</span>
          <span className="workflow-viewer__context-value">{definition.title}</span>
        </div>
      )}
      {definition.description && (
        <div className="workflow-viewer__context-entry">
          <span className="workflow-viewer__context-key">Description</span>
          <span className="workflow-viewer__context-value">{definition.description}</span>
        </div>
      )}
      {definition.sections.map(section => (
        <div key={section.label}>
          <div className="workflow-viewer__section-label">{section.label}</div>
          {section.fields.map(field => (
            <div key={field.label} className="workflow-viewer__context-entry">
              <span className="workflow-viewer__context-key">
                {field.label}
                {field.badge && <span className="workflow-viewer__type-badge">{field.badge}</span>}
              </span>
              {field.value !== undefined && (
                <span className="workflow-viewer__context-value">{field.value}</span>
              )}
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

export function WorkflowViewer(props: WorkflowViewerProps) {
  return (
    <ReactFlowProvider>
      <WorkflowViewerInner {...props} />
    </ReactFlowProvider>
  );
}
