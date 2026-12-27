import { type ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { number } from "../../domain/format";
import type { Catalog, MatchData } from "../../domain/model";

export type AssetKind = "items" | "spells" | "augments" | "runes";
// These soul buffs only appear as grants and have no standalone Mayhem catalog entry.
const grantedSoulDetails: Partial<Record<number, { name: string; description: string }>> = {
  257909508: {
    name: "Cloud Soul",
    description: "Gain movement speed, with an additional burst after casting your ultimate.",
  },
  167730808: {
    name: "Chemtech Soul",
    description: "Gain bonus damage and damage reduction while below half health.",
  },
};
export type TooltipStatistic = {
  label: string;
  value: string;
  detail: string;
  selectionTotal?: true;
};
const itemDamageLabels: Partial<Record<number, string>> = {
  2502: "Matched drain damage",
  2503: "Estimated burn damage",
  3068: "Matched burn damage",
  3057: "Matched Spellblade damage",
  3078: "Matched Spellblade damage",
  3100: "Matched Spellblade damage",
  3153: "Matched on-hit damage",
  2140: "Matched Circle of Death damage",
  3085: "Recorded bolt damage",
  3087: "Estimated chain damage",
  3094: "Estimated energized damage",
  3124: "Estimated Wrath damage",
  3109: "Recorded damage redirected to holder",
  3118: "Estimated ground damage",
  3748: "Matched cleave damage",
  6653: "Estimated burn damage",
  6655: "Recorded proc damage",
  6662: "Matched Spellblade damage",
};
const eliminationMeasurements: Partial<Record<number, { label: string; detail: string }>> = {
  3004: {
    label: "Verified rocket eliminations",
    detail: "Matched rocket damage and the death recap · Partial replay coverage",
  },
  3118: {
    label: "Deaths meeting Arcane Axiom’s damage window",
    detail: "Verified damage within 3 seconds before death",
  },
  1326: {
    label: "Takedowns meeting Nightstalking’s damage window",
    detail:
      "Verified kill or assist and damage within the previous 3 seconds · Invisibility duration unavailable",
  },
  1322: {
    label: "Observed Get Excited! takedown triggers",
    detail: "Verified kills and assists after acquisition · Actual speed buff duration unavailable",
  },
};
export function observedAugmentGrants(
  data: MatchData,
  participantId: number | undefined,
  time: number,
) {
  const provenance = data.augmentTrackers?.provenance;
  return [
    ...(provenance?.pandoraGrants ?? []).map((grant) => ({
      ...grant,
      grantingAugmentId: grant.pandoraId,
    })),
    ...(provenance?.transmuteGrants ?? []),
    ...(provenance?.soulGrants ?? []),
  ].filter((entry) => entry.participantId === participantId && entry.firstObservedAt <= time);
}
const clock = (time: number) =>
  `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`;
const accumulatedKinds = new Set([
  "damage-dealt",
  "damage-prevented",
  "healing",
  "healing-prevented",
  "shielding",
]);
const accumulatedCounters = new Set(
  [
    "Additional champions bonked",
    "Additional targets hit",
    "Additional target hit",
    "Attacks empowered",
    "Attacks launched",
    "Bonus gold earned",
    "Bursts",
    "Champion attacks blocked",
    "Champion vanquished",
    "Champions rooted",
    "Champions slowed",
    "Cooldown time accelerated",
    "Cooldown time refunded",
    "Deaths defied",
    "Enemies bee'd",
    "Enemies jinxed to death",
    "Enemies knocked up",
    "Enemies yoinked",
    "Extra champion cc duration",
    "Extra champions zapped",
    "Faithless killed",
    "Fruit generated",
    "Gold earned",
    "Gold gained",
    "Health drained",
    "Infernos triggered",
    "Lives forfeited",
    "Long range attacks fired",
    "Mana restored",
    "Marks consumed",
    "Number of bounces",
    "On-hits applied by immobilization",
    "Remnants acquired",
    "Resets",
    "Seconds of cc eaten",
    "Seconds saved",
    "Sleigh rides",
    "Spirit bombs tossed",
    "Successful cleanses",
    "Takedowns",
    "Times triggered",
    "Times the shark consumed an enemy champion",
    "Total amount shielded",
    "Total cooldowns refunded",
    "Units knocked back",
    "Units travelled",
    "Useful resets",
    "Vision score",
    "Walls hit",
    "Wards killed",
    "Wards revealed",
  ].map((label) => label.toLowerCase()),
);

function isAccumulatedCounter(kind: string | undefined, label: string) {
  return accumulatedKinds.has(kind ?? "") || accumulatedCounters.has(label.toLowerCase());
}

export function assetStatistics(
  data: MatchData,
  kind: AssetKind,
  id: number,
  participantId?: number,
  time = data.duration,
  from?: number,
  catalog?: Catalog,
): TooltipStatistic[] {
  if (participantId === undefined || !["items", "augments"].includes(kind)) return [];
  const tracker =
    kind === "augments"
      ? data.augmentTrackers?.players
          .find((player) => player.participantId === participantId)
          ?.augments.find((augment) => augment.augmentId === id)
      : data.itemTrackers?.players
          .find((player) => player.participantId === participantId)
          ?.items.find((item) => item.itemId === id);
  const statistics: TooltipStatistic[] = [];
  const destiny = data.casts?.weaponDestiny?.find(
    (row) =>
      row.participantId === participantId &&
      ((kind === "augments" && id === 3081) || (kind === "items" && row.itemId === id)) &&
      (row.validBefore === undefined || time < row.validBefore),
  );
  const destinyObservation = destiny?.observations.findLast((row) => row.time <= time);
  if (destiny && destinyObservation) {
    const itemName =
      catalog?.items[String(destiny.itemId)]?.name ?? data.itemNames[String(destiny.itemId)];
    const detail = [
      kind === "augments" ? itemName : undefined,
      `${destinyObservation.upgrades} recorded upgrades`,
    ]
      .filter(Boolean)
      .join(" · ");
    const labels: Record<string, string> = {
      maxHealth: "health",
      bonusAttackDamage: "attack damage",
      unscaledAbilityPower: "ability power",
      armor: "armor",
      magicResistance: "magic resistance",
      abilityHaste: "ability haste",
      lethality: "lethality",
      flatMagicPen: "magic penetration",
      percentMagicPen: "magic penetration",
      criticalStrikeChance: "crit chance",
      lifesteal: "lifesteal",
      percentMoveSpeed: "move speed",
      omnivamp: "omnivamp",
    };
    for (const { stat, perUpgrade, corroborated } of destiny.stats) {
      const label = labels[stat];
      if (!label) continue;
      const percent = [
        "percentMagicPen",
        "criticalStrikeChance",
        "lifesteal",
        "percentMoveSpeed",
        "omnivamp",
      ].includes(stat);
      const value = destinyObservation.upgrades * perUpgrade * (percent ? 100 : 1);
      statistics.push({
        label: `Weapon of Destiny ${label}`,
        value: value.toLocaleString(undefined, { maximumFractionDigits: 2 }) + (percent ? "%" : ""),
        detail: corroborated ? detail : `${detail} · Modeled from item stats`,
      });
    }
  }
  const metrics = (tracker?.metrics ?? []).flatMap((metric) => {
    const additive = isAccumulatedCounter(metric.kind, metric.label);
    if (!metric.history?.length) {
      if (additive && from !== undefined && (from !== 0 || time < data.duration)) return [];
      return time >= data.duration ||
        (typeof metric.lastObservedAt === "number" && metric.lastObservedAt <= time)
        ? [{ ...metric, additive }]
        : [];
    }
    if (!additive && time >= data.duration) return [{ ...metric, additive }];
    const observations = metric.history.flatMap(({ start, samples }) => {
      const end =
        metric.aggregation === "max-observed"
          ? samples.reduce<(typeof samples)[number] | undefined>(
              (peak, sample) =>
                sample.time <= time && (!peak || sample.value >= peak.value) ? sample : peak,
              undefined,
            )
          : samples.findLast((sample) => sample.time <= time);
      if (!end) return [];
      const before =
        from === undefined || start > from
          ? undefined
          : samples.findLast((sample) => sample.time <= from);
      // The counter started before this range, but its baseline wasn't recorded.
      if (additive && from !== undefined && start <= from && (!before || end.value < before.value))
        return [];
      return [{ time: end.time, value: end.value - (additive ? (before?.value ?? 0) : 0) }];
    });
    if (!observations.length) return [];
    const latest = observations.reduce((left, right) =>
      metric.aggregation === "max-observed"
        ? left.value > right.value
          ? left
          : right
        : left.time > right.time
          ? left
          : right,
    );
    return [
      {
        ...metric,
        additive,
        lastObservedAt: latest.time,
        value: additive ? observations.reduce((sum, row) => sum + row.value, 0) : latest.value,
      },
    ];
  });
  const within = (at: number) => at <= time && (from === undefined || at > from);
  const overlaps = (start: number, end: number) => start < time && end > (from ?? 0);
  const interval = (start: number, end: number) =>
    Math.max(0, Math.min(end, time) - Math.max(start, from ?? 0));
  const windowDetail =
    from !== undefined
      ? `Selected range ${clock(from)}–${clock(time)}`
      : time < data.duration
        ? `Through ${clock(time)}`
        : undefined;
  const total = (stat: TooltipStatistic) =>
    statistics.push({
      ...stat,
      detail: windowDetail ? `${stat.detail} · ${windowDetail}` : stat.detail,
      selectionTotal: true,
    });

  if (
    kind === "augments" &&
    id === 2127 &&
    tracker?.metrics.some((metric) => metric.label === "Bonus Damage" && metric.value === null) &&
    (time >= data.duration ||
      data.augmentTrackers?.provenance?.augmentAcquisitions.some(
        (entry) =>
          entry.participantId === participantId &&
          entry.augmentId === id &&
          entry.firstObservedAt <= time,
      ))
  ) {
    total({
      label: "Bonus Damage",
      value: "Unavailable",
      detail: "No counter value recorded for this augment",
    });
  }

  if (
    kind === "augments" &&
    id === 1041 &&
    data.players.some((player) => player.id === participantId && player.champion === "Pyke") &&
    data.augmentTrackers?.provenance?.augmentAcquisitions.some(
      (entry) =>
        entry.participantId === participantId &&
        entry.augmentId === id &&
        entry.firstObservedAt <= time,
    )
  ) {
    statistics.push({
      label: "Max health granted",
      value: "0",
      detail: "Pyke’s passive converts bonus health into attack damage.",
    });
  }
  if (kind === "augments" && id === 1068) {
    for (const ability of ["Lacerate", "Ethereal Chains", "Tides of Blood"]) {
      const casts = data.casts?.recursionCooldowns?.filter(
        (entry) =>
          entry.participantId === participantId && entry.ability === ability && within(entry.time),
      );
      if (!casts?.length) continue;
      total({
        label: `Estimated ${ability} cooldown saved`,
        value: `${casts.reduce((sum, entry) => sum + entry.seconds, 0).toFixed(2)}s`,
        detail: `${number(casts.length)} matched casts · Nominal cooldown reduction`,
      });
    }
  }
  const recordedDamage = metrics.some(
    (metric) => metric.kind === "damage-dealt" && metric.value !== null,
  );
  const hasRecordedKillCount =
    id === 3004 &&
    metrics.some(
      (metric) => metric.label.toLowerCase() === "enemies jinxed to death" && metric.value !== null,
    );
  if ((kind === "items" && id === 6655) || (kind === "augments" && id === 2062)) {
    const primaryHits = (data.casts?.events ?? []).flatMap((cast) =>
      cast.participantId === participantId && cast.echoCast?.kind === "volley"
        ? (cast.echoCast.ludensPrimaryDamage?.filter((hit) => within(hit.time)) ?? [])
        : [],
    );
    if (primaryHits.length) {
      total({
        label: "Inferred Luden’s Echo primary-target damage",
        value: number(primaryHits.reduce((sum, hit) => sum + hit.amount, 0)),
        detail: `${number(primaryHits.length)} clone hits outside the scoreboard total`,
      });
    }
  }
  if (kind === "items" && id === 6655) {
    const cloneHits = (data.casts?.events ?? []).flatMap((cast) =>
      cast.participantId === participantId && cast.echoCast?.kind === "volley"
        ? (cast.echoCast.ludensDamage?.filter((hit) => within(hit.time)) ?? [])
        : [],
    );
    if (cloneHits.length) {
      total({
        label: "Damage triggered by Echo Cast",
        value: number(cloneHits.reduce((sum, hit) => sum + hit.amount, 0)),
        detail: `${number(cloneHits.length)} recorded hits outside the scoreboard total`,
      });
    }
  }
  if (kind === "items" && id === 3072) {
    const heals = data.casts?.bloodthirsterHealing?.filter(
      (row) => row.participantId === participantId && within(row.time),
    );
    if (heals?.length) {
      total({
        label: "Matched lifesteal healing",
        value: number(heals.reduce((total, heal) => total + heal.amount, 0)),
        detail: `${heals.length} isolated ${heals.length === 1 ? "hit" : "hits"} · Partial replay coverage`,
      });
    }
  }
  if (kind === "items" && data.casts?.itemStatPeaks?.length) {
    for (const [stat, label] of [
      ["armor", "Peak observed armor"],
      ["magicResistance", "Peak observed magic resistance"],
      ["abilityPower", "Peak observed ability power"],
    ] as const) {
      const peak = data.casts.itemStatPeaks.findLast(
        (entry) =>
          entry.participantId === participantId &&
          entry.itemId === id &&
          entry.stat === stat &&
          entry.time <= time,
      );
      if (peak) {
        statistics.push({
          label,
          value: peak.value.toLocaleString(undefined, { maximumFractionDigits: 1 }),
          detail: `Total while equipped · ${clock(peak.time)}`,
        });
      }
    }
  }
  if (kind === "items" && id === 4645 && !recordedDamage) {
    const crits = data.casts?.shadowflameDamage?.filter(({ eventIndex }) => {
      const event = data.events[eventIndex];
      return event && event[1] === participantId && within(event[0]);
    });
    if (crits?.length) {
      total({
        label: "Estimated extra Cinderbloom damage",
        value: number(crits.reduce((sum, hit) => sum + hit.bonusDamage, 0)),
        detail: `${crits.length} matched damage events on enemy champions · Partial replay estimate`,
      });
    }
  }
  if (kind === "items" && id === 3042) {
    const awe = data.casts?.muramanaAwe?.findLast(
      (entry) => entry.participantId === participantId && entry.time <= time,
    );
    if (awe) {
      statistics.push({
        label: "Bonus attack damage from Awe",
        value: `+${awe.bonusAD.toLocaleString(undefined, { maximumFractionDigits: 2 })} AD`,
        detail: `Calculated from ${number(awe.maxMana)} maximum mana recorded at ${clock(awe.time)}`,
      });
    }
  }
  const hextechSoul = kind === "augments" && id === 1416;
  if (hextechSoul || (kind === "items" && id === 6694)) {
    const slows = (hextechSoul ? data.casts?.hextechSoulSlows : data.casts?.seryldaSlows)
      ?.filter((entry) => entry.participantId === participantId && overlaps(entry.start, entry.end))
      .sort((left, right) => left.start - right.start);
    if (slows?.length) {
      const targetEnds = new Map<number, number>();
      let seconds = 0;
      for (const { target, start, end } of slows) {
        const previousEnd = targetEnds.get(target) ?? start;
        const observedEnd = Math.min(end, time);
        seconds += Math.max(0, observedEnd - Math.max(start, previousEnd, from ?? 0));
        targetEnds.set(target, Math.max(previousEnd, observedEnd));
      }
      total({
        label: hextechSoul
          ? "Observed Hextech Soul slow duration"
          : "Observed Bitter Cold slow duration",
        value: `${seconds.toFixed(2)}s`,
        detail: `${slows.length} matched slow intervals across ${targetEnds.size} enemy champions`,
      });
    }
  }
  if (kind === "items" && id === 3124) {
    const windows = data.casts?.ragebladeWindows?.filter(
      (entry) => entry.participantId === participantId && overlaps(entry.start, entry.end),
    );
    if (windows?.length) {
      const seconds = windows.reduce((sum, entry) => sum + interval(entry.start, entry.end), 0);
      total({
        label: "Observed attack-speed buff uptime",
        value: `${seconds.toLocaleString(undefined, { maximumFractionDigits: 1 })}s`,
        detail: "Matched replay buff starts and ends while Rageblade was owned",
      });
      const fullStackSeconds = windows.reduce(
        (sum, { end, fullStackStart }) =>
          fullStackStart !== undefined && fullStackStart < time
            ? sum + interval(fullStackStart, end)
            : sum,
        0,
      );
      if (fullStackSeconds > 0)
        total({
          label: "Modeled full-stack uptime",
          value: `${fullStackSeconds.toLocaleString(undefined, { maximumFractionDigits: 1 })}s`,
          detail: "Four recorded attack-speed increases and a matching drop at buff expiry",
        });
    }
  }
  if (kind === "items" && id === 6692) {
    const activations = data.casts?.eclipseShields?.filter(
      (entry) => entry.participantId === participantId && entry.time <= time,
    );
    if (activations?.length) {
      total({
        label: "Observed shield activations",
        value: number(activations.filter((entry) => within(entry.time)).length),
        detail: "Recorded Eclipse shield buffs while owned",
      });
      const grants = activations.flatMap(({ grant }) =>
        grant && within(grant.time) ? [grant.amount] : [],
      );
      if (grants.length) {
        total({
          label: "Verified shield granted",
          value: number(grants.reduce((total, amount) => total + amount, 0)),
          detail: `${number(grants.length)} of ${number(activations.length)} activations verified`,
        });
      }
      const breaks = activations.filter(
        ({ breakObservedAt }) => breakObservedAt !== undefined && within(breakObservedAt),
      );
      if (breaks.length) {
        total({
          label: "Observed shield breaks",
          value: number(breaks.length),
          detail: "Shield reached zero before expiry during champion damage",
        });
      }
    }
  }
  if (kind === "items" && id === 6676) {
    const taxes = data.collectorBonusGold?.find((row) => row.participantId === participantId);
    const killCount = taxes?.killTimes.filter((killTime) => within(killTime)).length;
    if (taxes && killCount) {
      total({
        label: "Calculated bonus gold",
        value: number(killCount * taxes.goldPerKill),
        detail: `${number(killCount)} verified champion kills with Collector active · ${taxes.goldPerKill} gold per kill`,
      });
    }
  }
  const heartsteelItemStacks =
    kind === "items" && id === 3084 && from === undefined
      ? metrics.find((metric) => metric.scope === "item-stacks" && metric.value !== null)
      : undefined;
  const heartsteelHealth =
    !heartsteelItemStacks &&
    ((kind === "items" && id === 3084) || (kind === "augments" && id === 1152))
      ? data.casts?.heartsteelHealth
          ?.find((row) => row.participantId === participantId)
          ?.observations.findLast((observation) => observation.time <= time)
      : undefined;
  for (const metric of metrics) {
    if (metric.value === null || !Number.isFinite(metric.value)) continue;
    if (metric.scope === "item-stacks") {
      if (metric === heartsteelItemStacks) {
        statistics.push({
          label: metric.label,
          value: number(metric.value),
          detail: `Recorded item stacks${metric.lastObservedAt == null ? "" : ` · Last at ${clock(metric.lastObservedAt)}`}`,
        });
        const healthPerUpgrade = destiny?.stats.find(
          (stat) => stat.stat === "maxHealth",
        )?.perUpgrade;
        if (destinyObservation && healthPerUpgrade) {
          const bonusHealth = metric.value + destinyObservation.upgrades * healthPerUpgrade;
          statistics.push({
            label: "Total Heartsteel health",
            value: number(900 + bonusHealth),
            detail: `900 base health · ${number(bonusHealth)} health gained`,
          });
        }
      }
      continue;
    }
    if (heartsteelHealth && metric.sourceQuestId === 1589566317) continue;
    const scope =
      metric.scope === "enemy-champions"
        ? "Enemy champions"
        : metric.scope === "all-targets"
          ? "All targets"
          : metric.scope === "champions"
            ? "Champions"
            : "Targets not specified by Riot";
    (metric.additive ? total : (stat: TooltipStatistic) => statistics.push(stat))({
      label: metric.label || "Recorded counter",
      value:
        metric.value.toLocaleString(undefined, {
          maximumFractionDigits: Number.isInteger(metric.decimals)
            ? Math.max(0, Math.min(6, metric.decimals ?? 2))
            : 2,
        }) + (metric.unit === "percent" ? "%" : ""),
      detail: `${metric.source === "recorded-quest-progress" ? "Recorded quest progress" : "Recorded"}${metric.observationScope === "previous-instance" ? " · Last observed before augment reset" : ""}${metric.lastObservedAt !== null && metric.lastObservedAt !== undefined ? ` · ${metric.aggregation === "max-observed" ? "Peak observed" : metric.observationScope === "previous-instance" ? "At" : "Last observed"} ${clock(metric.lastObservedAt)}` : ""} · ${scope}`,
    });
  }
  if (kind === "augments" && id === 2062) {
    const echoes = data.casts?.events.filter(
      (cast) => cast.participantId === participantId && cast.echoCast && cast.echoCast.time <= time,
    );
    if (echoes?.length) {
      const volleysOnly = echoes.every((cast) => cast.echoCast?.kind === "volley");
      total({
        label: volleysOnly ? "Observed Echo Cast volleys" : "Observed Echo Cast activations",
        value: number(echoes.filter((cast) => cast.echoCast && within(cast.echoCast.time)).length),
        detail: volleysOnly
          ? "Wild Cards · Replay-confirmed second launches"
          : "Linked to the original ability cast",
      });
      for (const inferred of [false, true]) {
        const echoHits = echoes.flatMap(({ echoCast }) =>
          echoCast && (echoCast.kind === "inferred-area") === inferred
            ? echoCast.damage.filter((hit) => within(hit.time))
            : [],
        );
        if (echoHits.length) {
          total({
            label: inferred ? "Inferred clone champion damage" : "Recorded clone champion damage",
            value: number(echoHits.reduce((sum, hit) => sum + hit.amount, 0)),
            detail: `${number(echoHits.length)} matched hits outside the scoreboard total`,
          });
        }
      }
      const secondary = echoes.flatMap(({ echoCast }) =>
        echoCast?.kind === "volley"
          ? (echoCast.secondaryDamage?.filter((hit) => within(hit.time)) ?? [])
          : [],
      );
      if (secondary.length) {
        total({
          label: "Secondary clone champion damage",
          value: number(secondary.reduce((sum, hit) => sum + hit.amount, 0)),
          detail: `${number(secondary.length)} matched records outside the scoreboard total`,
        });
      }
      const ludens = echoes.flatMap(({ echoCast }) =>
        echoCast?.kind === "volley"
          ? (echoCast.ludensDamage?.filter((hit) => within(hit.time)) ?? [])
          : [],
      );
      if (ludens.length) {
        total({
          label: "Luden’s Echo damage triggered by the clone",
          value: number(ludens.reduce((sum, hit) => sum + hit.amount, 0)),
          detail: `${number(ludens.length)} recorded hits outside the scoreboard total`,
        });
      }
      const bleed = echoes.flatMap(({ echoCast }) =>
        echoCast?.kind === "inferred-area"
          ? (echoCast.hemorrhageDamage?.filter((hit) => within(hit.time)) ?? [])
          : [],
      );
      if (bleed.length) {
        total({
          label: "Recorded clone Hemorrhage damage",
          value: number(bleed.reduce((sum, hit) => sum + hit.amount, 0)),
          detail: `${number(bleed.length)} matched ticks outside the scoreboard total`,
        });
      }
    }
  }
  if (kind === "augments" && id === 1053) {
    const switches = data.casts?.madScientistForms?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (switches?.length) {
      const tiny = switches.filter(({ form }) => form === "tiny").length;
      total({
        label: "Verified form switches",
        value: number(switches.length),
        detail: `${number(tiny)} to tiny · ${number(switches.length - tiny)} to large`,
      });
    }
  }
  if (kind === "augments" && id === 3051) {
    const grants = data.casts?.blueBarrierShields?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (grants?.length) {
      total({
        label: "Estimated shield granted",
        value: number(grants.reduce((sum, entry) => sum + entry.amount, 0)),
        detail: `${number(grants.length)} matched Arcanopulse shield grants`,
      });
    }
  }
  if (kind === "augments" && id === 1058) {
    const refunds = data.casts?.mysticPunchRefunds?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (refunds?.length) {
      const basic = refunds.reduce((sum, entry) => sum + entry.basicSeconds, 0);
      const ultimate = refunds.reduce((sum, entry) => sum + entry.ultimateSeconds, 0);
      const otherTargets = refunds.filter((entry) => entry.hitTarget === "other").length;
      const attackCount = otherTargets
        ? `${number(refunds.length)} matched attacks (${number(otherTargets)} on non-champions)`
        : `${number(refunds.length)} matched attacks`;
      total({
        label: "Measured cooldown saved",
        value: `${(basic + ultimate).toFixed(1)}s`,
        detail: `${basic.toFixed(1)}s basic · ${ultimate.toFixed(1)}s ultimate · ${attackCount} · Partial replay coverage`,
      });
    }
  }
  if (
    kind === "augments" &&
    id === 1097 &&
    data.nativeAttributes?.provenance?.build === "16.23.841.8428"
  ) {
    const provenance = data.augmentTrackers?.provenance;
    const acquisitions = (provenance?.augmentAcquisitions ?? []).filter(
      (entry) => entry.participantId === participantId && entry.firstObservedAt <= time,
    );
    const grants = observedAugmentGrants(data, participantId, time).filter(
      (entry) => entry.augmentId === id,
    );
    const acquired = Math.max(
      ...acquisitions
        .filter((entry) => entry.augmentId === id)
        .map((entry) => entry.firstObservedAt),
      ...grants.map((entry) => entry.firstObservedAt),
    );
    const replaced = provenance?.augmentReplacements?.some(
      (entry) =>
        entry.participantId === participantId &&
        entry.augmentId === id &&
        entry.time >= acquired &&
        entry.time <= time,
    );
    const reset = acquisitions.some(
      (entry) =>
        (entry.augmentId === 317 || entry.augmentId === 12317) &&
        (entry.firstObservedAt > acquired ||
          (entry.firstObservedAt === acquired &&
            !grants.some((grant) => grant.firstObservedAt === acquired))),
    );
    const level = data.progression.events
      .filter(
        (entry) =>
          entry.participantId === participantId && entry.time <= time && entry.level !== undefined,
      )
      .toSorted((left, right) => left.time - right.time)
      .at(-1)?.level;
    if (
      Number.isFinite(acquired) &&
      !replaced &&
      !reset &&
      level !== undefined &&
      Number.isInteger(level) &&
      level >= 1 &&
      level <= 21
    ) {
      const ap = 20 + (60 * (level - 1)) / 17;
      statistics.push({
        label: "Estimated ability power granted",
        value: `+${ap.toLocaleString(undefined, { maximumFractionDigits: 2 })} AP`,
        detail: `Level ${level} · Base grant before AP multipliers`,
      });
    }
  }
  if (kind === "augments" && id === 1097) {
    for (const [effect, ability] of [
      ["AnnieQ", "Disintegrate"],
      ["AnnieW", "Incinerate"],
      ["AnnieE", "Molten Shield"],
      ["AnnieR", "Tibbers aura"],
    ]) {
      const hits = data.casts?.witchfulAnnieDamage?.filter(
        (entry) =>
          entry.effect === effect && entry.participantId === participantId && within(entry.time),
      );
      if (!hits?.length) continue;
      total({
        label: `Estimated extra ${ability} damage`,
        value: number(hits.reduce((sum, entry) => sum + entry.amount, 0)),
        detail: `${number(hits.length)} matched champion hits · Partial replay coverage`,
      });
    }
  }
  if (kind === "augments" && id === 1041) {
    const grant = data.casts?.goliathAdaptive?.find(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (grant) {
      const amount = grant.amount.toLocaleString(undefined, { maximumFractionDigits: 2 });
      total({
        label: `Estimated ${grant.stat} at acquisition`,
        value: `+${amount}`,
        detail: "Replay multiplier and stable stats",
      });
    }
    const attacks = data.casts?.goliathAttackDamage?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (attacks?.length) {
      total({
        label: "Estimated bonus basic attack damage",
        value: number(attacks.reduce((sum, entry) => sum + entry.amount, 0)),
        detail: `${number(attacks.length)} matched champion hits · Partial replay coverage`,
      });
    }
  }
  if (kind === "augments" && id === 3263) {
    const entries = (data.casts?.steadfasterEntries ?? []).filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    const latest = entries.at(-1);
    if (latest) {
      const amount = (value: number) =>
        value.toLocaleString(undefined, { maximumFractionDigits: 2 });
      total({
        label: "Verified empowered entries",
        value: number(entries.length),
        detail: `Last at ${clock(latest.time)} · +${amount(latest.armor)} armor · +${amount(latest.magicResistance)} magic resist`,
      });
    }
  }
  if (kind === "augments" && id === 1105) {
    const suppressions = data.casts?.augmentActivations?.filter(
      (entry) =>
        entry.augmentId === id && entry.participantId === participantId && entry.start <= time,
    );
    if (suppressions?.length) {
      total({
        label: "Observed bonus interruptions",
        value: number(suppressions.filter(({ start }) => within(start)).length),
        detail: "Replay-recorded movement-speed suppression",
      });
      const verified = suppressions
        .flatMap(({ start, end }) =>
          end !== undefined && overlaps(start, end) ? [{ start, end: Math.min(end, time) }] : [],
        )
        .sort((left, right) => left.start - right.start);
      if (verified.length) {
        let previousEnd = 0;
        let downtime = 0;
        for (const { start, end } of verified) {
          downtime += Math.max(0, end - Math.max(start, previousEnd, from ?? 0));
          previousEnd = Math.max(previousEnd, end);
        }
        total({
          label: "Verified bonus downtime",
          value: `${downtime.toFixed(1)}s`,
          detail: `${number(verified.length)} of ${number(suppressions.length)} interruptions timed`,
        });
      }
    }
  }
  if (kind === "augments" && (id === 1088 || id === 1328)) {
    const applications = data.casts?.augmentActivations?.filter(
      (entry) =>
        entry.augmentId === id && entry.participantId === participantId && within(entry.start),
    );
    if (applications?.length) {
      total({
        label: id === 1088 ? "Observed ultimate resets" : "Observed attack speed buff applications",
        value: number(applications.length),
        detail:
          id === 1088
            ? "Reset markers matched to ultimate cooldown updates"
            : "Replay-recorded applications and refreshes",
      });
      const earlyUltimates = applications.filter(
        ({ earlyUltimateAt }) => earlyUltimateAt !== undefined && within(earlyUltimateAt),
      );
      if (id === 1088 && earlyUltimates.length) {
        total({
          label: "Verified early ultimate casts",
          value: number(earlyUltimates.length),
          detail: "Xerath barrages started before the prior cooldown would have expired",
        });
        const hitIndices = new Set(
          earlyUltimates.flatMap((entry) => entry.earlyUltimateHitIndices ?? []),
        );
        const hits = [...hitIndices].flatMap((index) => {
          const event = data.events[index];
          return event && within(event[0]) ? [event] : [];
        });
        if (hits.length) {
          total({
            label: "Damage in early barrages",
            value: number(hits.reduce((sum, event) => sum + event[3], 0)),
            detail: `${number(hits.length)} linked champion damage events`,
          });
        }
      }
    }
  }
  if (kind === "augments" && [1060, 1333, 1344, 1349, 257909508].includes(id)) {
    const activations = data.casts?.augmentActivations?.filter(
      (entry) =>
        entry.augmentId === id && entry.participantId === participantId && entry.start <= time,
    );
    if (activations?.length) {
      total({
        label:
          (
            {
              1060: "Observed regeneration activations",
              1349: "Observed haste activations",
              257909508: "Observed movement speed boosts",
            } as Partial<Record<number, string>>
          )[id] ?? "Observed shield activations",
        value: number(activations.filter((entry) => within(entry.start)).length),
        detail: "Replay buff applications",
      });
      const completed = activations.flatMap(({ start, end }) =>
        end !== undefined && overlaps(start, end) ? [{ start, end: Math.min(end, time) }] : [],
      );
      if (completed.length) {
        const seconds = completed.reduce(
          (total, { start, end }) => total + interval(start, end),
          0,
        );
        total({
          label:
            (
              {
                1060: "Observed regeneration uptime",
                1344: "Observed shield buff uptime",
                257909508: "Observed movement speed boost uptime",
              } as Partial<Record<number, string>>
            )[id] ?? "Observed basic ability haste uptime",
          value: `${seconds.toFixed(1)}s`,
          detail: `${number(completed.length)} of ${number(activations.length)} durations verified`,
        });
      }
      const refunds = activations.flatMap(({ start, cooldownRefund }) =>
        cooldownRefund && within(start) ? [cooldownRefund] : [],
      );
      if (refunds.length) {
        const seconds = refunds.reduce((sum, refund) => sum + refund.seconds, 0);
        const abilities = refunds.reduce((sum, refund) => sum + refund.abilities, 0);
        total({
          label: "Measured basic cooldown cleared",
          value: `${seconds.toFixed(1)}s`,
          detail: `${number(abilities)} verified ability resets · Partial replay coverage`,
        });
      }
      const shieldGrants = activations.flatMap(({ shieldGranted }) =>
        shieldGranted && within(shieldGranted.time) ? [shieldGranted.amount] : [],
      );
      if (shieldGrants.length) {
        total({
          label: "Observed shield granted",
          value: number(shieldGrants.reduce((total, amount) => total + amount, 0)),
          detail: `${number(shieldGrants.length)} of ${number(activations.length)} activations verified`,
        });
      }
    }
  }
  if (kind === "augments") {
    const heals = data.casts?.augmentHitHealing?.filter(
      (entry) =>
        entry.augmentId === id && entry.participantId === participantId && within(entry.time),
    );
    if (heals?.length) {
      const spells = heals.filter((entry) => entry.spell !== undefined).length;
      const attacks = heals.length - spells;
      const parts = [];
      if (attacks)
        parts.push(`${number(attacks)} isolated basic ${attacks === 1 ? "attack" : "attacks"}`);
      if (spells) parts.push(`${number(spells)} isolated spell ${spells === 1 ? "hit" : "hits"}`);
      total({
        label: "Matched champion-hit healing",
        value: number(heals.reduce((sum, entry) => sum + entry.amount, 0)),
        detail: parts.join(" · "),
      });
    }
  }
  if (kind === "augments" && id === 3150) {
    const provenance = data.augmentTrackers?.provenance;
    const acquisitions =
      provenance?.augmentAcquisitions?.filter(
        (entry) => entry.participantId === participantId && entry.augmentId === id,
      ) ?? [];
    const acquired = acquisitions.length === 1 ? acquisitions[0]?.firstObservedAt : undefined;
    if (acquired !== undefined) {
      const replacedAt = Math.min(
        ...(provenance?.augmentAcquisitions?.flatMap((entry) =>
          entry.participantId === participantId &&
          (entry.augmentId === 317 || entry.augmentId === 12317) &&
          entry.firstObservedAt >= acquired
            ? [entry.firstObservedAt]
            : [],
        ) ?? []),
      );
      const counter = data.itemTrackers?.players
        .find((player) => player.participantId === participantId)
        ?.items.find((item) => item.itemId === 4646)
        ?.metrics.find((metric) => metric.kind === "damage-dealt" && metric.scope === "champions");
      const recorded = (counter?.history ?? []).flatMap(({ start, samples }) => {
        if (start >= replacedAt) return [];
        const last = samples.findLast((sample) => sample.time <= time && sample.time < replacedAt);
        if (!last || !within(last.time)) return [];
        const firstUpgraded =
          start < acquired
            ? samples.find((sample) => sample.time >= acquired && sample.time < replacedAt)
            : undefined;
        const boundary =
          firstUpgraded &&
          data.casts?.squallCounterBoundaries?.find(
            (entry) =>
              entry.participantId === participantId &&
              entry.itemStart === start &&
              entry.firstSampleAt === firstUpgraded.time,
          );
        if (
          start < acquired &&
          (!firstUpgraded ||
            firstUpgraded.time > last.time ||
            (!boundary && firstUpgraded.time === last.time))
        )
          return [];
        const baselineTime = Math.max(from ?? 0, boundary ? 0 : (firstUpgraded?.time ?? 0));
        const baseline =
          boundary && baselineTime < boundary.firstSampleAt
            ? boundary.baseline
            : baselineTime >= start
              ? samples.findLast((sample) => sample.time <= baselineTime)?.value
              : 0;
        return baseline !== undefined && last.value >= baseline
          ? [
              {
                value: last.value - baseline,
                partial:
                  !boundary && firstUpgraded !== undefined && (from ?? 0) < firstUpgraded.time,
              },
            ]
          : [];
      });
      if (recorded.length) {
        total({
          label: "Recorded upgraded Stormsurge damage",
          value: number(recorded.reduce((sum, row) => sum + row.value, 0)),
          detail: recorded.some((row) => row.partial)
            ? "Partial coverage · Counts damage after the first recorded upgraded sample"
            : "Item counter during verified upgrade ownership · Includes matched splash and delayed hits",
        });
      }
    }
    const ownSpreads =
      data.casts?.squallSpreads?.filter((entry) => entry.participantId === participantId) ?? [];
    const spreads = ownSpreads.filter((entry) => within(entry.time));
    const last = spreads?.at(-1);
    if (spreads && last) {
      total({
        label: "Observed Squall spreads",
        value: number(spreads.length),
        detail: `New enemy marks at detonation · Last at ${clock(last.time)}`,
      });
      const hits = new Set(
        spreads.flatMap(({ damageEventIndex }) =>
          damageEventIndex === undefined ? [] : [damageEventIndex],
        ),
      );
      if (hits.size) {
        const damage = [...hits].reduce((sum, index) => sum + (data.events[index]?.[3] ?? 0), 0);
        total({
          label: "Matched Squall splash damage",
          value: number(damage),
          detail: `${number(hits.size)} linked hits on newly marked enemies`,
        });
      }
    }
    const delayedIndices = new Set(
      ownSpreads.flatMap(({ delayedDamageEventIndex }) =>
        delayedDamageEventIndex === undefined ? [] : [delayedDamageEventIndex],
      ),
    );
    const detonations = [...delayedIndices].flatMap((index) => {
      const event = data.events[index];
      return event && within(event[0]) ? [event] : [];
    });
    if (detonations.length) {
      total({
        label: "Matched delayed Squall damage",
        value: number(detonations.reduce((sum, event) => sum + event[3], 0)),
        detail: `${number(detonations.length)} linked hits when spread marks expired`,
      });
    }
  }
  if (kind === "augments" && id === 1180) {
    const grant = data.casts?.bigBrainGrants?.find(
      (entry) => entry.participantId === participantId && entry.time <= time,
    );
    if (grant) {
      statistics.push({
        label: "Observed initial shield grant",
        value: number(grant.amount),
        detail: `At ${clock(grant.time)} · Shield rose from zero and matched 3 × ability power`,
      });
    }
    const depletion = data.casts?.bigBrainAbsorption?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    if (depletion?.length) {
      total({
        label: "Estimated damage absorbed",
        value: number(depletion.reduce((sum, entry) => sum + entry.amount, 0)),
        detail: "Initial shield · No recorded refill before the break",
      });
    }
    const breaks = data.casts?.bigBrainBreaks?.filter(
      (entry) => entry.participantId === participantId && within(entry.time),
    );
    const last = breaks?.at(-1);
    if (breaks && last) {
      total({
        label: "Observed shield breaks",
        value: breaks.length.toLocaleString(),
        detail: `During champion damage · Last at ${clock(last.time)}`,
      });
    }
  }
  if (kind === "augments" && id === 1015) {
    const wrathDamage = data.itemDamage?.flatMap(({ eventIndex, itemId, participantId: owner }) => {
      const event = data.events[eventIndex];
      return itemId === 2140 && owner === participantId && event && within(event[0])
        ? [event[3]]
        : [];
    });
    if (wrathDamage?.length) {
      total({
        label: "Damage triggered by Elixir of Wrath",
        value: number(wrathDamage.reduce((total, amount) => total + amount, 0)),
        detail: `${number(wrathDamage.length)} matched damage records · Part of Circle of Death damage`,
      });
    }
  }
  if (kind === "augments" && id === 1329) {
    const knockups = data.casts?.crowdControl?.filter(
      (effect) =>
        effect.participantId === participantId &&
        effect.ability === "Biggest Snowball Ever" &&
        effect.kind === "knockup" &&
        overlaps(effect.start, effect.end),
    );
    if (knockups?.length) {
      const seconds = knockups.reduce((sum, effect) => sum + interval(effect.start, effect.end), 0);
      total({
        label: "Recorded champion knockups",
        value: number(knockups.filter((effect) => within(effect.start)).length),
        detail: `${seconds.toFixed(2)}s total observed duration`,
      });
    }
  }
  if (kind === "items") {
    if (id === 3109) {
      const impact = data.casts?.knightsVowImpact?.filter(
        (entry) => entry.participantId === participantId && within(entry.time),
      );
      for (const metric of ["avoided", "healing"] as const) {
        const rows = impact?.filter((entry) => entry.kind === metric);
        if (rows?.length) {
          const allies = new Set(rows.map(({ allyId }) => allyId));
          const ally =
            allies.size === 1 ? data.players.find((player) => allies.has(player.id)) : undefined;
          total({
            label:
              metric === "avoided" ? "Estimated ally damage avoided" : "Matched healing received",
            value: number(rows.reduce((total, row) => total + row.amount, 0)),
            detail: `${number(rows.length)} matched ${rows.length === 1 ? "event" : "events"}${ally ? ` · ${ally.champion}` : ""}`,
          });
        }
      }
    }
    if (id === 2502) {
      const pulses = data.casts?.unendingHealing?.filter(
        (pulse) => pulse.participantId === participantId && within(pulse.time),
      );
      if (pulses?.length) {
        total({
          label: "Matched self-healing",
          value: number(pulses.reduce((total, pulse) => total + pulse.amount, 0)),
          detail: `${number(pulses.length)} verified drain ${pulses.length === 1 ? "pulse" : "pulses"}`,
        });
      }
    }
    const hits = data.itemDamage?.flatMap(
      ({ eventIndex, itemId, participantId: owner, protectedParticipantId }) => {
        const event = data.events[eventIndex];
        return itemId === id && owner === participantId && event && within(event[0])
          ? [{ amount: event[3], protectedParticipantId }]
          : [];
      },
    );
    const recordedBurn = (id === 2503 || id === 6653) && recordedDamage;
    if (hits?.length && !recordedBurn) {
      total({
        label: itemDamageLabels[id] ?? "Recorded active damage",
        value: hits
          .reduce((damage, hit) => damage + hit.amount, 0)
          .toLocaleString(undefined, {
            maximumFractionDigits: 0,
          }),
        detail:
          id === 3748
            ? `${hits.length} matched damage records`
            : `${hits.length} champion ${hits.length === 1 ? "hit" : "hits"}`,
      });
      const byAlly = new Map<number, number>();
      for (const hit of hits) {
        if (hit.protectedParticipantId !== undefined) {
          byAlly.set(
            hit.protectedParticipantId,
            (byAlly.get(hit.protectedParticipantId) ?? 0) + hit.amount,
          );
        }
      }
      for (const [allyId, damage] of byAlly) {
        const ally = data.players.find((player) => player.id === allyId);
        if (ally) {
          total({
            label: `Redirected for ${ally.champion}`,
            value: damage.toLocaleString(undefined, { maximumFractionDigits: 0 }),
            detail: "Recorded damage taken by the holder",
          });
        }
      }
    }
  }
  if (kind === "items" && id === 3084) {
    const procs = data.casts?.heartsteel?.filter(
      (proc) => proc.participantId === participantId && within(proc.time),
    );
    const latest = procs?.at(-1);
    if (procs && latest) {
      const gains = procs.flatMap(({ healthGain }) =>
        healthGain === undefined ? [] : [healthGain],
      );
      const damage = procs.flatMap(({ damageEventIndex }) => {
        const event = damageEventIndex === undefined ? undefined : data.events[damageEventIndex];
        return event ? [event[3]] : [];
      });
      if ((!heartsteelHealth || from !== undefined) && !heartsteelItemStacks && gains.length) {
        total({
          label: "Matched bonus health gained",
          value: number(gains.reduce((total, gain) => total + gain, 0)),
          detail: `${gains.length} of ${procs.length} observed procs · Partial replay coverage`,
        });
      }
      if (damage.length) {
        total({
          label: "Matched Heartsteel damage",
          value: number(damage.reduce((total, amount) => total + amount, 0)),
          detail: `${damage.length} of ${procs.length} observed procs · Partial replay coverage`,
        });
      }
      const opponents = new Set(procs.map((proc) => proc.targetId)).size;
      total({
        label: "Observed Heartsteel procs",
        value: procs.length.toLocaleString(),
        detail: `${opponents} enemy ${opponents === 1 ? "champion" : "champions"} · Last at ${clock(latest.time)}`,
      });
    }
  }
  if (kind === "items" && id === 3110) {
    const slowedAttacks = data.casts?.frozenHeartHits?.flatMap(
      ({ eventIndex, itemOwnerId, estimatedWindupTicksAdded }) => {
        const event = data.events[eventIndex];
        return itemOwnerId === participantId && event && within(event[0])
          ? [{ attacker: event[1], estimatedWindupTicksAdded }]
          : [];
      },
    );
    if (slowedAttacks?.length) {
      const opponents = new Set(slowedAttacks.map((hit) => hit.attacker)).size;
      total({
        label: "Enemy autos landed in aura",
        value: slowedAttacks.length.toLocaleString(),
        detail: `${opponents} enemy ${opponents === 1 ? "champion" : "champions"} · View in Actions → Hits`,
      });
      const estimates = slowedAttacks.flatMap(({ estimatedWindupTicksAdded }) =>
        estimatedWindupTicksAdded === undefined ? [] : [estimatedWindupTicksAdded],
      );
      if (estimates.length) {
        const seconds = estimates.reduce((ticks, added) => ticks + added, 0) / 30;
        total({
          label: "Modeled windup delay",
          value: `${seconds.toFixed(2)}s`,
          detail: `${estimates.length} of ${slowedAttacks.length} slowed enemy autos · Based on pre-aura attack speed`,
        });
      }
    }
  }
  if (heartsteelHealth) {
    statistics.push({
      label: "Recorded Heartsteel bonus health",
      value: heartsteelHealth.health.toLocaleString(),
      detail: `Steel Your Heart quest · Last at ${clock(heartsteelHealth.time)}`,
    });
  }
  const fullEffect =
    kind === "augments"
      ? data.augmentDamage?.players
          .find((player) => player.participantId === participantId)
          ?.augments.find((augment) => augment.augmentId === id)
      : undefined;
  const effectHits =
    windowDetail && fullEffect
      ? (data.augmentDamage?.eventAttributions?.flatMap(({ eventIndex, augmentId }) => {
          const event = data.events[eventIndex];
          return augmentId === id && event && event[1] === participantId && within(event[0])
            ? [event]
            : [];
        }) ?? [])
      : undefined;
  const effect = effectHits
    ? {
        ...fullEffect,
        damage: effectHits.length ? effectHits.reduce((sum, event) => sum + event[3], 0) : null,
        instances: effectHits.length,
        championsHit: effectHits.length ? new Set(effectHits.map((event) => event[2])).size : null,
        firstHitAt: effectHits[0]?.[0],
        lastHitAt: effectHits.at(-1)?.[0],
        largestHit: effectHits.length
          ? effectHits.reduce((peak, event) => Math.max(peak, event[3]), 0)
          : null,
      }
    : fullEffect;
  if (
    !recordedDamage &&
    !(id === 1181 && effect?.metric === "direct") &&
    effect?.damage !== null &&
    effect?.damage !== undefined
  ) {
    total({
      label:
        id === 2098
          ? "Matched vital true damage"
          : effect.metric === "associated"
            ? "Associated effect damage"
            : "Direct effect damage",
      value: number(effect.damage),
      detail:
        id === 2098
          ? "Partial replay coverage"
          : effect.metric === "associated"
            ? "Reconstructed · Full damage of associated effects; extra damage added is not isolated."
            : "Reconstructed",
    });
  }
  if (kind === "augments") {
    if (id === 2098) {
      const damageLinked = effect?.instances ?? 0;
      const markerConfirmed = (data.casts?.enPassantMarkerActivations ?? []).filter(
        (event) => event.participantId === participantId && within(event.time),
      ).length;
      if (damageLinked || markerConfirmed) {
        total({
          label: "Verified vital activations",
          value: number(damageLinked + markerConfirmed),
          detail: markerConfirmed
            ? `${damageLinked} damage-linked · ${markerConfirmed} confirmed by replay markers alone · Partial replay coverage`
            : "Damage-linked · Partial replay coverage",
        });
      }
      const heals = (data.casts?.enPassantHealing ?? []).filter(
        (heal) => heal.participantId === participantId && within(heal.time),
      );
      const shieldDamage = data.casts?.enPassantShieldDamage?.filter(
        (hit) => hit.participantId === participantId && within(hit.time),
      );
      if (shieldDamage?.length) {
        total({
          label: "Matched vital damage to shields",
          value: number(shieldDamage.reduce((sum, hit) => sum + hit.amount, 0)),
          detail: "Shield loss matched to verified vital hits · Combined shield pool",
        });
      }
      if (damageLinked || markerConfirmed) {
        total({
          label: "Estimated vital healing",
          value: heals.length ? number(heals.reduce((sum, heal) => sum + heal.amount, 0)) : "—",
          detail: heals.length
            ? `${number(heals.reduce((sum, heal) => sum + heal.hits, 0))} of ${number(damageLinked + markerConfirmed)} verified vital activations with usable samples`
            : "No usable health and level samples",
        });
      }
    }
    if (id === 3118) {
      const axiom = data.casts?.arcaneAxiom?.find((row) => row.participantId === participantId);
      const refunds = axiom?.refunds.filter((refund) => within(refund.time));
      if (refunds?.length && axiom) {
        const qualifying = axiom.qualifyingDeaths.filter((death) => within(death)).length;
        total({
          label: "Observed ultimate cooldown saved",
          value: `${refunds.reduce((seconds, refund) => seconds + refund.seconds, 0).toFixed(2)}s`,
          detail: `Replay measured ${refunds.length} of ${qualifying} qualifying deaths${
            axiom.replacedAt !== undefined && axiom.replacedAt <= time
              ? ` · Before Pandora’s Box at ${clock(axiom.replacedAt)}`
              : ""
          }`,
        });
      }
    }
    if (id === 3078) {
      const hits = data.casts?.boomBassHits?.filter(({ eventIndex }) => {
        const event = data.events[eventIndex];
        return event && event[1] === participantId && within(event[0]);
      });
      if (hits?.length) {
        total({
          label: "Verified empowered champion hits",
          value: hits.length.toLocaleString(),
          detail: "Landed autos matched to the attack-speed charge · View in Actions → Hits",
        });
        const estimates = hits.flatMap(({ estimatedWindupTicksSaved }) =>
          estimatedWindupTicksSaved === undefined ? [] : [estimatedWindupTicksSaved],
        );
        if (estimates.length) {
          const seconds = estimates.reduce((ticks, saved) => ticks + saved, 0) / 30;
          total({
            label: "Modeled windup time saved",
            value: `${seconds.toFixed(2)}s`,
            detail: `${estimates.length} of ${hits.length} verified champion hits · Based on pre-charge attack speed`,
          });
        }
      }
    }
    if (id === 1181) {
      const autos = data.heavyHitterAutos?.[String(participantId)]?.filter(within);
      if (autos?.length) {
        total({
          label: "Identified landed autos",
          value: autos.length.toLocaleString(),
          detail: "Enemy champions · Includes critical autos",
        });
        const modeled = data.casts?.heavyHitter
          ?.find((row) => row.participantId === participantId)
          ?.hits.filter((hit) => within(hit.time));
        if (modeled?.length) {
          const recorded = modeled.flatMap(({ recordedDamageIndex }) => {
            const event =
              recordedDamageIndex === undefined ? undefined : data.events[recordedDamageIndex];
            return event ? [event[3]] : [];
          });
          if (recorded.length) {
            total({
              label: "Recorded matched bonus damage",
              value: number(recorded.reduce((sum, amount) => sum + amount, 0)),
              detail: `${recorded.length} of ${autos.length} identified landed autos · Already included in match damage`,
            });
          }
          total({
            label: "Modeled raw bonus damage",
            value: Math.round(modeled.reduce((sum, hit) => sum + hit.rawBonus, 0)).toLocaleString(),
            detail: `Before mitigation · 3.5% max health per auto · ${modeled.length} of ${autos.length} identified landed autos`,
          });
          const adjusted = modeled.flatMap(({ armorAdjustedBonus, rawBonus }) =>
            armorAdjustedBonus === undefined ? [] : [{ armorAdjustedBonus, rawBonus }],
          );
          if (adjusted.length) {
            const beforeArmor = Math.round(
              adjusted.reduce((sum, hit) => sum + hit.rawBonus, 0),
            ).toLocaleString();
            total({
              label: "Modeled bonus after armor",
              value: Math.round(
                adjusted.reduce((sum, hit) => sum + hit.armorAdjustedBonus, 0),
              ).toLocaleString(),
              detail: `From ${beforeArmor} raw damage across ${adjusted.length} of ${autos.length} identified landed autos · Uses armor and penetration${recorded.length ? " · Includes autos with a recorded match" : ""}`,
            });
          }
        }
      }
    }
    const trigger = eliminationMeasurements[id];
    const triggers = fullEffect?.eliminationTriggers;
    const triggerTimes = triggers?.times?.filter(within);
    const triggerCount = triggerTimes?.length ?? (!windowDetail ? triggers?.count : undefined);
    const lastTrigger =
      triggerTimes?.at(-1) ?? (!windowDetail ? triggers?.lastObservedAt : undefined);
    if (!hasRecordedKillCount && triggerCount && lastTrigger !== undefined && trigger) {
      total({
        label: trigger.label,
        value: number(triggerCount),
        detail: `${trigger.detail} · Last at ${clock(lastTrigger)}`,
      });
    }
    const lifetimeTriggers = triggers?.times?.filter((at) => at <= time);
    const count = lifetimeTriggers?.length ?? (!windowDetail ? triggers?.count : undefined);
    const lastObservedAt =
      lifetimeTriggers?.at(-1) ?? (!windowDetail ? triggers?.lastObservedAt : undefined);
    if (id === 1388 && count && lastObservedAt !== undefined) {
      statistics.push({
        label: "Ability haste from observed takedowns",
        value: (3 * count).toLocaleString(),
        detail: `${count} verified takedowns after acquisition · Last at ${clock(lastObservedAt)}`,
      });
    }
    if (id !== 2098 && effect?.instances) {
      const timing =
        effect.firstHitAt != null && effect.lastHitAt != null
          ? ` · ${clock(effect.firstHitAt)}–${clock(effect.lastHitAt)}`
          : "";
      total({
        label: "Identified effect instances",
        value: number(effect.instances),
        detail:
          effect.largestHit == null
            ? "Linked champion damage events"
            : `Largest hit ${effect.largestHit.toLocaleString(undefined, { maximumFractionDigits: 1 })}${timing}`,
      });
    }
    const bonus = data.augmentStatBonuses?.players.find(
      (player) => player.participantId === participantId && player.augmentId === id,
    );
    const apBonus = data.casts?.apScaling?.findLast(
      (entry) =>
        entry.participantId === participantId && entry.augmentId === id && entry.time <= time,
    );
    const metrics = bonus?.metrics.filter((metric) => id !== 2132 || metric.observedAt <= time);
    if (apBonus) {
      const label =
        id === 2009
          ? "AP bonus to attack speed and crit chance"
          : id === 2132
            ? "Omnivamp from AP"
            : "Ability haste from AP";
      const unit = id === 2009 ? " pp each" : id === 2132 ? " pp" : "";
      statistics.push({
        label,
        value: `${apBonus.amount > 0 ? "+" : ""}${apBonus.amount.toLocaleString(undefined, { maximumFractionDigits: 2 })}${unit}`,
        detail: `Calculated from recorded ability power at ${clock(apBonus.time)}`,
      });
    } else {
      for (const metric of metrics ?? [])
        statistics.push({
          label: metric.label,
          value:
            metric.value.toLocaleString(undefined, { maximumFractionDigits: 2 }) +
            (id === 2132 ? " pp" : metric.unit === "percent" ? "%" : ""),
          detail: `Calculated peak observed at ${clock(metric.observedAt)} · ${metric.sampleCount} ${metric.source === "calculated-from-recorded-replay-attributes" ? "replay updates" : "recorded observations"} after acquisition`,
        });
    }
  }
  return statistics;
}
const tabs = ["Stats", "Passed and rerolled"] as const;

function AugmentTabs({
  heading,
  effects,
  choices,
}: {
  heading: ReactNode;
  effects: ReactNode;
  choices: ReactNode;
}) {
  const [selected, setSelected] = useState(0);
  const base = useId();
  return (
    <>
      <div className="mo-choice-header">
        {heading}
        <div className="mo-choice-tabs" role="tablist" aria-label="Augment details">
          {tabs.map((label, index) => (
            <button
              key={label}
              type="button"
              role="tab"
              title={label}
              aria-label={label}
              aria-selected={selected === index}
              tabIndex={selected === index ? 0 : -1}
              id={base + index}
              aria-controls={`${base}-panel`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => setSelected(index)}
              onKeyDown={(event) => {
                if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                event.stopPropagation();
                const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
                setSelected(next);
                event.currentTarget.parentElement?.querySelectorAll("button")[next]?.focus();
              }}
            >
              <svg
                aria-hidden="true"
                width="18"
                height="18"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth="1.8"
                fill="none"
              >
                {index === 0 ? (
                  <path d="M3 20h18M6 17V9h2v8M11 17V4h2v13M16 17v-6h2v6" />
                ) : (
                  <path d="M3 5h3c4 0 8 14 12 14h3m-4-4 4 4-4 4M3 19h3c2 0 3-2 4-4m4-6c1-2 2-4 4-4h3m-4-4 4 4-4 4" />
                )}
              </svg>
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={base + selected}>
        {selected === 0 ? effects : choices}
      </div>
    </>
  );
}

export function AssetIcon({
  kind,
  id,
  catalog,
  data,
  participantId,
  time,
  from,
  totalsOnly = false,
  showGrants = true,
  showName = false,
}: {
  kind: AssetKind;
  id: number;
  catalog?: Catalog;
  data: MatchData;
  participantId?: number;
  time?: number;
  from?: number;
  totalsOnly?: boolean;
  showGrants?: boolean;
  showName?: boolean;
}) {
  const soul = kind === "augments" ? grantedSoulDetails[id] : undefined;
  const entry = soul
      ? { ...soul, icon: "/assets/loadouts/augments-1062.png", rarity: "silver" }
      : catalog?.[kind][String(id)],
    name = entry?.name ?? `${kind.slice(0, -1)} ${id}`;
  const anchor = useRef<HTMLButtonElement>(null),
    tooltip = useRef<HTMLDivElement>(null),
    closeTimer = useRef(0),
    tooltipId = useId();
  const [open, setOpen] = useState(false),
    [failed, setFailed] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0 });
  const statistics = open
    ? assetStatistics(data, kind, id, participantId, time, from, catalog).filter(
        (stat) => !totalsOnly || stat.selectionTotal,
      )
    : [];
  const replacement =
    kind === "augments"
      ? data.augmentTrackers?.provenance?.augmentReplacements?.find(
          (event) =>
            event.participantId === participantId &&
            event.augmentId === id &&
            event.time <= (time ?? data.duration),
        )
      : undefined;
  const replacementName =
    replacement?.replacementAugmentId !== undefined
      ? (catalog?.augments[String(replacement.replacementAugmentId)]?.name ??
        `Augment ${replacement.replacementAugmentId}`)
      : "Pandora’s Box";
  const acquisition =
    kind === "augments" && statistics.length === 0
      ? data.augmentTrackers?.provenance?.augmentAcquisitions.find(
          (entry) =>
            entry.participantId === participantId &&
            entry.augmentId === id &&
            entry.firstObservedAt <= (time ?? data.duration),
        )
      : undefined;
  const canShowGrants = showGrants && kind === "augments";
  const sticker =
    kind === "augments"
      ? data.augmentTrackers?.provenance?.heartsteelStickers?.awards.find(
          (award) =>
            award.participantId === participantId &&
            award.augmentId === id &&
            award.time <= (time ?? data.duration),
        )
      : undefined;
  const grants = canShowGrants
    ? observedAugmentGrants(data, participantId, time ?? data.duration)
        .filter((entry) => entry.grantingAugmentId === id)
        .sort((left, right) => left.firstObservedAt - right.firstObservedAt)
    : [];
  const grantsAugments =
    canShowGrants && (grants.length > 0 || [317, 12317, 1237, 1238, 1243].includes(id));
  const player = data.players.find((person) => person.id === participantId);
  const choice =
    kind === "augments" && player?.isSelf
      ? data.augmentChoices?.find((row) => row.picked === id)
      : undefined;
  const localGrant =
    canShowGrants && !grants.length && (time ?? data.duration) >= data.duration
      ? data.localGrants?.find((g) => g.participantId === participantId && g.marker === id)
      : undefined;
  const interactive = grants.length > 0 || Boolean(choice) || Boolean(localGrant);
  const show = () => {
    window.clearTimeout(closeTimer.current);
    const rect = anchor.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      left: Math.max(12, Math.min(rect.left, window.innerWidth - 372)),
      top: rect.bottom + 8,
    });
    setOpen(true);
  };
  const hide = () => {
    if (!interactive) {
      setOpen(false);
      return;
    }
    window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => {
      if (!tooltip.current?.contains(document.activeElement)) setOpen(false);
    }, 220);
  };
  useEffect(() => () => window.clearTimeout(closeTimer.current), []);
  useLayoutEffect(() => {
    if (!open) return;
    const anchorBounds = anchor.current?.getBoundingClientRect(),
      tooltipBounds = tooltip.current?.getBoundingClientRect();
    if (!anchorBounds || !tooltipBounds) return;
    const panelHeight = choice
      ? Math.min(window.innerHeight - 24, Math.max(tooltipBounds.height, 310))
      : tooltipBounds.height;
    const preferredTop =
      anchorBounds.bottom + panelHeight + 20 <= window.innerHeight
        ? anchorBounds.bottom + 8
        : anchorBounds.top - tooltipBounds.height - 8;
    const panel = anchor.current?.closest(".mo-interactive-asset-panel")?.getBoundingClientRect();
    const beside =
      panel && panel.left >= tooltipBounds.width + 20
        ? panel.left - tooltipBounds.width - 8
        : panel && panel.right + tooltipBounds.width + 20 <= window.innerWidth
          ? panel.right + 8
          : null;
    setPosition({
      left:
        beside ??
        Math.max(12, Math.min(anchorBounds.left, window.innerWidth - tooltipBounds.width - 12)),
      top: Math.max(
        12,
        Math.min(
          beside === null ? preferredTop : anchorBounds.top,
          window.innerHeight - tooltipBounds.height - 12,
        ),
      ),
    });
  }, [open, choice]);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const onScroll = (event: Event) => {
      if (!(event.target instanceof Node && tooltip.current?.contains(event.target))) close();
    };
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", close);
    window.addEventListener("keydown", onEscape);
    return () => {
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", close);
      window.removeEventListener("keydown", onEscape);
    };
  }, [open]);
  const icon =
    entry?.icon && (entry.icon.startsWith("/assets/") || entry.icon.startsWith("assets/"))
      ? entry.icon.startsWith("/")
        ? entry.icon
        : `/${entry.icon}`
      : null;
  const iconClass = `mo-icon${kind === "augments" ? " mo-augment-icon" : ""}${kind === "augments" && entry?.rarity ? ` mo-augment-${entry.rarity}` : ""}${replacement ? " mo-augment-replaced" : ""}${sticker ? " mo-augment-stickered" : ""}`;
  const artwork = (
    <>
      {icon && !failed ? <img src={icon} alt="" onError={() => setFailed(true)} /> : id}
      {replacement && (
        <span className="mo-augment-replacement-mark" aria-hidden="true">
          ↻
        </span>
      )}
      {sticker && (
        <span className="mo-heartsteel-sticker" aria-hidden="true">
          ♪
        </span>
      )}
    </>
  );
  const heading = (
    <div className="mo-tooltip-heading">
      {icon && !failed && <img src={icon} alt="" />}
      <div>
        <strong>{name}</strong>
        {replacement && (
          <div className="mo-tooltip-replaced">
            Replaced by {replacementName} at {clock(replacement.time)}
          </div>
        )}
      </div>
    </div>
  );
  const trackerStatus =
    choice && !statistics.length
      ? data.augmentTrackers?.players
          .find((row) => row.participantId === participantId)
          ?.augments.find((row) => row.augmentId === id)?.status
      : undefined;
  const effects = (
    <>
      {entry?.description && <p>{entry.description}</p>}
      {sticker && (
        <p>
          <strong>HEARTSTEEL · {sticker.member === "KSante" ? "K’Sante" : sticker.member}</strong>
          {" · "}
          {
            {
              Aphelios: "+2 stat anvils",
              Ezreal: "+4 attack damage and +4 ability power per level",
              Kayn: "+5% omnivamp",
              KSante: "+1 level and +1 level cap",
              Sett: "+30 health per level",
              Yone: "+40% attack speed and +20 ability haste",
            }[sticker.member]
          }
        </p>
      )}
      {acquisition && <p>First observed in replay at {clock(acquisition.firstObservedAt)}</p>}
      {grantsAugments && (
        <section aria-label="Augments received">
          <strong>Augments received</strong>
          {grants.length ? (
            <AugmentList
              ids={grants.map((grant) => grant.augmentId)}
              participantId={participantId}
              catalog={catalog}
              data={data}
              time={time}
              from={from}
              showGrants={false}
            />
          ) : localGrant ? (
            <>
              <small>
                {localGrant.source === "confirmed"
                  ? "Confirmed by you"
                  : "Inferred from local replays"}
              </small>
              <AugmentList
                ids={localGrant.ids}
                participantId={participantId}
                catalog={catalog}
                data={data}
                time={time}
                from={from}
                showGrants={false}
              />
            </>
          ) : (
            <p>No granted augment could be identified in this recording.</p>
          )}
        </section>
      )}
      {choice && !statistics.length && !grantsAugments && !sticker && !acquisition && (
        <section aria-label="Stats availability">
          <small>
            {trackerStatus === "unsupported"
              ? "Recorded counters are unavailable for this replay version."
              : "No impact stats recorded for this augment."}
          </small>
        </section>
      )}
      {statistics.length > 0 && (
        <section aria-label="Recorded effects">
          {player && (
            <p className="mo-tooltip-owner">
              {player.champion} · {player.summoner}
            </p>
          )}
          {statistics.map((statistic) => (
            <div key={statistic.label} className="mo-tooltip-stat">
              <div>
                <span>{statistic.label}</span>
                <strong>{statistic.value}</strong>
              </div>
              <small>{statistic.detail}</small>
            </div>
          ))}
        </section>
      )}
    </>
  );
  const panelContent = choice ? (
    <AugmentTabs
      heading={heading}
      effects={effects}
      choices={
        <section aria-label="Your augment choice">
          <strong>Passed</strong>
          <AugmentList ids={choice.passed} data={data} catalog={catalog} showGrants={false} />
          {choice.rerolled.length > 0 && (
            <>
              <strong>Rerolled</strong>
              <AugmentList ids={choice.rerolled} data={data} catalog={catalog} showGrants={false} />
            </>
          )}
        </section>
      }
    />
  ) : (
    <>
      {heading}
      {effects}
    </>
  );
  return (
    <>
      <button
        type="button"
        ref={anchor}
        className={showName ? "mo-augment-option" : iconClass}
        aria-label={replacement ? `${name} (replaced)` : name}
        aria-describedby={open && !interactive ? tooltipId : undefined}
        aria-haspopup={interactive ? "dialog" : undefined}
        aria-expanded={interactive ? open : undefined}
        aria-controls={open && interactive ? tooltipId : undefined}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        onKeyDown={(event) => {
          if (
            !interactive ||
            (event.key !== "ArrowDown" && (event.key !== "Tab" || event.shiftKey))
          )
            return;
          const first = tooltip.current?.querySelector<HTMLButtonElement>(
            'button:not([tabindex="-1"])',
          );
          if (!first) return;
          event.preventDefault();
          first.focus();
        }}
        onClick={() => (open ? setOpen(false) : show())}
      >
        {showName ? (
          <>
            <span className={iconClass}>{artwork}</span>
            <span>{name}</span>
          </>
        ) : (
          artwork
        )}
      </button>
      {open &&
        createPortal(
          interactive ? (
            <div
              ref={tooltip}
              id={tooltipId}
              className="mo-asset-tooltip mo-interactive-asset-panel"
              role="dialog"
              aria-label={name}
              onMouseEnter={() => window.clearTimeout(closeTimer.current)}
              onMouseLeave={hide}
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget)) hide();
              }}
              style={
                choice
                  ? { ...position, maxHeight: `calc(100vh - ${position.top + 12}px)` }
                  : position
              }
            >
              {panelContent}
            </div>
          ) : (
            <div
              ref={tooltip}
              id={tooltipId}
              className="mo-asset-tooltip"
              role="tooltip"
              style={position}
            >
              {panelContent}
            </div>
          ),
          document.body,
        )}
    </>
  );
}

export function AugmentList({
  ids,
  participantId,
  catalog,
  data,
  time,
  from,
  showGrants,
}: {
  ids: number[];
  participantId?: number;
  catalog?: Catalog;
  data: MatchData;
  time?: number;
  from?: number;
  showGrants?: boolean;
}) {
  return (
    <ul className="mo-augment-list">
      {ids.map((id) => (
        <li className="mo-augment-detail" key={id}>
          <AssetIcon
            kind="augments"
            id={id}
            participantId={participantId}
            catalog={catalog}
            data={data}
            time={time}
            from={from}
            showGrants={showGrants}
            showName
          />
        </li>
      ))}
    </ul>
  );
}
