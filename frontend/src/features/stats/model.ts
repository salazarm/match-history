import {
  RIOT_HASTE_UNVERIFIED,
  unverifiedChampionAttributes,
} from "../../domain/attributeEvidence";
import type { MatchData } from "../../domain/model";
import { groups, type StatDefinition } from "./definitions";

type Player = MatchData["players"][number];
type Extra = MatchData["advancedStats"];
type Frame = { time: number; values: Record<string, number> };
export type Statistic = { value: number | null; text: string; source: string };
export type StatSnapshot = {
  frameTime: number | null;
  get(player: Player, definition: StatDefinition): Statistic;
};
const clock = (time: number) =>
  `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`;
const finite = (value: number | boolean | null | undefined): number | null =>
  typeof value === "boolean"
    ? Number(value)
    : typeof value === "number" && Number.isFinite(value)
      ? value
      : null;
const sum = (values: (number | null)[]) =>
  values.every((value) => value !== null)
    ? values.reduce<number>((total, value) => total + (value ?? 0), 0)
    : null;
function result(value: number | null, definition: StatDefinition, source: string): Statistic {
  const format = definition[4];
  return {
    value,
    source,
    text:
      value === null
        ? "—"
        : format === "percent"
          ? `${value.toFixed(1)}%`
          : format === "ratio"
            ? value.toFixed(2)
            : format === "bool"
              ? value
                ? "Yes"
                : "No"
              : format === "seconds"
                ? clock(value)
                : Math.floor(value).toLocaleString(),
  };
}
function latest(frames: Frame[], time: number): Frame {
  let lo = 0,
    hi = frames.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((frames[mid]?.time ?? Infinity) <= time) lo = mid + 1;
    else hi = mid;
  }
  return frames[Math.max(0, lo - 1)] ?? { time: 0, values: {} };
}
export function createStatsModel(data: MatchData) {
  const damage = new Map<number, Frame[]>(),
    combat = new Map<number, Frame[]>(),
    levels = new Map<number, Frame[]>(),
    purchases = new Map<number, Frame[]>();
  const haveDamage = data.events.length > 0;
  const haveCombat =
    data.eliminations.length > 0 || data.players.every((player) => player.kills === 0);
  const assistsKnown = data.eliminations.every((event) => Array.isArray(event.assists));
  for (const player of data.players) {
    damage.set(player.id, [
      {
        time: 0,
        values: {
          out: 0,
          incoming: 0,
          instances: 0,
          attacks: 0,
          spells: 0,
          unknown: 0,
          attackDamage: 0,
          spellDamage: 0,
          unknownDamage: 0,
          largestHit: 0,
        },
      },
    ]);
    combat.set(player.id, [
      {
        time: 0,
        values: {
          kills: 0,
          deaths: 0,
          assists: 0,
          spree: 0,
          largestSpree: 0,
          sprees: 0,
          firstBlood: 0,
          firstBloodAssist: 0,
        },
      },
    ]);
    levels.set(player.id, [{ time: 0, values: {} }]);
    purchases.set(player.id, [{ time: 0, values: { purchases: 0 } }]);
  }
  const push = (
    map: Map<number, Frame[]>,
    id: number | null,
    time: number,
    update: (values: Record<string, number>) => void,
  ) => {
    if (id === null) return;
    const frames = map.get(id);
    if (!frames) return;
    const values = { ...frames[frames.length - 1]?.values };
    update(values);
    frames.push({ time, values });
  };
  for (const [time, source, target, amount, , kind] of [...data.events].sort(
    (a, b) => a[0] - b[0],
  )) {
    if (!damage.has(source) || !damage.has(target)) continue;
    push(damage, source, time, (values) => {
      values.out = Math.fround((values.out ?? 0) + amount);
      values.instances = (values.instances ?? 0) + 1;
      values.largestHit = Math.max(values.largestHit ?? 0, amount);
      const counter = kind === "attack" ? "attacks" : kind === "spell" ? "spells" : "unknown";
      const total =
        kind === "attack" ? "attackDamage" : kind === "spell" ? "spellDamage" : "unknownDamage";
      values[counter] = (values[counter] ?? 0) + 1;
      values[total] = (values[total] ?? 0) + amount;
    });
    push(damage, target, time, (values) => {
      values.incoming = (values.incoming ?? 0) + amount;
    });
  }
  let firstBlood = true;
  for (const event of [...data.eliminations].sort((a, b) => a.time - b.time)) {
    const first = firstBlood && event.killer !== null && combat.has(event.killer);
    push(combat, event.killer, event.time, (values) => {
      values.kills = (values.kills ?? 0) + 1;
      values.spree = (values.spree ?? 0) + 1;
      values.largestSpree = Math.max(values.spree, values.largestSpree ?? 0);
      if (values.spree === 3) values.sprees = (values.sprees ?? 0) + 1;
      if (first) values.firstBlood = 1;
    });
    push(combat, event.victim, event.time, (values) => {
      values.deaths = (values.deaths ?? 0) + 1;
      values.spree = 0;
    });
    for (const id of event.assists ?? [])
      push(combat, id, event.time, (values) => {
        values.assists = (values.assists ?? 0) + 1;
        if (first) values.firstBloodAssist = 1;
      });
    if (first) firstBlood = false;
  }
  for (const event of [...(data.progression?.events ?? [])].sort((a, b) => a.time - b.time)) {
    const level = event.level;
    if (typeof level === "number")
      push(levels, event.participantId, event.time, (values) => {
        values.level = level;
      });
  }
  for (const event of [...(data.progression?.purchases ?? [])].sort((a, b) => a.time - b.time))
    push(purchases, event.participantId, event.time, (values) => {
      values.purchases = (values.purchases ?? 0) + 1;
    });
  const definitions = groups.flatMap((group) => group[1]);
  function at(time: number, extra: Extra = data.advancedStats): StatSnapshot {
    const end = time >= data.duration - 0.001;
    const unverified = unverifiedChampionAttributes(extra, data.duration);
    const frame = extra?.snapshots.filter((item) => item.time <= time).at(-1);
    const observed = new Map(frame?.players.map((player) => [player.id, player.values]) ?? []);
    const finals = new Map(extra?.final.map((player) => [player.id, player.values]) ?? []);
    const values = new Map<number, Record<string, number | null>>();
    const outTimes = new Map<number, number>();
    for (const player of data.players) {
      const d = damage.get(player.id),
        c = combat.get(player.id),
        p = purchases.get(player.id),
        l = levels.get(player.id);
      const value: Record<string, number | null> = {
        ...(d ? latest(d, time).values : {}),
        ...(c ? latest(c, time).values : {}),
        ...(p ? latest(p, time).values : {}),
        ...(l ? latest(l, time).values : {}),
      };
      if (!haveDamage)
        for (const key of [
          "out",
          "incoming",
          "instances",
          "attacks",
          "spells",
          "unknown",
          "attackDamage",
          "spellDamage",
          "unknownDamage",
          "largestHit",
        ])
          value[key] = null;
      if (!haveCombat)
        for (const key of [
          "kills",
          "deaths",
          "assists",
          "largestSpree",
          "sprees",
          "firstBlood",
          "firstBloodAssist",
        ])
          value[key] = null;
      if (!assistsKnown) value.assists = null;
      if (end && !haveCombat)
        Object.assign(value, {
          kills: player.kills,
          deaths: player.deaths,
          assists: player.assists,
        });
      if (value.out === null) {
        const sample = data.damageSamples
          ?.filter((item) => item.participantId === player.id && item.time <= time)
          .at(-1);
        if (sample) {
          value.out = sample.cumulativeDamage;
          outTimes.set(player.id, sample.time);
        }
      }
      if (!Array.isArray(data.progression?.purchases) || data.progression?.status === "unavailable")
        value.purchases = null;
      value.ks = ["available", "partial"].includes(data.ks?.status ?? "")
        ? (data.ks?.events ?? []).filter(
            (event) =>
              event.killer === player.id && event.time <= time && event.classification === "ks",
          ).length
        : null;
      values.set(player.id, value);
    }
    return {
      frameTime: frame?.time ?? null,
      get(player, definition) {
        const [, finalKey, snapshotKey, computed] = definition;
        if (snapshotKey && unverified.has(snapshotKey))
          return result(null, definition, RIOT_HASTE_UNVERIFIED);
        const value = values.get(player.id) ?? {},
          snapshot = observed.get(player.id) ?? {},
          final = finals.get(player.id) ?? {};
        let amount: number | null = null,
          source = "Unavailable at this time";
        if (computed === "kda") {
          const total = sum([finite(value.kills), finite(value.assists)]),
            deaths = finite(value.deaths);
          if (total !== null && deaths !== null) amount = total / Math.max(1, deaths);
        } else if (computed === "participation" || computed === "damageShare") {
          const key = computed === "participation" ? "kills" : "out";
          const total = sum(
            data.players
              .filter((person) => person.team === player.team)
              .map((person) => finite(values.get(person.id)?.[key])),
          );
          const own =
            computed === "participation"
              ? sum([finite(value.kills), finite(value.assists)])
              : finite(value.out);
          if (total !== null && own !== null) amount = total ? (own / total) * 100 : 0;
        } else if (computed === "dpm") {
          const out = finite(value.out),
            observedTime = outTimes.get(player.id) ?? time;
          if (out !== null) amount = observedTime > 0 ? (out * 60) / observedTime : 0;
        } else if (computed === "gpm" || computed === "cspm") {
          const total =
            computed === "gpm"
              ? finite(end ? final.goldEarned : snapshot.totalGold)
              : sum([
                  finite(end ? final.totalMinionsKilled : snapshot.minionsKilled),
                  finite(end ? final.neutralMinionsKilled : snapshot.jungleMinionsKilled),
                ]);
          if (total !== null) amount = time > 0 ? (total * 60) / time : 0;
          source = end
            ? "Final recorded total"
            : frame
              ? `Recorded at ${clock(frame.time)}`
              : source;
        } else if (computed) amount = finite(value[computed]);
        if (amount !== null && source === "Unavailable at this time")
          source =
            end &&
            !haveCombat &&
            ["kills", "deaths", "assists", "kda", "participation"].includes(computed ?? "")
              ? "Final match summary"
              : ["out", "dpm", "damageShare"].includes(computed ?? "") && outTimes.has(player.id)
                ? `Recorded at ${clock(outTimes.get(player.id) ?? time)}`
                : `Reconstructed through ${clock(time)}`;
        if (amount === null && end && finalKey) {
          amount = finite(final[finalKey]);
          if (amount !== null) source = "Final recorded total";
        }
        if (amount === null && snapshotKey) {
          amount = finite(snapshot[snapshotKey]);
          if (amount !== null && frame) source = `Recorded at ${clock(frame.time)}`;
        }
        if (amount === null && end && finalKey) {
          const basic: Record<string, number | null | undefined> = {
            kills: player.kills,
            deaths: player.deaths,
            assists: player.assists,
            totalDamageDealtToChampions: player.expected,
          };
          amount = finite(basic[finalKey]);
          if (amount !== null) source = "Final match summary";
        }
        if (amount === null && finalKey && !snapshotKey && !computed && !end)
          source = "Available at Final only; no time-indexed evidence yet";
        if (
          computed === "ks" &&
          amount !== null &&
          data.ks?.events.some(
            (event) =>
              event.killer === player.id &&
              event.time <= time &&
              event.classification === "unknown",
          )
        )
          return {
            value: amount,
            text: `≥${amount}`,
            source: "Some kills could not be classified",
          };
        return result(amount, definition, source);
      },
    };
  }
  function window(from: number, until: number, extra: Extra = data.advancedStats): StatSnapshot {
    const finish = at(until, extra);
    if (from <= 0) return finish;
    const start = at(Math.max(0, from - 0.000001), extra),
      span = until - from;
    const attributes = new Set(groups.find((group) => group[0] === "Champion attributes")?.[1]);
    const maxima = new Set([
      "largestKillingSpree",
      "largestMultiKill",
      "largestCriticalStrike",
      "longestTimeSpentLiving",
      "totalUnitsHealed",
    ]);
    const delta = (player: Player, definition: StatDefinition): number | null => {
      const a = finish.get(player, definition).value,
        b = start.get(player, definition).value;
      return a !== null && b !== null ? a - b : null;
    };
    const count = (player: Player, key: string) => {
      const definition = definitions.find((item) => item[1] === key || item[3] === key);
      return definition ? delta(player, definition) : null;
    };
    return {
      frameTime: finish.frameTime,
      get(player, definition) {
        if (attributes.has(definition) || definition[2] === "currentGold")
          return finish.get(player, definition);
        const key = definition[3];
        let amount: number | null = null,
          source = `Counters within ${clock(from)}–${clock(until)}`;
        if (maxima.has(definition[1] ?? "") || key === "largestSpree")
          source = "Unavailable for a partial window: whole-match maximum or distinct-unit count";
        else if (key === "largestHit")
          amount = haveDamage
            ? Math.max(
                0,
                ...data.events
                  .filter(
                    (event) => event[0] >= from && event[0] <= until && event[1] === player.id,
                  )
                  .map((event) => event[3]),
              )
            : null;
        else if (key === "kda") {
          const total = sum([count(player, "kills"), count(player, "assists")]),
            deaths = count(player, "deaths");
          if (total !== null && deaths !== null) amount = total / Math.max(1, deaths);
        } else if (key === "participation" || key === "damageShare") {
          const totalKey = key === "participation" ? "kills" : "out";
          const total = sum(
            data.players
              .filter((person) => person.team === player.team)
              .map((person) => count(person, totalKey)),
          );
          const own =
            key === "participation"
              ? sum([count(player, "kills"), count(player, "assists")])
              : count(player, "out");
          if (total !== null && own !== null) amount = total ? (own / total) * 100 : 0;
        } else if (["dpm", "gpm", "cspm"].includes(key ?? "")) {
          const keys =
            key === "dpm"
              ? ["out"]
              : key === "gpm"
                ? ["goldEarned"]
                : ["totalMinionsKilled", "neutralMinionsKilled"];
          const total = sum(keys.map((item) => count(player, item)));
          if (total !== null) amount = span > 0 ? (total * 60) / span : 0;
        } else amount = delta(player, definition);
        if (amount === null && source.startsWith("Counters"))
          source = "Unavailable within this window: both boundary observations are required";
        else if (amount !== null && !key)
          source += `. ${start.get(player, definition).source} → ${finish.get(player, definition).source}`;
        return result(amount, definition, source);
      },
    };
  }
  return { at, window };
}
