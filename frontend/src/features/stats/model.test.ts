import { describe, expect, it } from "vitest";
import { MatchDataSchema } from "../../domain/model";
import { groups, type StatDefinition } from "./definitions";
import { createStatsModel } from "./model";

const fixture = () =>
  MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: [
      {
        id: 1,
        champion: "Ashe",
        summoner: "One",
        team: "100",
        kills: 1,
        deaths: 0,
        assists: 0,
        expected: 150,
        decoded: 150,
      },
      {
        id: 2,
        champion: "Lux",
        summoner: "Two",
        team: "200",
        kills: 0,
        deaths: 1,
        assists: 0,
        expected: 20,
        decoded: 20,
      },
    ],
    events: [
      [10, 1, 2, 50, null, "attack"],
      [70, 1, 2, 100, null, "spell"],
      [75, 2, 1, 20, null, "spell"],
    ],
    eliminations: [{ time: 80, killer: 1, victim: 2, assists: [] }],
    advancedStats: {
      schema: "league-advanced-stats/v1",
      matchId: "NA1_123",
      snapshots: [
        { time: 30, players: [{ id: 1, values: { totalGold: 1000, health: 400 } }] },
        { time: 90, players: [{ id: 1, values: { totalGold: 1800, health: 300 } }] },
      ],
      final: [{ id: 1, values: { totalHeal: 555, goldEarned: 2100 } }],
    },
  });
function definition(label: string): StatDefinition {
  const found = groups.flatMap((group) => group[1]).find((item) => item[0] === label);
  if (!found) throw Error(label);
  return found;
}

describe("time-indexed stats", () => {
  it("reconstructs attacks, spells, kills and incoming damage at the selected moment", () => {
    const data = fixture(),
      model = createStatsModel(data),
      player = data.players[0];
    if (!player) throw Error("fixture");
    expect(model.at(60).get(player, definition("Damage to champions")).value).toBe(50);
    expect(model.at(90).get(player, definition("Auto-attack damage instances")).value).toBe(1);
    expect(model.at(90).get(player, definition("Spell-effect damage instances")).value).toBe(1);
    expect(model.at(90).get(player, definition("Kills")).value).toBe(1);
    expect(model.at(90).get(player, definition("Damage taken from champions")).value).toBe(20);
  });
  it("never interpolates snapshots or exposes final-only totals at earlier times", () => {
    const data = fixture(),
      model = createStatsModel(data),
      player = data.players[0];
    if (!player) throw Error("fixture");
    expect(model.at(60).get(player, definition("Health"))).toMatchObject({
      value: 400,
      source: "Recorded at 0:30",
    });
    expect(model.at(60).get(player, definition("Healing done"))).toMatchObject({
      value: null,
      source: "Available at Final only; no time-indexed evidence yet",
    });
    expect(model.at(120).get(player, definition("Healing done"))).toMatchObject({
      value: 555,
      source: "Final recorded total",
    });
  });
  it("recomputes interval rates, preserves ending attributes, and declines whole-game maxima", () => {
    const data = fixture(),
      model = createStatsModel(data),
      player = data.players[0];
    if (!player) throw Error("fixture");
    const window = model.window(60, 90);
    expect(window.get(player, definition("Damage to champions")).value).toBe(100);
    expect(window.get(player, definition("Champion damage / minute")).value).toBe(200);
    expect(window.get(player, definition("Health")).value).toBe(300);
    expect(window.get(player, definition("Largest killing spree")).value).toBeNull();
    expect(window.get(player, definition("Largest killing spree")).source).toContain(
      "Unavailable for a partial window",
    );
  });
  it("counts an environmental death without crediting a champion kill or consuming first blood", () => {
    const original = fixture();
    const data = MatchDataSchema.parse({
      ...original,
      eliminations: [{ time: 20, killer: null, victim: 1, assists: [] }, ...original.eliminations],
    });
    const player = data.players[0];
    if (!player) throw Error("fixture");
    const at = createStatsModel(data).at(90);
    expect(at.get(player, definition("Deaths")).value).toBe(1);
    expect(at.get(player, definition("Kills")).value).toBe(1);
    expect(at.get(player, definition("First blood kill")).value).toBe(1);
  });
  it("explains unverified Riot haste zeros without hiding legitimate zero ability power", () => {
    const data = fixture();
    if (!data.advancedStats) throw Error("fixture");
    data.advancedStats.source = "riot-match-observations";
    for (const frame of data.advancedStats.snapshots)
      for (const player of frame.players)
        Object.assign(player.values, { abilityHaste: 0, cooldownReduction: 0, abilityPower: 0 });
    const player = data.players[0];
    if (!player) throw Error("fixture");
    const at = createStatsModel(data).at(90);
    expect(at.get(player, definition("Ability haste"))).toMatchObject({ value: null, text: "—" });
    expect(at.get(player, definition("Ability haste")).source).toContain(
      "leaves haste fields unpopulated",
    );
    expect(at.get(player, definition("Ability power")).value).toBe(0);
    data.advancedStats.source = "native-replay";
    expect(createStatsModel(data).at(90).get(player, definition("Ability haste")).value).toBe(0);
    data.advancedStats.source = "riot-match-observations";
    data.advancedStats.snapshots.push({
      time: 100,
      players: [{ id: 2, values: { abilityHaste: 15 } }],
    });
    expect(createStatsModel(data).at(90).get(player, definition("Ability haste")).value).toBe(0);
  });
  it("keeps missing replay evidence distinct from recorded zero", () => {
    const data = fixture();
    data.events = [];
    data.eliminations = [];
    data.players.forEach((player) => {
      player.kills = 1;
    });
    const player = data.players[0];
    if (!player) throw Error("fixture");
    expect(
      createStatsModel(data).at(50).get(player, definition("Champion damage instances")).value,
    ).toBeNull();
    expect(createStatsModel(data).at(50).get(player, definition("Kills")).value).toBeNull();
  });
});
