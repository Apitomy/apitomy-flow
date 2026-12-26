import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js';
import type { Workflow, WorkflowNode } from '../types/workflow.ts';
import { isObject } from '../validation/workflowShape.ts';
import { canonicalJson } from './canonicalJson.ts';

/**
 * Returns a shallow copy of the workflow whose nodes carry no `position` (layout is not content). Malformed
 * nodes are kept as they are.
 *
 * @param workflow the workflow to strip
 * @returns a copy without node positions; the input is not mutated
 */
export function stripLayout(workflow: Workflow): Workflow {
    if (!Array.isArray(workflow?.nodes)) return workflow;
    return {
        ...workflow,
        nodes: workflow.nodes.map(node => {
            if (!isObject(node)) return node;
            const copy: WorkflowNode = { ...node };
            delete copy.position;
            return copy;
        }),
    };
}

/**
 * Computes the content revision of a workflow: `sha256:` + hex SHA-256 of the RFC 8785 canonical JSON of
 * the workflow with layout stripped. Matches `io.apitomy.flow.changeset.ContentRevision` in the engine.
 *
 * @param workflow the workflow document
 * @returns the opaque revision string
 * @throws TypeError when the workflow contains a non-finite number, which JSON cannot represent
 */
export function computeContentRevision(workflow: Workflow): string {
    return revisionOf(canonicalJson(stripLayout(workflow)));
}

/**
 * Like {@link computeContentRevision}, but also gives a document with non-finite numbers a revision, so the
 * editor can show it and it can be repaired. No valid document has the same revision.
 *
 * @param workflow the workflow document
 * @returns the opaque revision string
 */
export function documentRevision(workflow: Workflow): string {
    return revisionOf(canonicalJson(stripLayout(workflow), true));
}

function revisionOf(canonical: string): string {
    return `sha256:${bytesToHex(sha256(utf8ToBytes(canonical)))}`;
}
