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
  it("shows passed and rerolled cards only for your recorded pick", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "available",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 1071,
                status: "available",
                metrics: [{ label: "Healing", value: 327, unit: "healing" }],
              },
            ],
          },
        ],
      },
    });
    data.players = data.players.map((p) => ({ ...p, isSelf: true }));
    data.augmentChoices = [{ picked: 1071, passed: [67, 1375], rerolled: [1041] }];
    const catalog = CatalogSchema.parse({
      augments: {
        "1071": { name: "Scopier Weapons" },
        "67": { name: "Rabble Rousing" },
        "1375": { name: "Soul Eater" },
        "1041": { name: "Goliath" },
      },
      items: {},
      spells: {},
      runes: {},
    });
    render(<AssetIcon kind="augments" id={1071} participantId={1} data={data} catalog={catalog} />);
    fireEvent.mouseEnter(screen.getByRole("button", { name: "Scopier Weapons" }));
    expect(screen.getByRole("tab", { name: "Stats", selected: true })).toBeTruthy();
    expect(screen.getByText("327")).toBeTruthy();
    expect(screen.queryByText("Passed")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Passed and rerolled" }));
    expect(screen.queryByText("327")).toBeNull();
    expect(screen.getByText("Passed")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Soul Eater" })).toBeTruthy();
    expect(screen.getByText("Rerolled")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Goliath" })).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("tab", { name: "Passed and rerolled" }), {
      key: "ArrowLeft",
    });
    expect(screen.getByText("327")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Passed and rerolled" }));
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.mouseEnter(screen.getByRole("button", { name: "Scopier Weapons" }));
    expect(screen.getByRole("tab", { name: "Stats", selected: true })).toBeTruthy();
  });
  it.each([
    [null, "Unavailable"],
    [0, "0"],
    [327, "327"],
  ])(
    "distinguishes a missing Forged bonus damage counter from recorded values",
    (value, expected) => {
      const data = MatchDataSchema.parse({
        ...fixture(),
        augmentTrackers: {
          status: "partial",
          players: [
            {
              participantId: 1,
              augments: [
                {
                  augmentId: 2127,
                  status: value === null ? "unavailable" : "available",
                  metrics: [{ label: "Bonus Damage", kind: "damage-dealt", unit: "damage", value }],
                },
              ],
            },
          ],
        },
      });
      const rows = assetStatistics(data, "augments", 2127, 1);
      expect(rows.filter((row) => row.label === "Bonus Damage").map((row) => row.value)).toEqual([
        expected,
      ]);
      expect(assetStatistics(data, "augments", 2127, 1, 20)).toEqual([]);
    },
  );

  it("shows Witchful Thinking AP at the selected level during verified ownership", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      nativeAttributes: {
        schema: "league-native-attributes/v1",
        revision: "one",
        status: "partial",
        observations: [],
        provenance: {
          source: "recorded-hero-replication",
          build: "16.23.841.8428",
          supported: true,
        },
      },
      progression: {
        events: [
          { participantId: 1, time: 10, level: 3 },
          { participantId: 1, time: 40, level: 11 },
        ],
      },
      augmentTrackers: {
        status: "available",
        players: [],
        provenance: {
          augmentAcquisitions: [
            { participantId: 1, augmentId: 1097, firstObservedAt: 20 },
            { participantId: 1, augmentId: 317, firstObservedAt: 80 },
          ],
        },
      },
    });
    const shown = (time: number, from?: number) =>
      assetStatistics(data, "augments", 1097, 1, time, from).find(
        (stat) => stat.label === "Estimated ability power granted",
      )?.value;
    expect(shown(19)).toBeUndefined();
    expect(shown(20)).toBe("+27.06 AP");
    expect(shown(50, 45)).toBe("+55.29 AP");
    expect(shown(80)).toBeUndefined();
  });
  it("excludes the mixed Stormsurge acquisition interval and stops counting at replacement", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "available",
        provenance: {
          augmentAcquisitions: [
            { participantId: 1, augmentId: 3150, firstObservedAt: 20 },
            { participantId: 1, augmentId: 12317, firstObservedAt: 80 },
          ],
        },
      },
      itemTrackers: {
        status: "available",
        players: [
          {
            participantId: 1,
            items: [
              {
                itemId: 4646,
                status: "available",
                metrics: [
                  {
                    label: "Damage to Champions",
                    kind: "damage-dealt",
                    scope: "champions",
                    unit: "damage",
                    value: 600,
                    history: [
                      {
                        start: 10,
                        samples: [
                          { time: 15, value: 80 },
                          { time: 30, value: 100 },
                          { time: 35, value: 125 },
                        ],
                      },
                      {
                        start: 40,
                        samples: [
                          { time: 50, value: 200 },
                          { time: 60, value: 300 },
                          { time: 81, value: 500 },
                        ],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    });
    const label = "Recorded upgraded Stormsurge damage";
    expect(assetStatistics(data, "augments", 3150, 1, 90)).toContainEqual(
      expect.objectContaining({
        label,
        value: "325",
        detail: expect.stringContaining("Partial coverage"),
      }),
    );
    expect(assetStatistics(data, "augments", 3150, 1, 90, 50)).toContainEqual(
      expect.objectContaining({ label, value: "100" }),
    );
  });

  it("uses counter deltas and timed hits in a range while preserving endpoint stats", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      events: [
        [18, 1, 2, 10],
        [20, 1, 2, 20],
        [50, 1, 2, 30],
        [55, 1, 2, 40],
      ],
      itemTrackers: {
        status: "available",
        players: [
          {
            participantId: 1,
            items: [
              {
                itemId: 6653,
                status: "available",
                metrics: [
                  {
                    label: "Burn damage",
                    value: 120,
                    unit: "damage",
                    kind: "damage-dealt",
                    history: [
                      {
                        start: 10,
                        samples: [
                          { time: 20, value: 30 },
                          { time: 28, value: 50 },
                        ],
                      },
                      {
                        start: 35,
                        samples: [
                          { time: 50, value: 60 },
                          { time: 80, value: 70 },
                        ],
                      },
                    ],
                  },
                  {
                    label: "Ability haste",
                    value: 8,
                    unit: "number",
                    kind: "stat",
                    history: [
                      {
                        start: 10,
                        samples: [
                          { time: 20, value: 3 },
                          { time: 50, value: 5 },
                        ],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
      augmentDamage: {
        eventAttributions: [2098, 1225].flatMap((augmentId) =>
          [0, 1, 2, 3].map((eventIndex) => ({ eventIndex, augmentId })),
        ),
        players: [
          {
            participantId: 1,
            augments: [
              { augmentId: 2098, damage: 100 },
              { augmentId: 1225, damage: 100, instances: 4 },
            ],
          },
        ],
      },
    });
    expect(assetStatistics(data, "items", 6653, 1, 50)).toMatchObject([
      { label: "Burn damage", value: "110" },
      { label: "Ability haste", value: "5" },
    ]);
    const [damage, haste] = assetStatistics(data, "items", 6653, 1, 50, 20);
    expect(damage).toMatchObject({ label: "Burn damage", value: "80" });
    expect(damage?.detail).toContain("Selected range 0:20–0:50");
    expect(haste).toMatchObject({ label: "Ability haste", value: "5" });
    expect(haste?.detail).not.toContain("Selected range");
    expect(assetStatistics(data, "augments", 2098, 1, 50)[0]?.value).toBe("60");
    expect(assetStatistics(data, "augments", 2098, 1, 50, 20)[0]?.value).toBe("30");
    expect(assetStatistics(data, "augments", 1225, 1, 50)).toContainEqual(
      expect.objectContaining({ label: "Identified effect instances", value: "3" }),
    );
    expect(assetStatistics(data, "augments", 1225, 1, 50, 20)).toContainEqual(
      expect.objectContaining({ label: "Identified effect instances", value: "1" }),
    );
  });

  it("names Pandora's recorded grants at the selected time", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "available",
        provenance: {
          pandoraGrants: [
            { participantId: 1, pandoraId: 12317, augmentId: 2141, firstObservedAt: 45 },
            { participantId: 1, pandoraId: 12317, augmentId: 2099, firstObservedAt: 60 },
            { participantId: 2, pandoraId: 12317, augmentId: 17, firstObservedAt: 45 },
          ],
        },
      },
    });
    const catalog = CatalogSchema.parse({
      items: {},
      spells: {},
      runes: {},
      augments: {
        "12317": { name: "Pandora's Box" },
        "2141": {
          name: "Ultra Hydra",
          icon: "/assets/loadouts/augments-2141.png",
          description: "Hydra details",
        },
        "2099": { name: "Rite of Ascension" },
      },
    });
    render(
      <AssetIcon
        kind="augments"
        id={12317}
        participantId={1}
        time={50}
        data={data}
        catalog={catalog}
      />,
    );
    fireEvent.mouseEnter(screen.getByRole("button", { name: "Pandora's Box" }));
    const tooltip = screen.getByRole("dialog", { name: "Pandora's Box" });
    expect(tooltip.textContent).toContain("Ultra Hydra");
    expect(tooltip.textContent).not.toContain("Rite of Ascension");
    expect(tooltip.textContent).not.toContain("Augment 17");
    const reward = screen.getByRole("button", { name: "Ultra Hydra" });
    expect(reward.querySelector(".mo-augment-icon img")?.getAttribute("src")).toBe(
      "/assets/loadouts/augments-2141.png",
    );
    fireEvent.mouseEnter(tooltip);
    fireEvent.mouseEnter(reward);
    expect(screen.getByRole("tooltip").textContent).toContain("Hydra details");
  });
  it("renders the native quest counter with its actual source rather than an inferred effect total", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentTrackers: {
        status: "available",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 2102,
                status: "available",
                metrics: [
                  {
                    label: "Burn Damage Dealt",
                    value: 7905,
                    unit: "damage",
                    kind: "damage-dealt",
                    source: "recorded-quest-progress",
                    sourceQuestId: 3826666625,
                    lastObservedAt: 90,
                  },
                ],
              },
            ],
          },
        ],
      },
    });
    expect(assetStatistics(data, "augments", 2102, 1)[0]).toMatchObject({
      label: "Burn Damage Dealt",
      value: "7,905",
    });
    expect(assetStatistics(data, "augments", 2102, 1)[0]?.detail).toContain(
      "Recorded quest progress",
    );
  });
  it("formats Protein Shake's native-defense peak as a percentage", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentStatBonuses: {
        schema: "league-augment-stat-bonuses/v1",
        revision: "one",
        status: "partial",
        meaning: "observed",
        players: [
          {
            participantId: 1,
            augmentId: 1324,
            metrics: [
              {
                label: "Peak observed heal and shield power",
                value: 136.4749947,
                unit: "percent",
                stat: "healShieldPower",
                observedAt: 90,
                acquiredAt: 30,
                sampleCount: 20,
                source: "calculated-from-recorded-replay-attributes",
                formula: {
                  kind: "bonus-defenses",
                  constant: 25,
                  armorCoefficient: 0.35,
                  magicResistCoefficient: 0.35,
                  calculation: "BonusHSPower",
                },
              },
            ],
          },
        ],
      },
    });
    const metric = assetStatistics(data, "augments", 1324, 1)[0];
    expect(metric?.value).toBe("136.47%");
    expect(metric?.detail).toContain("20 replay updates after acquisition");
  });

  it("shows a sampled peak bonus with calculated provenance instead of labeling it a recorded counter", () => {
    const data = MatchDataSchema.parse({
      ...fixture(),
      augmentStatBonuses: {
        schema: "league-augment-stat-bonuses/v1",
        revision: "one",
        status: "partial",
        meaning: "Peak among recorded post-acquisition snapshots",
        players: [
          {
            participantId: 1,
            augmentId: 1030,
            metrics: [
              {
                label: "Peak observed ability haste from ability power",
                value: 221.7,
                unit: "number",
                stat: "abilityHaste",
                observedAt: 90,
                acquiredAt: 30,
                sampleCount: 6,
                source: "calculated-from-recorded-snapshots",
                formula: {
                  inputStat: "abilityPower",
                  coefficient: 0.3,
                  calculation: "APToHasteConversionCalc",
                },
              },
            ],
          },
        ],
      },
    });
    const metrics = assetStatistics(data, "augments", 1030, 1);
    expect(metrics).toHaveLength(1);
    expect(metrics[0]?.value).toBe("221.7");
    expect(metrics[0]?.detail).toContain("Calculated peak observed at 1:30");
    expect(metrics[0]?.detail).toContain("6 recorded observations after acquisition");
    expect(assetStatistics(data, "augments", 1030, 2)).toEqual([]);
  });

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
            augments: [
              {
                augmentId: 5,
                damage: 200,
                instances: 3,
                metric: "associated",
                championsHit: 2,
                firstHitAt: 67,
                lastHitAt: 85,
                largestHit: 100,
              },
            ],
          },
        ],
      },
    });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Healing",
      "Associated effect damage",
      "Identified effect instances",
    ]);
    const augment = data.augmentTrackers?.players[0]?.augments[0];
    if (!augment) throw Error("fixture");
    augment.metrics.push({ label: "Damage dealt", value: 0, unit: "damage", kind: "damage-dealt" });
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Healing",
      "Damage dealt",
      "Identified effect instances",
    ]);
    expect(assetStatistics(data, "augments", 5, 1).at(-1)).toMatchObject({
      value: "3",
      detail: "Largest hit 100 · 1:07–1:25",
    });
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
      "Identified effect instances",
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
      "Identified effect instances",
    ]);
    const total = augment.metrics.find((metric) => metric.kind === "damage-dealt");
    if (!total) throw Error("fixture");
    total.value = 0;
    expect(assetStatistics(data, "augments", 5, 1).map((item) => item.label)).toEqual([
      "Additional True Damage per Hit",
      "Damage Dealt",
      "Identified effect instances",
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
