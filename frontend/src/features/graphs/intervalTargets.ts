import type { MatchData } from "../../domain/model";
export type IntervalTargetIndex = Map<number, Map<number, Map<number, number>>>;
export function indexIntervalTargets(
  events: MatchData["events"],
  interval: number,
): IntervalTargetIndex {
  const index: IntervalTargetIndex = new Map();
  for (const [time, source, target, amount] of events) {
    const bins = index.get(source) || new Map<number, Map<number, number>>(),
      bin = Math.floor(time / interval),
      targets = bins.get(bin) || new Map<number, number>();
    targets.set(target, (targets.get(target) || 0) + amount);
    bins.set(bin, targets);
    index.set(source, bins);
  }
  return index;
}
export function intervalTargets(
  index: IntervalTargetIndex,
  participantId: number,
  time: number,
  duration: number,
  interval: number,
): ReadonlyMap<number, number> {
  const bin = Math.floor(Math.min(time, Math.max(0, duration - 0.001)) / interval);
  return index.get(participantId)?.get(bin) || new Map<number, number>();
}
