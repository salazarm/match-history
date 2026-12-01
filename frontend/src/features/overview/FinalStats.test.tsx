import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AdvancedStats } from "../../domain/model";
import { MatchDataSchema } from "../../domain/model";
import { FinalStats, finalChampionStats } from "./FinalStats";
import { Overview } from "./Overview";

const load = vi.hoisted(() => vi.fn());
vi.mock("../../api/resources", () => ({
  useMatchStats: (_id: string, initial?: AdvancedStats) => ({
    data: initial,
    error: null,
    isLoading: false,
    load,
  }),
  useCatalog: () => ({
    data: {
      items: { "1001": { name: "Boots", description: "Move faster" } },
      spells: {},
      augments: {},
      runes: {},
    },
    error: null,
    refetch: () => {},
  }),
}));
function fixture() {
  const champions = [
    "Lux",
    "Ashe",
    "Morgana",
    "Shen",
    "Graves",
    "Zyra",
    "Yuumi",
    "LeeSin",
    "Xayah",
    "Sylas",
  ];
  const players = champions.map((champion, index) => ({
    id: index + 1,
    champion,
    summoner: `Player ${index + 1}`,
    team: index < 5 ? "100" : "200",
    isSelf: index === 0,
    kills: 0,
    deaths: 0,
    assists: 0,
    expected: 0,
    decoded: 0,
  }));
  return MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players,
    events: [],
    eliminations: [],
    matchDetails: {
      schema: "league-match-details/v1",
      players: players.map((player) => ({
        id: player.id,
        items: [1001],
        spells: [4, 13],
        augments: [],
        values: { totalDamageTaken: 100, goldEarned: 1000 },
      })),
      teams: [],
      events: [{ time: 1, participantId: 1, type: "ITEM_PURCHASED", itemId: 1001 }],
    },
    advancedStats: {
      schema: "league-advanced-stats/v1",
      matchId: "NA1_123",
      final: [{ id: 1, values: { attackDamage: 9999 } }],
      snapshots: [
        {
          time: 60,
          players: players.map((player) => ({
            id: player.id,
            values: {
              attackDamage: 100 + player.id,
              abilityPower: 10,
              armor: player.id === 2 ? null : 50,
              magicResist: 45,
              abilityHaste: 20,
              movementSpeed: 325,
              healthMax: 1000,
              powerMax: 300,
              attackSpeed: 100,
            },
          })),
        },
        { time: 90, players: [{ id: 1, values: { abilityPower: 0, healthMax: 1200 } }] },
        { time: 130, players: [{ id: 1, values: { attackDamage: 999 } }] },
      ],
    },
  });
}
describe("final champion attributes", () => {
  it("shows all ten champions with team groups, player names and a self highlight", () => {
    const data = fixture();
    render(<FinalStats data={data} stats={data.advancedStats} />);
    expect(screen.getAllByRole("row")).toHaveLength(14);
    for (const player of data.players)
      expect(
        screen.getByText(player.summoner + (player.isSelf ? " · You" : ""), { exact: true }),
      ).toBeTruthy();
    expect(screen.getByText("Blue team")).toBeTruthy();
    expect(screen.getByText("Red team")).toBeTruthy();
    expect(
      screen.getByText("Player 1 · You").closest("tr")?.classList.contains("mo-final-self"),
    ).toBe(true);
    expect(screen.getByRole("columnheader", { name: "Offense" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Defense" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Utility" })).toBeTruthy();
  });
  it("retains per-attribute times, zeros, and missing observations without borrowing final totals", () => {
    const data = fixture(),
      row = finalChampionStats(data, data.advancedStats)[0];
    expect(row?.values.get("attackDamage")).toEqual({ value: 101, time: 60 });
    expect(row?.values.get("abilityPower")).toEqual({ value: 0, time: 90 });
    render(<FinalStats data={data} stats={data.advancedStats} />);
    const attack = screen.getByRole("button", { name: /Lux · Attack damage: 101\./ });
    fireEvent.focus(attack);
    expect(screen.getByRole("note", { name: "Champion attribute source" }).textContent).toContain(
      "Recorded at 1:00; match ended at 2:00",
    );
    expect(
      screen.getByRole("button", { name: /Ashe · Armor: no recorded observation/ }).textContent,
    ).toBe("—");
    expect(screen.queryByText("9999")).toBeNull();
    expect(screen.queryByText("999")).toBeNull();
  });
  it("shows known unpopulated Riot haste as missing with a source explanation, while preserving zero AP", () => {
    const data = fixture();
    if (!data.advancedStats) throw Error("fixture");
    data.advancedStats.source = "riot-match-observations";
    for (const frame of data.advancedStats.snapshots)
      for (const player of frame.players)
        Object.assign(player.values, { abilityHaste: 0, cooldownReduction: 0, abilityPower: 0 });
    const row = finalChampionStats(data, data.advancedStats)[0];
    expect(row?.values.has("abilityHaste")).toBe(false);
    expect(row?.values.get("abilityPower")?.value).toBe(0);
    render(<FinalStats data={data} stats={data.advancedStats} />);
    const haste = screen.getByRole("button", { name: /Lux · Ability haste: Unavailable/ });
    expect(haste.textContent).toBe("—");
    fireEvent.focus(haste);
    expect(screen.getByRole("note", { name: "Champion attribute source" }).textContent).toContain(
      "reported zero is not a verified attribute value",
    );
  });
  it("preserves native zero haste and Riot zero haste when the producer has a nonzero observation", () => {
    const data = fixture();
    if (!data.advancedStats) throw Error("fixture");
    for (const frame of data.advancedStats.snapshots)
      for (const player of frame.players)
        Object.assign(player.values, { abilityHaste: 0, cooldownReduction: 0 });
    data.advancedStats.source = "native-replay";
    expect(finalChampionStats(data, data.advancedStats)[0]?.values.get("abilityHaste")?.value).toBe(
      0,
    );
    data.advancedStats.source = "riot-match-observations";
    data.advancedStats.snapshots.push({
      time: 100,
      players: [{ id: 2, values: { abilityHaste: 25 } }],
    });
    expect(
      finalChampionStats(data, data.advancedStats, 70)[0]?.values.get("abilityHaste")?.value,
    ).toBe(0);
  });
  it("limits attribute evidence to the selected historical point", () => {
    const data = fixture(),
      rows = finalChampionStats(data, data.advancedStats, 70);
    expect(rows[0]?.values.get("abilityPower")).toEqual({ value: 10, time: 60 });
    render(<FinalStats data={data} stats={data.advancedStats} atTime={70} />);
    expect(screen.getByText("Champion attributes recorded through 1:10.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Lux · Ability power: 10\./ })).toBeTruthy();
  });
  it("reveals other observed attributes on demand and never adds unknown columns", () => {
    const data = fixture();
    render(<FinalStats data={data} stats={data.advancedStats} />);
    expect(screen.queryByRole("columnheader", { name: "Atk speed" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More attributes (1)" }));
    expect(screen.getByRole("columnheader", { name: "Atk speed" })).toBeTruthy();
    expect(screen.queryByRole("columnheader", { name: "Crit" })).toBeNull();
  });
  it("switches the overview panel without losing selected player, scoreboard metric, or loadout", async () => {
    render(<Overview data={fixture()} />);
    fireEvent.click(
      screen.getAllByRole("button", { name: "Next combat statistic: Champion damage" })[0] ??
        screen.getByText("Scoreboard"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Inspect Lux, Player 1, you" }));
    await waitFor(() =>
      expect(screen.getByRole("complementary", { name: "Lux player details" })).toBeTruthy(),
    );
    fireEvent.click(screen.getByRole("tab", { name: "Final stats" }));
    expect(screen.getByRole("region", { name: "Final champion statistics" })).toBeTruthy();
    expect(screen.queryByRole("complementary", { name: "Lux player details" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Scoreboard" }));
    expect(screen.getByRole("complementary", { name: "Lux player details" })).toBeTruthy();
    expect(
      screen.getAllByRole("button", { name: "Next combat statistic: Damage taken" }).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "Boots" }).length).toBeGreaterThan(0);
  });
});
