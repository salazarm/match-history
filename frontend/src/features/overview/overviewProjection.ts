import { at, indexMatch, type Point } from "../../domain/analysis";
import type { AdvancedStats, MatchData, MatchDetails } from "../../domain/model";

type Values = MatchDetails["players"][number]["values"];
type Entry<T> = { time: number; value: T };
type Counters = Record<"kills" | "deaths" | "assists" | "ks" | "assessed", Point[]>;
type InventorySnapshot = { items: number[]; partial: boolean };
type BonusMetric = NonNullable<
  MatchData["augmentStatBonuses"]
>["players"][number]["metrics"][number];
const emptyCounters = (): Counters => ({
  kills: [],
  deaths: [],
  assists: [],
  ks: [],
  assessed: [],
});
export type InventoryEvidence = "final" | "reconstructed" | "partial" | "unavailable";
export type OverviewMoment = {
  data: MatchData;
  stats: AdvancedStats | undefined;
  time: number;
  final: boolean;
  inventories: Map<number, InventoryEvidence>;
  damageKnown: Map<number, boolean>;
};
function upperBound<T>(entries: T[], time: number, timestamp: (entry: T) => number): number {
  let low = 0,
    high = entries.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    const entry = entries[middle];
    if (entry !== undefined && timestamp(entry) <= time) low = middle + 1;
    else high = middle;
  }
  return low;
}
function prefix<T>(entries: T[], time: number, timestamp: (entry: T) => number): T[] {
  return entries.slice(0, upperBound(entries, time, timestamp));
}
function latest<T>(entries: Entry<T>[] | undefined, time: number): T | undefined {
  if (!entries?.length) return undefined;
  let low = 0,
    high = entries.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if ((entries[middle]?.time ?? Infinity) <= time) low = middle + 1;
    else high = middle;
  }
  return entries[low - 1]?.value;
}
const add = (points: Point[], time: number) =>
  points.push({ time, value: (points.at(-1)?.value ?? 0) + 1 });
const aliases: [string, string][] = [
  ["totalGold", "goldEarned"],
  ["minionsKilled", "totalMinionsKilled"],
  ["jungleMinionsKilled", "neutralMinionsKilled"],
  ["level", "champLevel"],
];
function distinct(items: (number | null)[]) {
  return [...new Set(items.filter((id): id is number => typeof id === "number" && id > 0))];
}
export function createOverviewProjection(data: MatchData, suppliedStats?: AdvancedStats) {
  const stats = suppliedStats ?? data.advancedStats;
  const details = stats?.details ?? data.matchDetails;
  const damage = indexMatch(data).cumulative;
  const damageEvents = data.events.toSorted((a, b) => a[0] - b[0]);
  const samples = data.damageSamples.toSorted((a, b) => a.time - b.time);
  const eliminations = data.eliminations.toSorted((a, b) => a.time - b.time);
  const ksEvents = data.ks.events.toSorted((a, b) => a.time - b.time);
  const frames = (stats?.snapshots ?? []).toSorted((a, b) => a.time - b.time);
  const nativeObservations = (data.nativeAttributes?.observations ?? []).toSorted(
    (a, b) => a.time - b.time,
  );
  const progressionEvents = data.progression.events.toSorted((a, b) => a.time - b.time);
  const purchases = data.progression.purchases.toSorted((a, b) => a.time - b.time);
  const counters = new Map(data.players.map((player) => [player.id, emptyCounters()]));
  let unknownAssistsAt = Infinity;
  for (const event of eliminations) {
    const killer = event.killer === null ? undefined : counters.get(event.killer);
    const victim = counters.get(event.victim);
    if (killer) add(killer.kills, event.time);
    if (victim) add(victim.deaths, event.time);
    if (!event.assists) unknownAssistsAt = Math.min(unknownAssistsAt, event.time);
    for (const id of event.assists ?? []) {
      const person = counters.get(id);
      if (person) add(person.assists, event.time);
    }
  }
  for (const event of ksEvents) {
    const person = event.killer === null ? undefined : counters.get(event.killer);
    if (!person) continue;
    if (event.classification === "ks") add(person.ks, event.time);
    if (event.classification !== "unknown") add(person.assessed, event.time);
  }
  const attributes = new Map<number, Entry<Values>[]>();
  for (const player of data.players) attributes.set(player.id, []);
  const workingAttributes = new Map<number, Values>();
  for (const frame of frames) {
    if (frame.time < 0 || frame.time > data.duration) continue;
    for (const person of frame.players) {
      const values = { ...workingAttributes.get(person.id), ...person.values };
      workingAttributes.set(person.id, values);
      attributes.get(person.id)?.push({ time: frame.time, value: values });
    }
  }
  const builds = new Map<number, Entry<InventorySnapshot>[]>();
  for (const player of data.players) builds.set(player.id, []);
  const counts = new Map<number, Map<number, number>>();
  const incomplete = new Set<number>();
  const buildEvents = [
    ...(details?.events ?? []),
    ...data.progression.events.filter(
      (event) =>
        event.itemId &&
        !details?.events.some(
          (other) =>
            other.time === event.time &&
            other.participantId === event.participantId &&
            other.itemId === event.itemId,
        ),
    ),
  ];
  const playersWithBuildEvents = new Set(
    buildEvents
      .filter((event) => event.itemId || event.type === "ITEM_UNDO")
      .map((event) => event.participantId),
  );
  const events = [
    ...buildEvents,
    ...purchases.filter((event) => !playersWithBuildEvents.has(event.participantId)),
  ].sort((a, b) => a.time - b.time);
  const remove = (inventory: Map<number, number>, id: number, participantId: number) => {
    const count = inventory.get(id) ?? 0;
    if (!count) incomplete.add(participantId);
    else if (count === 1) inventory.delete(id);
    else inventory.set(id, count - 1);
  };
  for (const event of events) {
    const inventory = counts.get(event.participantId) ?? new Map<number, number>();
    counts.set(event.participantId, inventory);
    const kind = event.type ?? event.action;
    let changed = false;
    if (
      (kind === "ITEM_PURCHASED" || kind === "purchased" || kind === "purchase") &&
      event.itemId
    ) {
      inventory.set(event.itemId, (inventory.get(event.itemId) ?? 0) + 1);
      changed = true;
    } else if (
      (kind === "ITEM_SOLD" ||
        kind === "ITEM_DESTROYED" ||
        kind === "sold" ||
        kind === "destroyed") &&
      event.itemId
    ) {
      remove(inventory, event.itemId, event.participantId);
      changed = true;
    } else if (kind === "ITEM_UNDO") {
      if (event.beforeId) remove(inventory, event.beforeId, event.participantId);
      if (event.afterId) inventory.set(event.afterId, (inventory.get(event.afterId) ?? 0) + 1);
      changed = true;
    }
    if (changed)
      builds.get(event.participantId)?.push({
        time: event.time,
        value: {
          items: [...inventory.keys()],
          partial:
            incomplete.has(event.participantId) || !playersWithBuildEvents.has(event.participantId),
        },
      });
  }
  const validatedBuilds = new Set<number>();
  for (const person of details?.players ?? []) {
    const last = builds.get(person.id)?.at(-1)?.value;
    const expected = distinct(person.items).sort((a, b) => a - b);
    if (
      last &&
      !last.partial &&
      JSON.stringify([...last.items].sort((a, b) => a - b)) === JSON.stringify(expected)
    )
      validatedBuilds.add(person.id);
  }
  // An observed effect proves ownership by that instant, never at an earlier level or offer.
  // Keep these bounds separate from acquisition provenance and interval statistics.
  const observed = new Map<number, Map<number, number>>();
  function observe(owner: number, id: number, time: number | null | undefined) {
    if (time == null || time < 0 || time > data.duration) return;
    const picks = observed.get(owner) ?? new Map<number, number>();
    picks.set(id, Math.min(time, picks.get(id) ?? Infinity));
    observed.set(owner, picks);
  }
  const provenance = data.augmentTrackers?.provenance;
  for (const row of provenance?.augmentAcquisitions ?? [])
    observe(row.participantId, row.augmentId, row.firstObservedAt);
  for (const row of provenance?.pandoraGrants ?? [])
    observe(row.participantId, row.pandoraId, row.firstObservedAt);
  for (const row of [...(provenance?.transmuteGrants ?? []), ...(provenance?.soulGrants ?? [])])
    observe(row.participantId, row.grantingAugmentId, row.firstObservedAt);
  for (const row of data.augmentStatBonuses?.players ?? [])
    for (const metric of row.metrics) observe(row.participantId, row.augmentId, metric.acquiredAt);
  for (const row of data.casts?.augmentActivations ?? [])
    observe(row.participantId, row.augmentId, row.start);
  for (const person of data.augmentTrackers?.players ?? [])
    for (const augment of person.augments)
      for (const metric of augment.metrics) {
        for (const period of metric.history ?? [])
          observe(person.participantId, augment.augmentId, period.samples[0]?.time);
        if (metric.value !== null)
          observe(person.participantId, augment.augmentId, metric.lastObservedAt);
      }
  const observedAugments = new Map(
    [...observed].map(([owner, picks]) => [owner, [...picks].sort((a, b) => a[1] - b[1])]),
  );
  const bonusPeaks = new Map<BonusMetric, Entry<BonusMetric>[]>();
  for (const person of data.augmentStatBonuses?.players ?? []) {
    for (const metric of person.metrics) {
      const values: Entry<BonusMetric>[] = [];
      let peak: BonusMetric | undefined;
      let sampleCount = 0;
      const formula = metric.formula;
      const readings: Array<{ time: number; value: number }> = [];
      if ("inputStat" in formula) {
        for (const frame of frames) {
          const input = frame.players.find((player) => player.id === person.participantId)?.values[
            formula.inputStat
          ];
          if (typeof input === "number" && Number.isFinite(input))
            readings.push({ time: frame.time, value: input * formula.coefficient });
        }
      } else {
        for (const observation of nativeObservations) {
          if (observation.participantId !== person.participantId) continue;
          readings.push({
            time: observation.time,
            value:
              formula.constant +
              formula.armorCoefficient * observation.values.bonusArmor +
              formula.magicResistCoefficient * observation.values.bonusMagicResistance,
          });
        }
      }
      readings.sort((a, b) => a.time - b.time);
      for (const reading of readings) {
        if (
          reading.time < metric.acquiredAt ||
          (metric.validBefore !== undefined && reading.time >= metric.validBefore) ||
          reading.time > data.duration ||
          !Number.isFinite(reading.value)
        )
          continue;
        sampleCount += 1;
        if (!peak || reading.value >= peak.value)
          peak = { ...metric, value: reading.value, observedAt: reading.time, sampleCount };
        values.push({ time: reading.time, value: { ...peak, sampleCount } });
      }
      bonusPeaks.set(metric, values);
    }
  }
  function atTime(requestedTime: number): OverviewMoment {
    const time = Math.max(0, Math.min(data.duration, requestedTime));
    const final = time >= data.duration;
    if (final)
      return {
        data,
        stats,
        time,
        final,
        inventories: new Map(
          data.players.map((p) => [
            p.id,
            details?.players.some((person) => person.id === p.id) ? "final" : "unavailable",
          ]),
        ),
        damageKnown: new Map(data.players.map((p) => [p.id, true])),
      };
    const inventories = new Map<number, InventoryEvidence>();
    const damageKnown = new Map(
      data.players.map((p) => [
        p.id,
        !data.damageSamples.length || (damage.get(p.id)?.[0]?.time ?? Infinity) <= time,
      ]),
    );
    const players = data.players.map((person) => {
      const count = counters.get(person.id);
      const amount = at(damage.get(person.id), time);
      return {
        ...person,
        kills: at(count?.kills, time),
        deaths: at(count?.deaths, time),
        assists: time < unknownAssistsAt ? at(count?.assists, time) : null,
        expected: amount,
        decoded: amount,
      };
    });
    const snapshots = prefix(frames, time, (entry) => entry.time);
    const selectedDetails: MatchDetails = {
      ...details,
      players: players.map((person) => {
        const original = details?.players.find((p) => p.id === person.id);
        const observed = { ...latest(attributes.get(person.id), time) };
        for (const [source, target] of aliases)
          if (observed[source] !== undefined) observed[target] = observed[source] ?? null;
        observed.totalDamageDealtToChampions = person.expected;
        observed.totalDamageDoneToChampions = person.expected;
        const build = latest(builds.get(person.id), time);
        const status: InventoryEvidence = build
          ? validatedBuilds.has(person.id) && !build.partial
            ? "reconstructed"
            : "partial"
          : validatedBuilds.has(person.id)
            ? "reconstructed"
            : builds.get(person.id)?.length
              ? "partial"
              : "unavailable";
        inventories.set(person.id, status);
        const augments = (observedAugments.get(person.id) ?? [])
          .filter(([, firstSeen]) => firstSeen <= time)
          .map(([id]) => id);
        return {
          id: person.id,
          skinId: original?.skinId,
          values: observed,
          items: build?.items ?? [],
          spells: original?.spells ?? [],
          augments,
        };
      }),
      teams: [...new Set(players.map((p) => p.team))].map((team) => ({
        id: Number(team),
        objectives: {
          champion: {
            kills: players.filter((p) => p.team === team).reduce((sum, p) => sum + p.kills, 0),
          },
        },
        bans: [],
      })),
      events: prefix(events, time, (entry) => entry.time),
    };
    const selectedStats: AdvancedStats | undefined = stats
      ? {
          ...stats,
          final: selectedDetails.players.map((p) => ({ id: p.id, values: p.values })),
          snapshots,
          details: selectedDetails,
        }
      : undefined;
    const trimMetrics = (
      metrics: NonNullable<
        MatchData["augmentTrackers"]
      >["players"][number]["augments"][number]["metrics"],
    ) =>
      metrics.filter(
        (metric) => typeof metric.lastObservedAt === "number" && metric.lastObservedAt <= time,
      );
    const projected: MatchData = {
      ...data,
      players,
      matchDetails: selectedDetails,
      advancedStats: selectedStats,
      events: prefix(damageEvents, time, (entry) => entry[0]),
      damageSamples: prefix(samples, time, (entry) => entry.time),
      eliminations: prefix(eliminations, time, (entry) => entry.time),
      progression: {
        ...data.progression,
        events: prefix(progressionEvents, time, (entry) => entry.time),
        purchases: prefix(purchases, time, (entry) => entry.time),
      },
      augmentTrackers: data.augmentTrackers
        ? {
            ...data.augmentTrackers,
            players: data.augmentTrackers.players.map((person) => ({
              ...person,
              augments: person.augments.map((augment) => ({
                ...augment,
                metrics: trimMetrics(augment.metrics),
              })),
            })),
          }
        : data.augmentTrackers,
      itemTrackers: data.itemTrackers
        ? {
            ...data.itemTrackers,
            players: data.itemTrackers.players.map((person) => ({
              ...person,
              items: person.items.map((item) => ({ ...item, metrics: trimMetrics(item.metrics) })),
            })),
          }
        : data.itemTrackers,
      augmentDamage: undefined,
      nativeAttributes: data.nativeAttributes
        ? {
            ...data.nativeAttributes,
            observations: data.nativeAttributes.observations.filter(
              (observation) => observation.time <= time,
            ),
          }
        : data.nativeAttributes,
      augmentStatBonuses: data.augmentStatBonuses
        ? {
            ...data.augmentStatBonuses,
            players: data.augmentStatBonuses.players.map((person) => ({
              ...person,
              metrics: person.metrics.flatMap((metric) => {
                const observed = latest(bonusPeaks.get(metric), time);
                return observed ? [observed] : [];
              }),
            })),
          }
        : undefined,
      ks: {
        ...data.ks,
        events: prefix(ksEvents, time, (entry) => entry.time),
        players: players.map((person) => ({
          participantId: person.id,
          ks: at(counters.get(person.id)?.ks, time),
          assessedKills: at(counters.get(person.id)?.assessed, time),
        })),
      },
      spikes: [],
    };
    return { data: projected, stats: selectedStats, time, final, inventories, damageKnown };
  }
  return { at: atTime };
}
