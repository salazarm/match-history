import { describe, expect, it } from "vitest";
import { indexPixels, nearestPixel } from "./hitTest";

describe("indexed timeline hit testing", () => {
  it("matches the original stable nearest selection across boundaries and overlapping rows", () => {
    const points = Array.from({ length: 100 }, (_, id) => ({
      id,
      x: Math.floor(id / 3) * 5,
      y: 30 + (id % 3) * 6,
    }));
    const index = indexPixels(points);
    for (let x = -8; x < 180; x += 0.5)
      for (let y = 20; y <= 55; y += 1.5) {
        const expected = points
          .filter((p) => Math.abs(p.x - x) < 7 && Math.abs(p.y - y) < 8)
          .sort((a, b) => Math.abs(a.x - x) - Math.abs(b.x - x))[0];
        expect(nearestPixel(index, x, y)).toBe(expected);
      }
  });
  it("preserves insertion-order ties and excludes the exact tolerance edge", () => {
    const first = { x: 12, y: 20 },
      second = { x: 8, y: 20 },
      index = indexPixels([first, second]);
    expect(nearestPixel(index, 10, 20)).toBe(first);
    expect(nearestPixel(index, 19, 20)).toBeUndefined();
    expect(nearestPixel(index, 12, 28)).toBeUndefined();
  });
});
