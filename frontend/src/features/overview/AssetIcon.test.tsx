import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CatalogSchema, MatchDataSchema } from "../../domain/model";
import { AssetIcon, assetStatistics } from "./AssetIcon";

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
        kills: 0,
        deaths: 0,
        assists: 0,
        expected: 0,
        decoded: 0,
      },
    ],
    events: [],
    eliminations: [],
    itemTrackers: {
      status: "available",
      players: [
        {
          participantId: 1,
          items: [
            {
              itemId: 1,
              status: "available",
              metrics: [
                { label: "Healing", value: 123.5, unit: "healing", lastObservedAt: 65 },
                { label: "Shielding", value: 0, unit: "shielding" },
                { label: "Healing reduced", value: null, unit: "healing" },
              ],
            },
          ],
        },
      ],
    },
  });
describe("loadout effect tooltips", () => {
  it("shows all observed numeric effects including zero and hides unavailable counters", () => {
    const statistics = assetStatistics(fixture(), "items", 1, 1);
    expect(statistics.map((item) => item.label)).toEqual(["Healing", "Shielding"]);
    expect(statistics[0]).toMatchObject({ value: "123.5" });
    expect(statistics[1]?.value).toBe("0");
    expect(statistics[0]?.detail).toContain("1:05");
    expect(assetStatistics(fixture(), "items", 1, 2)).toEqual([]);
  });
  it("keeps effect damage alongside healing but prefers an observed damage counter", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "partial",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 5,
                status: "partial",
                metrics: [{ label: "Healing", value: 55, unit: "healing" }],
              },
            ],
          },
        ],
      },
      augmentDamage: {
        players: [
          {
            participantId: 1,
            augments: [{ augmentId: 5, damage: 200, instances: 3, metric: "associated" }],
          },
        ],
      },
    });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Healing",
      "Associated effect damage",
    ]);
    const augment = data.augmentTrackers?.players[0]?.augments[0];
    if (!augment) throw Error("fixture");
    augment.metrics.push({ label: "Damage dealt", value: 0, unit: "damage", kind: "damage-dealt" });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Healing",
      "Damage dealt",
    ]);
  });
  it("shows per-hit damage alongside the cumulative effect total until a recorded total exists", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "partial",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 5,
                status: "partial",
                metrics: [
                  {
                    label: "Additional True Damage per Hit",
                    value: 25,
                    unit: "damage",
                    kind: "damage-per-hit",
                  },
                ],
              },
            ],
          },
        ],
      },
      augmentDamage: {
        players: [
          {
            participantId: 1,
            augments: [{ augmentId: 5, damage: 200, instances: 8, metric: "associated" }],
          },
        ],
      },
    });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Additional True Damage per Hit",
      "Associated effect damage",
    ]);
    const augment = data.augmentTrackers?.players[0]?.augments[0];
    if (!augment) throw Error("fixture");
    augment.metrics.push({
      label: "Damage Dealt",
      value: 190,
      unit: "damage",
      kind: "damage-dealt",
    });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Additional True Damage per Hit",
      "Damage Dealt",
    ]);
    const total = augment.metrics.find((metric) => metric.kind === "damage-dealt");
    if (!total) throw Error("fixture");
    total.value = 0;
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Additional True Damage per Hit",
      "Damage Dealt",
    ]);
  });
  it("labels counters retained from an earlier augment lifetime with their original timestamp", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "partial",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 5,
                status: "partial",
                metrics: [
                  {
                    label: "Damage dealt",
                    value: 75,
                    unit: "damage",
                    lastObservedAt: 65,
                    observationScope: "previous-instance",
                  },
                ],
              },
            ],
          },
        ],
      },
    });
    const statistic = assetStatistics(data, "augments", 5, 1)[0];
    expect(statistic?.detail).toContain("Last observed before augment reset");
    expect(statistic?.detail).toContain("1:05");
    expect(statistic?.value).toBe("75");
  });
  it("opens the same accessible description on focus and includes the player owner", () => {
    const catalog = CatalogSchema.parse({
      items: { "1": { name: "Healing item", description: "A real description" } },
      spells: {},
      augments: {},
      runes: {},
    });
    render(<AssetIcon kind="items" id={1} data={fixture()} catalog={catalog} participantId={1} />);
    fireEvent.focus(screen.getByRole("button", { name: "Healing item" }));
    expect(screen.getByRole("tooltip").textContent).toContain("Ashe · One");
    expect(screen.getByRole("tooltip").textContent).toContain("A real description");
    expect(screen.getByRole("tooltip").textContent).not.toContain("Healing reduced");
    fireEvent.blur(screen.getByRole("button", { name: "Healing item" }));
    expect(screen.queryByRole("tooltip")).toBeNull();
  });
});
