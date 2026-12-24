import type { Workflow } from '../types/workflow.ts';
import { isObject } from '../validation/workflowShape.ts';
import { inputValueText } from './mapInputs.ts';

/**
 * Helpers for showing documents whose values may have the wrong shape (hand-written or agent-made JSON).
 * They only affect what is displayed: the document keeps the malformed value, which validation reports.
 */

/** The text shown for a value expected to be a string: empty when absent, JSON when it is anything else. */
export function fieldText(value: unknown): string {
    return value == null ? '' : inputValueText(value);
}

/** Reads a value expected to be a list. Entries may still be malformed and keep their indexes. */
export function listOf<T>(value: readonly T[] | null | undefined): T[] {
    return Array.isArray(value) ? value : [];
}

/** Reads a value expected to be a list of objects, skipping other entries; the same array when all are objects. */
export function objectsOf<T>(value: readonly T[] | null | undefined): T[] {
    const list = listOf(value);
    return list.every(isObject) ? list : list.filter(isObject);
}

/**
 * Returns the part of a workflow that can be drawn: `nodes` and `edges` as lists of objects.
 *
 * @param workflow the workflow as authored; never mutated
 * @returns the same object when everything can be drawn, otherwise a copy without the malformed elements
 */
export function drawableWorkflow(workflow: Workflow): Workflow {
    const nodes = objectsOf(workflow?.nodes);
    const edges = objectsOf(workflow?.edges);
    return nodes === workflow?.nodes && edges === workflow.edges ? workflow : { ...workflow, nodes, edges };
}
