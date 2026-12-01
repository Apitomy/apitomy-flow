import { describe, expect, it } from 'vitest';
import { imageViewport } from './exportImage.ts';

describe('imageViewport', () => {
    it('leaves a visible margin around the graph', () => {
        // A graph with the image's aspect ratio would touch every edge without padding.
        const viewport = imageViewport({ x: 0, y: 0, width: 1600, height: 1000 });

        const left = viewport.x;
        const top = viewport.y;
        expect(viewport.zoom).toBeLessThan(1);
        expect(left).toBeGreaterThan(60);
        expect(top).toBeGreaterThan(40);
    });

    it('keeps the React Flow 12 framing (about 4.5% per side)', () => {
        const viewport = imageViewport({ x: 0, y: 0, width: 1600, height: 1000 });

        // React Flow 12 with padding 0.1 framed this graph at zoom 1/1.1.
        expect(viewport.zoom).toBeCloseTo(1 / 1.1, 2);
    });
});
