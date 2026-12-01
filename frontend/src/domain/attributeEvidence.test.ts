import { describe, expect, it } from "vitest";
import { unverifiedChampionAttributes } from "./attributeEvidence";
import { AdvancedStatsSchema } from "./model";

function fixture(source = "riot-match-observations") {
  return AdvancedStatsSchema.parse({
    schema: "league-advanced-stats/v1",
    matchId: "NA1_123",
    source,
    final: [],
    snapshots: [
      {
        time: 30,
        players: [
          { id: 1, values: { abilityHaste: 0, cooldownReduction: 0, abilityPower: 0 } },
          { id: 2, values: { abilityHaste: 0 } },
        ],
      },
    ],
  });
}
describe("recorded champion attribute evidence", () => {
  it("masks only the known unpopulated Riot haste pair, without mutating observations", () => {
    const stats = fixture(),
      original = JSON.stringify(stats);
    expect(unverifiedChampionAttributes(stats, 120)).toEqual(
      new Set(["abilityHaste", "cooldownReduction"]),
    );
    expect(JSON.stringify(stats)).toBe(original);
    expect(unverifiedChampionAttributes(stats, 120).has("abilityPower")).toBe(false);
  });
  it("preserves zeros from other producers", () => {
    expect(unverifiedChampionAttributes(fixture("native-replay"), 120).size).toBe(0);
    const missingSource = fixture();
    delete missingSource.source;
    expect(unverifiedChampionAttributes(missingSource, 120).size).toBe(0);
  });
  it("preserves Riot zero haste when any valid observation proves the field is populated", () => {
    const stats = fixture();
    stats.snapshots.push({ time: 90, players: [{ id: 2, values: { abilityHaste: 10 } }] });
    expect(unverifiedChampionAttributes(stats, 120).size).toBe(0);
    const cooldown = fixture();
    cooldown.snapshots.push({ time: 90, players: [{ id: 2, values: { cooldownReduction: 5 } }] });
    expect(unverifiedChampionAttributes(cooldown, 120).size).toBe(0);
  });
  it("does not treat absent haste or impossible future observations as populated evidence", () => {
    const absent = fixture();
    absent.snapshots = [{ time: 30, players: [{ id: 1, values: { abilityPower: 0 } }] }];
    expect(unverifiedChampionAttributes(absent, 120).size).toBe(0);
    const future = fixture();
    future.snapshots.push({ time: 130, players: [{ id: 1, values: { abilityHaste: 10 } }] });
    expect(unverifiedChampionAttributes(future, 120).has("abilityHaste")).toBe(true);
  });
});
