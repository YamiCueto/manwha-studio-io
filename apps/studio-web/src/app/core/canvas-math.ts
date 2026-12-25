import { ReviewedBBox } from '../models/studio.models';

export interface StagePoint {
  x: number;
  y: number;
}

export function stageToImagePoint(
  pointer: StagePoint,
  stagePos: StagePoint,
  scale: number,
): StagePoint {
  const safeScale = scale > 0 ? scale : 1;
  return {
    x: (pointer.x - stagePos.x) / safeScale,
    y: (pointer.y - stagePos.y) / safeScale,
  };
}

export function clampBBoxToImage(
  bbox: ReviewedBBox,
  imageWidth: number,
  imageHeight: number,
): ReviewedBBox {
  const maxW = Math.max(1, Math.round(imageWidth));
  const maxH = Math.max(1, Math.round(imageHeight));
  const x1 = Math.max(0, Math.min(maxW - 1, Math.round(bbox.x1)));
  const y1 = Math.max(0, Math.min(maxH - 1, Math.round(bbox.y1)));
  const x2 = Math.max(x1 + 1, Math.min(maxW, Math.round(bbox.x2)));
  const y2 = Math.max(y1 + 1, Math.min(maxH, Math.round(bbox.y2)));
  return { x1, y1, x2, y2 };
}

export function rectPointsToBBox(
  start: StagePoint,
  end: StagePoint,
  imageWidth: number,
  imageHeight: number,
): ReviewedBBox {
  const raw: ReviewedBBox = {
    x1: Math.min(start.x, end.x),
    y1: Math.min(start.y, end.y),
    x2: Math.max(start.x, end.x),
    y2: Math.max(start.y, end.y),
  };
  return clampBBoxToImage(raw, imageWidth, imageHeight);
}

export function polygonToBBox(
  polygon: number[][],
  imageWidth: number,
  imageHeight: number,
): ReviewedBBox {
  if (!polygon.length) {
    return clampBBoxToImage({ x1: 0, y1: 0, x2: 10, y2: 10 }, imageWidth, imageHeight);
  }
  const xs = polygon.map((p) => p[0] ?? 0);
  const ys = polygon.map((p) => p[1] ?? 0);
  return clampBBoxToImage(
    {
      x1: Math.min(...xs),
      y1: Math.min(...ys),
      x2: Math.max(...xs) + 1,
      y2: Math.max(...ys) + 1,
    },
    imageWidth,
    imageHeight,
  );
}

export function computeFitScale(
  viewportWidth: number,
  viewportHeight: number,
  imageWidth: number,
  imageHeight: number,
  padding = 32,
): number {
  const availW = Math.max(100, viewportWidth - padding * 2);
  const availH = Math.max(100, viewportHeight - padding * 2);
  if (imageWidth <= 0 || imageHeight <= 0) {
    return 1;
  }
  return Math.max(0.1, Math.min(2.5, Math.min(availW / imageWidth, availH / imageHeight)));
}
