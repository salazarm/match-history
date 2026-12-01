import type { AdvancedStats } from "./model";

export const RIOT_HASTE_UNVERIFIED =
  "Unavailable: League’s recorded timeline leaves haste fields unpopulated for this match; the reported zero is not a verified attribute value.";
export function unverifiedChampionAttributes(
  stats?: AdvancedStats,
  duration = Infinity,
): ReadonlySet<string> {
  if (stats?.source !== "riot-match-observations") return new Set();
  let observedZeroHaste = false;
  for (const snapshot of stats.snapshots) {
    if (!Number.isFinite(snapshot.time) || snapshot.time < 0 || snapshot.time > duration) continue;
    for (const player of snapshot.players) {
      for (const key of ["abilityHaste", "cooldownReduction"]) {
        const value = player.values[key];
        if (typeof value !== "number" || !Number.isFinite(value)) continue;
        if (value !== 0) return new Set();
        if (key === "abilityHaste") observedZeroHaste = true;
      }
    }
  }
  return observedZeroHaste ? new Set(["abilityHaste", "cooldownReduction"]) : new Set();
}
