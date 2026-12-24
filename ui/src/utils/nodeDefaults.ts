import type { Workflow, WorkflowNode } from '../types/workflow.ts';
import { fieldText } from './malformed.ts';

/** Shared so repeated conversions of the same node give the same config object. */
const EMPTY_CONFIG = Object.freeze({});

/**
 * Returns a readable view of a node whose wire definition may omit (or set to null) `name` and `config`. A name
 * that is not a string is shown as JSON.
 *
 * @param node the authored node; never mutated
 * @returns the same object when both fields are present, otherwise a copy with a name and config
 */
export function withNodeDefault(node: WorkflowNode): WorkflowNode {
    return typeof node.name === 'string' && node.config != null ? node
        : { ...node, name: fieldText(node.name), config: node.config ?? EMPTY_CONFIG } as WorkflowNode;
}

/**
 * Applies {@link withNodeDefault} to every node. For reading only: documents that are emitted, exported or
 * hashed keep their authored form. Positions are left alone, so auto-layout still sees missing ones.
 *
 * @param nodes the authored nodes; never mutated
 * @returns the same array when nothing was missing, otherwise a copy
 */
export function withNodeDefaults(nodes: WorkflowNode[]): WorkflowNode[] {
    const filled = nodes.map(withNodeDefault);
    return filled.every((node, i) => node === nodes[i]) ? nodes : filled;
}

/**
 * Applies {@link withNodeDefaults} to a workflow's nodes.
 *
 * @param workflow the authored workflow; never mutated
 * @returns the same object when nothing was missing, otherwise a copy
 */
export function withWorkflowDefaults(workflow: Workflow): Workflow {
    const nodes = withNodeDefaults(workflow.nodes);
    return nodes === workflow.nodes ? workflow : { ...workflow, nodes };
}
