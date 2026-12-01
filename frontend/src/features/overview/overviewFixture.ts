import { MatchDataSchema } from "../../domain/model";

export function overviewFixture() {
  const people = Array.from({ length: 10 }, (_, index) => ({
    id: index + 1,
    champion: `Champion${index + 1}`,
    summoner: `Player${index + 1}`,
    team: index < 5 ? "100" : "200",
    kills: 9,
    deaths: 8,
    assists: 7,
    expected: 1000,
    decoded: 1000,
  }));
  return MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "complete",
    duration: 100,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: people,
    events: [
      [5, 1, 6, 10],
      [20, 1, 6, 15],
      [90, 6, 1, 5],
    ],
    eliminations: [
      { time: 20, killer: 1, victim: 6, assists: [2] },
      { time: 90, killer: 6, victim: 1, assists: [7] },
    ],
    matchDetails: {
      players: people.map((p) => ({
        id: p.id,
        values: { goldEarned: 8888, totalHeal: 999 },
        items: p.id === 1 ? [200] : [999],
        spells: [4, 32],
        augments: p.id === 1 ? [300] : [400],
      })),
      teams: [{ id: 100, win: true, objectives: { tower: { kills: 4 } } }],
      events: [
        { time: 10, participantId: 1, type: "ITEM_PURCHASED", itemId: 100 },
        { time: 30, participantId: 1, type: "ITEM_SOLD", itemId: 100 },
        { time: 40, participantId: 1, type: "ITEM_PURCHASED", itemId: 200 },
      ],
    },
    advancedStats: {
      schema: "league-advanced-stats/v1",
      matchId: "NA1_123",
      final: people.map((p) => ({ id: p.id, values: { goldEarned: 8888, totalHeal: 999 } })),
      snapshots: [
        {
          time: 0,
          players: people.map((p) => ({
            id: p.id,
            values: { abilityPower: 0, totalGold: 500, level: 3 },
          })),
        },
        {
          time: 60,
          players: people.map((p) => ({
            id: p.id,
            values: { abilityPower: 120, totalGold: 1800, totalHeal: 100, level: 10 },
          })),
        },
        {
          time: 100,
          players: people.map((p) => ({
            id: p.id,
            values: { abilityPower: 999, totalGold: 8888, totalHeal: 999 },
          })),
        },
      ],
    },
    augmentTrackers: {
      status: "available",
      provenance: {
        augmentAcquisitions: [
          { participantId: 1, augmentId: 300, firstObservedAt: 15 },
          { participantId: 6, augmentId: 400, firstObservedAt: 80 },
        ],
      },
      players: [
        {
          participantId: 1,
          augments: [
            {
              augmentId: 300,
              status: "available",
              metrics: [
                { label: "Damage", unit: "damage", value: 777, lastObservedAt: 60 },
                { label: "Unknown time", unit: "damage", value: 888 },
              ],
            },
          ],
        },
      ],
    },
    augmentDamage: {
      players: [{ participantId: 1, augments: [{ augmentId: 300, damage: 9999 }] }],
    },
    itemTrackers: {
      status: "available",
      players: [
        {
          participantId: 1,
          items: [
            {
              itemId: 100,
              status: "available",
              metrics: [{ label: "Healing", unit: "healing", value: 999, lastObservedAt: 99 }],
            },
          ],
        },
      ],
    },
    ks: {
      status: "available",
      events: [{ time: 20, killer: 1, victim: 6, classification: "ks" }],
      players: [{ participantId: 1, ks: 9, assessedKills: 9 }],
    },
  });
}
