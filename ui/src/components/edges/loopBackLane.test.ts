import { describe, expect, it } from 'vitest';
import { computeLaneY, edgeTopology, parseEdgeTopology, type LaneNode } from './loopBackLane.ts';
import { LOOP_CLEARANCE, LOOP_LANE_GAP } from './loopBackRouting.ts';

function node(x: number, y: number, width = 100, height = 40): LaneNode {
    return { internals: { positionAbsolute: { x, y } }, measured: { width, height } };
}

describe('computeLaneY', () => {
    // a(0) -> b(200) -> c(400) -> d(600), laid out left to right.
    const nodes = new Map<string, LaneNode>([
        ['a', node(0, 0)], ['b', node(200, 0)], ['c', node(400, 0, 100, 120)], ['d', node(600, 0)],
    ]);

    it('uses the lower handle for a forward edge', () => {
        expect(computeLaneY(nodes, [], 'e', 'a', 'b', 20, 30)).toBe(30);
    });

    it('routes a loop-back below every node its span overlaps', () => {
        // d -> b spans b..d and must clear c, the tallest node in between (bottom at 120).
        expect(computeLaneY(nodes, [], 'e', 'd', 'b', 20, 20)).toBe(120 + LOOP_CLEARANCE);
    });

    it('drops one lane per loop-back nested inside it', () => {
        const edges = [
            { id: 'outer', source: 'd', target: 'a' },
            { id: 'inner', source: 'c', target: 'b' },
        ];

        expect(computeLaneY(nodes, edges, 'outer', 'd', 'a', 20, 20))
            .toBe(120 + LOOP_CLEARANCE + LOOP_LANE_GAP);
        expect(computeLaneY(nodes, edges, 'inner', 'c', 'b', 20, 20)).toBe(120 + LOOP_CLEARANCE);
    });

    it('stacks identical loop-backs deterministically by edge id', () => {
        const edges = [{ id: 'e1', source: 'd', target: 'b' }, { id: 'e2', source: 'd', target: 'b' }];

        expect(computeLaneY(nodes, edges, 'e1', 'd', 'b', 20, 20)).toBe(120 + LOOP_CLEARANCE);
        expect(computeLaneY(nodes, edges, 'e2', 'd', 'b', 20, 20)).toBe(120 + LOOP_CLEARANCE + LOOP_LANE_GAP);
    });

    it('ignores edges whose nodes are not rendered yet', () => {
        const edges = [{ id: 'ghost', source: 'x', target: 'y' }];

        expect(computeLaneY(nodes, edges, 'e', 'd', 'b', 20, 20)).toBe(120 + LOOP_CLEARANCE);
        expect(computeLaneY(nodes, [], 'e', 'x', 'b', 20, 25)).toBe(25);
    });
});

describe('edgeTopology', () => {
    it('round-trips edge endpoints', () => {
        const edges = [{ id: 'e1', source: 'a', target: 'b' }, { id: 'e-2', source: 'c-1', target: 'a' }];

        expect(parseEdgeTopology(edgeTopology(edges))).toEqual(edges);
    });

    it('ignores everything but the endpoints, so selection does not change it', () => {
        const plain = [{ id: 'e1', source: 'a', target: 'b' }];
        const selected = [{ id: 'e1', source: 'a', target: 'b', selected: true, style: { stroke: 'red' } }];

        expect(edgeTopology(selected)).toEqual(edgeTopology(plain));
    });
});
