import type { MatchData } from "./model";

export type Point = { time: number; value: number };
type IndexedMatch = {
  cumulative: Map<number, Point[]>;
  instances: Map<string, Map<number, Point[]>>;
};
const indexes = new WeakMap<MatchData, IndexedMatch>();
export function indexMatch(data: MatchData): IndexedMatch {
  const cached = indexes.get(data);
  if (cached) return cached;
  const cumulative = new Map(data.players.map((p) => [p.id, [{ time: 0, value: 0 }]]));
  const instances = new Map(
    ["all", "attack", "spell", "unknown"].map((kind) => [
      kind,
      new Map(data.players.map((p) => [p.id, [{ time: 0, value: 0 }]])),
    ]),
  );
  for (const [time, source, , amount, , rawKind] of data.events.toSorted((a, b) => a[0] - b[0])) {
    const points = cumulative.get(source);
    const previous = points?.at(-1);
    if (points && previous) points.push({ time, value: Math.fround(previous.value + amount) });
    const kind = rawKind === "attack" || rawKind === "spell" ? rawKind : "unknown";
    for (const selected of ["all", kind]) {
      const list = instances.get(selected)?.get(source),
        last = list?.at(-1);
      if (list && last) list.push({ time, value: last.value + 1 });
    }
  }
  if (data.damageSamples.length) {
    for (const list of cumulative.values()) list.length = 0;
    for (const sample of data.damageSamples)
      cumulative
        .get(sample.participantId)
        ?.push({ time: sample.time, value: sample.cumulativeDamage });
  }
  for (const list of cumulative.values()) {
    if (!list.length) list.push({ time: 0, value: 0 });
    list.sort((a, b) => a.time - b.time);
  }
  const result = { cumulative, instances };
  indexes.set(data, result);
  return result;
}
export function at(points: Point[] | undefined, time: number): number {
  if (!points?.length || (points[0]?.time ?? Infinity) > time) return 0;
  let low = 0,
    high = points.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if ((points[middle]?.time ?? Infinity) <= time) low = middle + 1;
    else high = middle;
  }
  return points[Math.max(0, low - 1)]?.value ?? 0;
}
export function cumulativeDamage(data: MatchData, id: number, time: number): number {
  return at(indexMatch(data).cumulative.get(id), time);
}
export function kdaAt(data: MatchData, id: number, time: number): string {
  let kills = 0,
    deaths = 0,
    assists = 0;
  const known = data.eliminations.every((event) => Array.isArray(event.assists));
  for (const event of data.eliminations) {
    if (event.time > time) continue;
    if (event.killer === id) kills++;
    if (event.victim === id) deaths++;
    if (event.assists?.includes(id)) assists++;
  }
  return `${kills}/${deaths}/${known ? assists : "—"}`;
}
export function ksAt(data: MatchData, id: number, time: number): string {
  if (!["available", "partial"].includes(data.ks.status)) return "KS —";
  const events = data.ks.events.filter((event) => event.killer === id && event.time <= time);
  return `KS ${events.some((event) => event.classification === "unknown") ? "≥" : ""}${events.filter((event) => event.classification === "ks").length}`;
}
export function intervalPoints(data: MatchData, id: number, interval: number): Point[] {
  const result: Point[] = [];
  if (data.damageSamples.length) {
    const values = indexMatch(data).cumulative.get(id) ?? [];
    let start = values[0];
    for (let i = 1; i < values.length; i++) {
      const point = values[i];
      if (!start || !point || point.time === start.time) continue;
      if (point.time - start.time >= interval || i === values.length - 1) {
        result.push(
          { time: start.time, value: point.value - start.value },
          { time: point.time, value: point.value - start.value },
        );
        start = point;
      }
    }
    return result;
  }
  const bins = new Map<number, number>();
  for (const [time, source, , amount] of data.events)
    if (source === id) {
      const bin = Math.floor(time / interval);
      bins.set(bin, (bins.get(bin) ?? 0) + amount);
    }
  for (let start = 0; start < data.duration; start += interval) {
    const value = bins.get(Math.floor(start / interval)) ?? 0;
    result.push({ time: start, value }, { time: Math.min(data.duration, start + interval), value });
  }
  return result;
}
