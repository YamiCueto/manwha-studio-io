import {
  clampBBoxToImage,
  computeFitScale,
  polygonToBBox,
  rectPointsToBBox,
  stageToImagePoint,
} from './canvas-math';

describe('canvas-math coordinate transforms', () => {
  it('inverts zoom and pan accurately back to original image coordinates', () => {
    const point = stageToImagePoint({ x: 340, y: 260 }, { x: 40, y: 20 }, 1.5);
    expect(point.x).toBeCloseTo(200, 6);
    expect(point.y).toBeCloseTo(160, 6);
  });

  it('keeps rectangle bbox identical across different zoom factors', () => {
    const p1 = stageToImagePoint({ x: 50, y: 90 }, { x: 10, y: 10 }, 0.5);
    const p2 = stageToImagePoint({ x: 150, y: 210 }, { x: 10, y: 10 }, 0.5);
    const atHalf = rectPointsToBBox(p1, p2, 800, 1200);

    const q1 = stageToImagePoint({ x: 180, y: 340 }, { x: 20, y: 20 }, 2.0);
    const q2 = stageToImagePoint({ x: 580, y: 820 }, { x: 20, y: 20 }, 2.0);
    const atDouble = rectPointsToBBox(q1, q2, 800, 1200);

    expect(atHalf).toEqual({ x1: 80, y1: 160, x2: 280, y2: 400 });
    expect(atDouble).toEqual(atHalf);
  });

  it('clamps boxes strictly inside image dimensions', () => {
    expect(clampBBoxToImage({ x1: -20, y1: 999, x2: 1200, y2: 1500 }, 800, 1000)).toEqual({
      x1: 0,
      y1: 999,
      x2: 800,
      y2: 1000,
    });
  });

  it('converts polygon to clamped bbox and computes fit scale', () => {
    expect(
      polygonToBBox(
        [
          [10, 20],
          [110, 20],
          [110, 60],
          [10, 60],
        ],
        500,
        500,
      ),
    ).toEqual({ x1: 10, y1: 20, x2: 111, y2: 61 });
    expect(computeFitScale(864, 664, 800, 1200, 32)).toBeCloseTo(0.5, 4);
  });
});
