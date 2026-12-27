import { describe, expect, it } from "vitest";
import { overviewFixture } from "./overviewFixture";
import { createOverviewProjection } from "./overviewProjection";

describe("overview projection", () => {
  it("projects all ten players at an exact event boundary without final values leaking backward", () => {
    const original = overviewFixture(),
      projection = createOverviewProjection(original);
    const moment = projection.at(20),
      first = moment.data.players[0],
      detail = moment.data.matchDetails?.players[0];
    expect(moment.data.players).toHaveLength(10);
    expect(first).toMatchObject({ expected: 25, kills: 1, deaths: 0, assists: 0 });
    expect(moment.data.players[1]?.assists).toBe(1);
    expect(detail?.items).toEqual([100]);
    expect(detail?.augments).toEqual([300]);
    expect(detail?.spells).toEqual([4, 32]);
    expect(detail?.values).toMatchObject({
      goldEarned: 500,
      level: 3,
      totalDamageDealtToChampions: 25,
    });
    expect(detail?.values.totalHeal).toBeUndefined();
    expect(moment.data.matchDetails?.teams[0]?.win).toBeUndefined();
    expect(moment.data.matchDetails?.teams[0]?.objectives.tower).toBeUndefined();
    expect(moment.data.events.every((e) => e[0] <= 20)).toBe(true);
    expect(moment.inventories.get(1)).toBe("reconstructed");
    expect(original.players[0]?.expected).toBe(1000);
  });
  it("rewinds purchases, sales, augments, attributes and counters without using future tooltip totals", () => {
    const projection = createOverviewProjection(overviewFixture());
    expect(projection.at(9).data.matchDetails?.players[0]?.items).toEqual([]);
    expect(projection.at(14).data.matchDetails?.players[0]?.augments).toEqual([]);
    expect(projection.at(30).data.matchDetails?.players[0]?.items).toEqual([]);
    expect(projection.at(40).data.matchDetails?.players[0]?.items).toEqual([200]);
    expect(projection.at(59).data.augmentTrackers?.players[0]?.augments[0]?.metrics).toEqual([]);
    const observed = projection.at(60);
    expect(
      observed.data.augmentTrackers?.players[0]?.augments[0]?.metrics.map((m) => m.value),
    ).toEqual([777]);
    expect(observed.data.augmentDamage).toBeUndefined();
    expect(observed.data.itemTrackers?.players[0]?.items[0]?.metrics).toEqual([]);
    expect(observed.stats?.final[0]?.values).toMatchObject({
      abilityPower: 120,
      goldEarned: 1800,
      totalHeal: 100,
    });
  });
  it("uses the first recorded counter sample when acquisition timing is missing", () => {
    const data = overviewFixture();
    const tracker = data.augmentTrackers;
    const metric = tracker?.players[0]?.augments[0]?.metrics[0];
    if (!tracker?.provenance || !metric) throw Error("Missing recorded sample");
    tracker.provenance.augmentAcquisitions = [];
    metric.history = [{ start: 10, samples: [{ time: 44, value: 5 }] }];
    const projection = createOverviewProjection(data);
    expect(projection.at(43).data.matchDetails?.players[0]?.augments).toEqual([]);
    expect(projection.at(44).data.matchDetails?.players[0]?.augments).toEqual([300]);
    expect(projection.at(99).data.matchDetails?.players[5]?.augments).toEqual([]);
    expect(tracker.provenance.augmentAcquisitions).toEqual([]);
  });
  it("restores the authoritative end result without rewriting its data", () => {
    const data = overviewFixture(),
      projection = createOverviewProjection(data);
    expect(projection.at(100).data).toBe(data);
    expect(projection.at(1000).data).toBe(data);
    expect(projection.at(100).data.matchDetails?.players[0]?.items).toEqual([200]);
    expect(projection.at(100).data.augmentDamage?.players[0]?.augments[0]?.damage).toBe(9999);
  });
  it("keeps incomplete inventory and unknown assists explicit", () => {
    const data = overviewFixture();
    data.matchDetails?.events.push({
      time: 15,
      participantId: 2,
      type: "ITEM_DESTROYED",
      itemId: 555,
    });
    const elimination = data.eliminations[0];
    if (elimination) delete elimination.assists;
    const moment = createOverviewProjection(data).at(25);
    expect(moment.inventories.get(2)).toBe("partial");
    expect(moment.data.matchDetails?.players[1]?.items).toEqual([]);
    expect(moment.data.players.every((player) => player.assists === null)).toBe(true);
  });
  it("preserves known items across undo and avoids duplicate detail/progression purchases", () => {
    const data = overviewFixture();
    data.progression.events.push({
      time: 10,
      participantId: 1,
      type: "ITEM_PURCHASED",
      itemId: 100,
    });
    data.matchDetails?.events.push({
      time: 25,
      participantId: 1,
      type: "ITEM_UNDO",
      beforeId: 100,
      afterId: 150,
    });
    const projection = createOverviewProjection(data);
    expect(projection.at(10).data.matchDetails?.players[0]?.items).toEqual([100]);
    expect(projection.at(25).data.matchDetails?.players[0]?.items).toEqual([150]);
  });
});

it("does not claim zero damage before a cumulative sample was first observed", () => {
  const data = overviewFixture();
  data.events = [];
  data.damageSamples = [{ time: 60, participantId: 1, cumulativeDamage: 150 }];
  const projection = createOverviewProjection(data);
  expect(projection.at(30).damageKnown.get(1)).toBe(false);
  expect(projection.at(60).damageKnown.get(1)).toBe(true);
  expect(projection.at(60).data.players[0]?.expected).toBe(150);
});

it("recomputes sampled augment stat peaks only from observations available at the cursor", () => {
  const data = overviewFixture();
  data.augmentStatBonuses = {
    schema: "league-augment-stat-bonuses/v1",
    revision: "verified",
    status: "partial",
    meaning: "sampled",
    players: [
      {
        participantId: 1,
        augmentId: 300,
        metrics: [
          {
            label: "Peak observed haste",
            value: 299.7,
            unit: "number",
            stat: "abilityHaste",
            observedAt: 100,
            acquiredAt: 15,
            sampleCount: 2,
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
  };
  const projection = createOverviewProjection(data);
  expect(projection.at(59).data.augmentStatBonuses?.players[0]?.metrics).toEqual([]);
  expect(projection.at(60).data.augmentStatBonuses?.players[0]?.metrics[0]).toMatchObject({
    value: 36,
    observedAt: 60,
    sampleCount: 1,
  });
  expect(projection.at(100).data.augmentStatBonuses?.players[0]?.metrics[0]?.value).toBe(299.7);
});

it("reconstructs Protein Shake peaks from only coherent native defense observations before the cursor", () => {
  const data = overviewFixture();
  data.nativeAttributes = {
    schema: "league-native-attributes/v1",
    revision: "one",
    status: "partial",
    observations: [
      { time: 20, participantId: 1, values: { bonusArmor: 10, bonusMagicResistance: 10 } },
      { time: 60, participantId: 1, values: { bonusArmor: 100, bonusMagicResistance: 50 } },
      { time: 90, participantId: 1, values: { bonusArmor: 200, bonusMagicResistance: 200 } },
    ],
  };
  data.augmentStatBonuses = {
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
            label: "Peak observed healing and shielding",
            value: 165,
            unit: "percent",
            stat: "healShieldPower",
            observedAt: 90,
            acquiredAt: 30,
            sampleCount: 2,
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
  };
  const projection = createOverviewProjection(data);
  expect(projection.at(59).data.augmentStatBonuses?.players[0]?.metrics).toEqual([]);
  expect(projection.at(60).data.augmentStatBonuses?.players[0]?.metrics[0]?.value).toBe(77.5);
  expect(projection.at(85).data.augmentStatBonuses?.players[0]?.metrics[0]?.value).toBe(77.5);
  expect(projection.at(85).data.nativeAttributes?.observations).toHaveLength(2);
  expect(projection.at(90).data.augmentStatBonuses?.players[0]?.metrics[0]?.value).toBe(165);
});
