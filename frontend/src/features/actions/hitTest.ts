type PixelPoint = { x: number; y: number };
export type PixelIndex<T extends PixelPoint> = Map<number, Array<{ point: T; order: number }>>;
export function indexPixels<T extends PixelPoint>(points: T[]): PixelIndex<T> {
  const index: PixelIndex<T> = new Map();
  points.forEach((point, order) => {
    const pixel = Math.floor(point.x),
      entries = index.get(pixel) || [];
    entries.push({ point, order });
    index.set(pixel, entries);
  });
  return index;
}
export function nearestPixel<T extends PixelPoint>(
  index: PixelIndex<T>,
  x: number,
  y: number,
): T | undefined {
  let best: T | undefined,
    distance = Infinity,
    order = Infinity;
  for (let pixel = Math.floor(x - 7); pixel <= Math.floor(x + 7); pixel++)
    for (const candidate of index.get(pixel) || []) {
      const delta = Math.abs(candidate.point.x - x);
      if (delta >= 7 || Math.abs(candidate.point.y - y) >= 8) continue;
      if (delta < distance || (delta === distance && candidate.order < order)) {
        best = candidate.point;
        distance = delta;
        order = candidate.order;
      }
    }
  return best;
}
