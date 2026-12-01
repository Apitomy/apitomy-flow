import { getNodesBounds, getViewportForBounds, type Node, type Rect, type Viewport } from '@xyflow/react';
import { toPng } from 'html-to-image';
import { triggerDownload } from './workflowIo.ts';

/** Fixed pixel dimensions of the exported PNG. */
const IMAGE_WIDTH = 1600;
const IMAGE_HEIGHT = 1000;
/**
 * Empty margin on each side of the graph. React Flow 13 reads a bare number as pixels, so this must carry a
 * unit; 4.5% matches the framing React Flow 12 produced for the former `0.1`.
 */
const IMAGE_PADDING = '4.5%';
const MIN_ZOOM = 0.2;
const MAX_ZOOM = 2;

/**
 * Frames graph bounds into the fixed-size export image, leaving {@link IMAGE_PADDING} on every side.
 *
 * @param bounds the bounds of the graph's nodes, in flow coordinates
 * @returns the viewport transform that centers and fits the graph in the image
 */
export function imageViewport(bounds: Rect): Viewport {
  return getViewportForBounds(bounds, IMAGE_WIDTH, IMAGE_HEIGHT, MIN_ZOOM, MAX_ZOOM, IMAGE_PADDING);
}

/**
 * Renders the workflow canvas to a PNG and triggers a download.
 *
 * The viewport is framed to the graph's bounds so the exported image captures the
 * whole workflow regardless of the current pan/zoom. No-ops when there is nothing
 * to export (no nodes or no rendered canvas).
 */
export async function exportCanvasImage(
  nodes: Node[],
  fileName: string,
  backgroundColor: string,
  root?: ParentNode | null,
): Promise<void> {
  const viewportEl = (root ?? document).querySelector<HTMLElement>('.react-flow__viewport');
  if (!viewportEl || nodes.length === 0) return;

  const viewport = imageViewport(getNodesBounds(nodes));

  const dataUrl = await toPng(viewportEl, {
    backgroundColor,
    width: IMAGE_WIDTH,
    height: IMAGE_HEIGHT,
    style: {
      width: `${IMAGE_WIDTH}px`,
      height: `${IMAGE_HEIGHT}px`,
      transform: `translate(${viewport.x}px, ${viewport.y}px) scale(${viewport.zoom})`,
    },
  });

  triggerDownload(fileName, dataUrl);
}
