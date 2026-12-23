import {type Edge, MarkerType, type Node} from '@xyflow/react';
import {type Workflow, type WorkflowEdge, type WorkflowNode, type NodeConfigMap, type NodeType} from '../types/workflow.ts';
import {type ValidationProblem} from '../types/validation.ts';
import {type ParallelRole} from './parallelView.ts';
import {type ActionAppearance} from './actionAppearance.ts';
import {withNodeDefault} from './nodeDefaults.ts';

export type FlowNodeData = { [K in NodeType]: Record<string, unknown> & {
  name: string;
  nodeType: K;
  config: NodeConfigMap[K];
  validationProblems?: ValidationProblem[];
  /** Action Type value not found in the loaded catalog (editor only). */
  unresolvedActionType?: string;
  /** Host-chosen icon/color for an Action node, from its Action Type descriptor. */
  actionAppearance?: ActionAppearance;
  /** Static fork/join role for the authoring hint, if any (editor only). */
  parallelRole?: ParallelRole;
  /** Assignees resolved for a parked human-task node (viewer only). */
  assignees?: string[];
  /** Wire fields retained for host extensions when converting back from the canvas. */
  definition?: WorkflowNode;
} }[NodeType];

/** Source handle id of a receive-event or human-task node's timeout port; edges leaving it have `isTimeout: true`. */
export const TIMEOUT_HANDLE = 'timeout';

/**
 * Converts wire nodes to canvas nodes while retaining host extension fields for export. Canvas data always has a
 * name and config; `definition` keeps the node as authored.
 */
export function toReactFlowNodes(nodes: WorkflowNode[]): Node<FlowNodeData>[] {
  return nodes.map(node => ({
    id: node.id,
    type: node.type,
    position: node.position ?? { x: 0, y: 0 },
    data: {
      name: withNodeDefault(node).name,
      nodeType: node.type,
      config: withNodeDefault(node).config,
      definition: node,
    } as FlowNodeData, // Renaming the discriminant preserves the node/config correlation.
  }));
}

/** Converts wire edges to canvas edges while retaining host extension fields for export. */
export function toReactFlowEdges(edges: WorkflowEdge[]): Edge[] {
  return edges.map(edge => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    ...(edge.isTimeout ? { sourceHandle: TIMEOUT_HANDLE } : {}),
    type: 'conditional',
    markerEnd: {
      type: MarkerType.ArrowClosed
    },
    data: {
      condition: edge.condition,
      priority: edge.priority,
      isDefault: edge.isDefault,
      isTimeout: edge.isTimeout === true,
      label: edge.label,
      definition: edge,
    },
  }));
}

/** Applies edited canvas fields over the original node definition and its host extensions. */
export function toWorkflowNodes(nodes: Node<FlowNodeData>[]): WorkflowNode[] {
  return nodes.map(node => ({
    ...node.data.definition,
    id: node.id,
    type: node.data.nodeType,
    name: node.data.name,
    config: node.data.config,
    position: node.position,
  } as WorkflowNode)); // Renaming the discriminant preserves the nodeType/config correlation.
}

/** Applies edited canvas fields over the original edge definition and its host extensions. */
export function toWorkflowEdges(edges: Edge[]): WorkflowEdge[] {
  return edges.map(edge => {
    const definition: Partial<WorkflowEdge> = { ...(edge.data?.definition as WorkflowEdge | undefined) };
    delete definition.isTimeout; // re-derived from the canvas below; emitted only when true
    const isTimeout = edge.sourceHandle === TIMEOUT_HANDLE || edge.data?.isTimeout === true;
    return {
      ...definition,
      id: edge.id,
      source: edge.source,
      target: edge.target,
      condition: edge.data?.condition as string | undefined,
      priority: (edge.data?.priority as number) ?? 0,
      isDefault: (edge.data?.isDefault as boolean) ?? false,
      label: edge.data?.label as string | undefined,
      ...(isTimeout ? { isTimeout: true } : {}),
    };
  });
}

/** Reassembles the edited graph without discarding host metadata from the base definition. */
export function toWorkflow(base: Pick<Workflow, 'id' | 'name' | 'description' | 'version'>, nodes: Node<FlowNodeData>[], edges: Edge[]): Workflow {
  return {
    ...base,
    nodes: toWorkflowNodes(nodes),
    edges: toWorkflowEdges(edges),
  };
}
