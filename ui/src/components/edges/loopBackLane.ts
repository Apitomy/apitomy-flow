import { isLoopBack, loopLaneY, type Box } from './loopBackRouting.ts';

/** The geometry of a rendered node that loop-back lane routing needs. */
export interface LaneNode {
    internals: { positionAbsolute: { x: number; y: number } };
    measured: { width?: number; height?: number };
}

/** The endpoints of an edge, which is all lane routing needs to know about other edges. */
export interface LaneEdge {
    id: string;
    source: string;
    target: string;
}

function boxOf(node: LaneNode): Box {
    const { x, y } = node.internals.positionAbsolute;
    return { x, y, width: node.measured.width ?? 0, height: node.measured.height ?? 0 };
}

/**
 * Computes the lane for a loop-back edge: below every node its span overlaps, and below any loop-back
 * edges nested inside it so stacked loops stay distinguishable.
 *
 * @param nodeLookup rendered nodes keyed by id (React Flow's `nodeLookup`)
 * @param edges the endpoints of every edge on the canvas
 * @param id the id of the edge being routed
 * @param source the edge's source node id
 * @param target the edge's target node id
 * @param sourceY the y coordinate of the edge's source handle
 * @param targetY the y coordinate of the edge's target handle
 * @returns the y coordinate of the edge's lane; the lower handle when the edge is not a loop-back
 */
export function computeLaneY(
    nodeLookup: ReadonlyMap<string, LaneNode>, edges: readonly LaneEdge[],
    id: string, source: string, target: string, sourceY: number, targetY: number,
): number {
    const span = (src: string, tgt: string): [number, number] | undefined => {
        const a = nodeLookup.get(src);
        const b = nodeLookup.get(tgt);
        if (!a || !b) return undefined;
        const right = boxOf(a).x + boxOf(a).width;
        const left = boxOf(b).x;
        return isLoopBack(right, left) ? [left, right] : undefined;
    };
    const own = span(source, target);
    if (!own) return Math.max(sourceY, targetY);
    const [minX, maxX] = own;
    const nested = edges.filter(edge => {
        if (edge.id === id) return false;
        const other = span(edge.source, edge.target);
        if (!other) return false;
        const inside = other[0] >= minX && other[1] <= maxX;
        const same = other[0] === minX && other[1] === maxX;
        return inside && (!same || edge.id < id);
    }).length;
    const boxes = [...nodeLookup.values()].map(boxOf);
    return loopLaneY(minX, maxX, Math.max(sourceY, targetY), boxes, nested);
}

/**
 * Encodes edge endpoints as flat strings so a shallow-compared store subscription only changes when the
 * edge topology does, not when an edge is merely selected or restyled.
 *
 * @param edges the canvas edges
 * @returns one `id`, `source`, `target` triple per edge, NUL-separated
 */
export function edgeTopology(edges: readonly LaneEdge[]): string[] {
    return edges.map(edge => `${edge.id}\u0000${edge.source}\u0000${edge.target}`);
}

/**
 * Decodes the output of {@link edgeTopology}.
 *
 * @param topology encoded edge endpoints
 * @returns the edge endpoints
 */
export function parseEdgeTopology(topology: readonly string[]): LaneEdge[] {
    return topology.map(entry => {
        const [id, source, target] = entry.split('\u0000');
        return { id, source, target };
    });
}
