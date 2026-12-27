import { z } from "zod";

const finite = z.number().finite();
const ShieldObservationSchema = z.object({
  time: finite.nonnegative(),
  participantId: z.number().int(),
  amount: finite.positive(),
});
const EchoCastSchema = z.object({
  time: finite.nonnegative(),
  damage: z.array(
    z.object({
      time: finite.nonnegative(),
      targetId: z.number().int().positive(),
      amount: finite.positive(),
    }),
  ),
});
export const MatchIdSchema = z.string().regex(/^(?:[A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})$/);
export const ValuesSchema = z.record(z.string(), z.union([finite, z.boolean(), z.null()]));
export const PlayerSchema = z.object({
  id: z.number().int(),
  champion: z.string(),
  summoner: z.string(),
  team: z.string(),
  kills: finite,
  deaths: finite,
  assists: finite.nullable().optional(),
  isSelf: z.boolean().default(false),
  expected: finite,
  decoded: finite,
  incompleteDamage: z.boolean().optional(),
  color: z.string().optional(),
});
export const EliminationSchema = z.object({
  time: finite,
  killer: z.number().nullable(),
  victim: z.number(),
  assists: z.array(z.number()).optional(),
  position: z.object({ x: finite, y: finite }).nullable().optional(),
  damageReceived: z.array(z.looseObject({})).optional(),
  teamfightDamageReceived: z.array(z.looseObject({})).optional(),
  damageContributionScope: z.string().optional(),
});
export const BuildEventSchema = z.object({
  time: finite,
  participantId: z.number(),
  type: z.string().optional(),
  itemId: z.number().optional(),
  beforeId: z.number().optional(),
  afterId: z.number().optional(),
  skillSlot: z.number().optional(),
  levelUpType: z.string().nullable().optional(),
  action: z.string().optional(),
  level: z.number().optional(),
});
const RuneSchema = z.object({
  id: z.number(),
  values: z.array(finite).default([]),
});
export const DetailsSchema = z.object({
  schema: z.string().optional(),
  match: z
    .object({
      queueId: z.number().nullable().optional(),
      mapId: z.number().nullable().optional(),
      gameMode: z.string().nullable().optional(),
      playedAt: z.string().nullable().optional(),
      patch: z.string().nullable().optional(),
    })
    .optional(),
  players: z
    .array(
      z.object({
        id: z.number(),
        values: ValuesSchema.default({}),
        skinId: z.number().nullable().optional(),
        items: z.array(z.number().nullable()).default([]),
        spells: z.array(z.number()).default([]),
        augments: z.array(z.number()).default([]),
        role: z.string().nullable().optional(),
        runes: z
          .object({
            styles: z.array(z.object({ selections: z.array(RuneSchema).default([]) })).default([]),
            shards: z.record(z.string(), z.number()).optional(),
          })
          .nullable()
          .optional(),
      }),
    )
    .default([]),
  teams: z
    .array(
      z.object({
        id: z.number(),
        win: z.boolean().nullable().optional(),
        objectives: z
          .record(z.string(), z.object({ kills: finite.optional(), first: z.boolean().optional() }))
          .default({}),
        bans: z.array(z.looseObject({})).default([]),
      }),
    )
    .default([]),
  events: z.array(BuildEventSchema).default([]),
});
const StatsPlayerSchema = z.object({ id: z.number(), values: ValuesSchema });
export const AdvancedStatsSchema = z.object({
  schema: z.literal("league-advanced-stats/v1"),
  matchId: MatchIdSchema,
  mapId: z.number().nullable().optional(),
  source: z.string().optional(),
  final: z.array(StatsPlayerSchema),
  snapshots: z.array(z.object({ time: finite, players: z.array(StatsPlayerSchema) })),
  details: DetailsSchema.optional(),
});
const StatBonusFieldsSchema = z.object({
  label: z.string(),
  value: finite,
  unit: z.string(),
  stat: z.string(),
  observedAt: finite,
  acquiredAt: finite,
  validBefore: finite.optional(),
  sampleCount: finite.nonnegative(),
});
const StatBonusMetricSchema = z.discriminatedUnion("source", [
  StatBonusFieldsSchema.extend({
    source: z.literal("calculated-from-recorded-snapshots"),
    formula: z.object({
      inputStat: z.string(),
      coefficient: finite,
      calculation: z.string(),
      constant: finite.optional(),
    }),
  }),
  StatBonusFieldsSchema.extend({
    source: z.literal("calculated-from-recorded-replay-attributes"),
    formula: z.object({
      kind: z.literal("bonus-defenses"),
      constant: finite,
      armorCoefficient: finite,
      magicResistCoefficient: finite,
      calculation: z.string(),
    }),
  }),
]);
const MetricSchema = z.object({
  label: z.string(),
  value: finite.nullable(),
  unit: z.string(),
  scope: z.string().optional(),
  kind: z.string().optional(),
  lastObservedAt: finite.nullable().optional(),
  history: z
    .array(
      z.object({
        start: finite,
        samples: z.array(z.object({ time: finite, value: finite })),
      }),
    )
    .optional(),
  variableIndex: z.number().optional(),
  decimals: z.number().nullable().optional(),
  observationScope: z.string().optional(),
  aggregation: z.enum(["max-observed"]).optional(),
  source: z.string().optional(),
  sourceQuestId: z.number().int().nonnegative().optional(),
});
const AugmentTrackerSchema = z.object({
  augmentId: z.number(),
  status: z.string(),
  reason: z.string().optional(),
  metrics: z.array(MetricSchema).default([]),
});
const ItemTrackerSchema = z.object({
  itemId: z.number(),
  status: z.string(),
  inventorySlot: z.number().optional(),
  metrics: z.array(MetricSchema).default([]),
});
const TrackersSchema = z.object({
  status: z.string(),
  provenance: z
    .object({
      heartsteelStickers: z
        .object({
          observations: z.array(
            z.object({
              participantId: z.number(),
              samples: z.array(
                z.object({ time: finite, stats: z.record(z.string(), finite.nonnegative()) }),
              ),
            }),
          ),
          awards: z.array(
            z.object({
              participantId: z.number(),
              augmentId: z.number(),
              time: finite,
              member: z.enum(["Aphelios", "Ezreal", "Kayn", "KSante", "Sett", "Yone"]),
            }),
          ),
        })
        .optional(),
      augmentAcquisitions: z
        .array(
          z.object({ participantId: z.number(), augmentId: z.number(), firstObservedAt: finite }),
        )
        .default([]),
      pandoraGrants: z
        .array(
          z.object({
            participantId: z.number(),
            pandoraId: z.number(),
            augmentId: z.number(),
            firstObservedAt: finite,
          }),
        )
        .default([]),
      augmentReplacements: z
        .array(
          z.object({
            participantId: z.number(),
            augmentId: z.number(),
            replacementAugmentId: z.number().optional(),
            time: finite.nonnegative(),
          }),
        )
        .optional(),
      transmuteGrants: z
        .array(
          z.object({
            participantId: z.number(),
            grantingAugmentId: z.number(),
            augmentId: z.number(),
            firstObservedAt: finite,
          }),
        )
        .default([]),
      soulGrants: z
        .array(
          z.object({
            participantId: z.number(),
            grantingAugmentId: z.number(),
            augmentId: z.number(),
            firstObservedAt: finite,
          }),
        )
        .optional(),
    })
    .optional(),
  players: z
    .array(
      z.object({ participantId: z.number(), augments: z.array(AugmentTrackerSchema).default([]) }),
    )
    .default([]),
});
const ItemTrackersSchema = z.object({
  status: z.string(),
  players: z
    .array(z.object({ participantId: z.number(), items: z.array(ItemTrackerSchema).default([]) }))
    .default([]),
});
export const SpikeSchema = z.object({
  participantId: z.number(),
  start: finite,
  end: finite,
  damage: finite,
  dps: finite,
  baselineDps: finite.optional(),
  ratio: finite.nullable().optional(),
  eventCount: z.number().optional(),
  progression: z.object({ level: finite.nullable().optional() }).nullable().optional(),
  recentPurchases: z.array(BuildEventSchema).default([]),
});
const ContributionSchema = z.object({
  participantId: z.number(),
  damage: finite,
  share: finite.optional(),
});
const KsEventSchema = z.object({
  time: finite,
  killer: z.number().nullable(),
  victim: z.number(),
  classification: z.string(),
  lifeStart: finite.optional(),
  killerDamage: finite.optional(),
  championDamage: finite.optional(),
  killerShare: finite.nullable().optional(),
  contributions: z.array(ContributionSchema).default([]),
});
export const MatchDataSchema = z.object({
  matchId: MatchIdSchema,
  revision: z.string(),
  duration: finite.nonnegative(),
  mapId: z.number().nullable().optional(),
  queueId: z.number().nullable().optional(),
  playedAt: z.string().nullable().optional(),
  result: z.string().nullable().optional(),
  version: z.string(),
  file: z.string(),
  analysisReady: z.boolean(),
  players: z.array(PlayerSchema),
  events: z.array(
    z.tuple([
      finite,
      z.number(),
      z.number(),
      finite,
      z.string().nullable().optional(),
      z.string().optional(),
      z.string().nullable().optional(),
    ]),
  ),
  casts: z
    .object({
      status: z.literal("available"),
      coverage: z.enum(["mel-radiant-barrage", "verified-abilities"]).optional(),
      events: z.array(
        z.object({
          id: z.string().min(1),
          time: finite.nonnegative(),
          participantId: z.number().int().positive(),
          ability: z.string().min(1).optional(),
          skillshot: z.literal(true).optional(),
          hitEventIndices: z.array(z.number().int().nonnegative()).optional(),
          projectileCollision: z
            .object({ targetId: z.number().int().positive(), time: finite.nonnegative() })
            .optional(),
          targetReveal: z
            .object({ targetId: z.number().int().positive(), time: finite.nonnegative() })
            .optional(),
          controlEventIndices: z.array(z.number().int().nonnegative()).optional(),
          chargeSeconds: finite.nonnegative().optional(),
          projectileFlightSeconds: finite.nonnegative().optional(),
          cooldownRefundSeconds: finite.positive().optional(),
          projectileTravelUnits: finite.nonnegative().optional(),
          projectileParameters: z
            .object({ speedUnitsPerSecond: finite.positive(), rangeUnits: finite.positive() })
            .optional(),
          echoCast: z
            .discriminatedUnion("kind", [
              EchoCastSchema.extend({
                kind: z.literal("volley"),
                delayFromLaunch: finite.positive(),
                secondaryDamage: EchoCastSchema.shape.damage.optional(),
                ludensDamage: EchoCastSchema.shape.damage.optional(),
                ludensPrimaryDamage: EchoCastSchema.shape.damage.optional(),
              }),
              EchoCastSchema.extend({ kind: z.literal("area") }),
              EchoCastSchema.extend({ kind: z.literal("area-activation"), damage: z.tuple([]) }),
              EchoCastSchema.extend({
                kind: z.literal("inferred-area"),
                hemorrhageDamage: EchoCastSchema.shape.damage.optional(),
              }),
            ])
            .optional(),
          outcome: z.enum(["missed", "non-champion"]).optional(),
        }),
      ),
      skillshotHits: z
        .array(z.object({ eventIndex: z.number().int().nonnegative(), ability: z.string().min(1) }))
        .optional(),
      crowdControl: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            targetId: z.number().int().positive(),
            ability: z.string().min(1),
            kind: z.enum(["root", "charm", "knockup", "stun", "slow", "hook"]),
            start: finite.nonnegative(),
            end: finite.nonnegative(),
          }),
        )
        .optional(),
      mysticPunchRefunds: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            hitTarget: z.enum(["champion", "other"]).optional(),
            basicSeconds: finite.positive(),
            ultimateSeconds: finite.positive(),
            abilities: z.number().int().min(2).max(4),
          }),
        )
        .optional(),
      recursionCooldowns: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            seconds: finite.positive(),
            ability: z.enum(["Lacerate", "Ethereal Chains", "Tides of Blood"]),
          }),
        )
        .optional(),
      arcaneAxiom: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            qualifyingDeaths: z.array(finite.nonnegative()),
            refunds: z.array(z.object({ time: finite.nonnegative(), seconds: finite.positive() })),
            replacedAt: finite.nonnegative().optional(),
          }),
        )
        .optional(),
      heavyHitter: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            hits: z.array(
              z.object({
                time: finite.nonnegative(),
                rawBonus: finite.positive(),
                armorAdjustedBonus: finite.positive().optional(),
                recordedDamageIndex: z.number().int().nonnegative().optional(),
              }),
            ),
          }),
        )
        .optional(),
      heartsteel: z
        .array(
          z.object({
            time: finite.nonnegative(),
            participantId: z.number().int().positive(),
            targetId: z.number().int().positive(),
            healthGain: finite.positive().optional(),
            damageEventIndex: z.number().int().nonnegative().optional(),
          }),
        )
        .optional(),
      heartsteelHealth: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            observations: z.array(
              z.object({ time: finite.nonnegative(), health: z.number().int().nonnegative() }),
            ),
          }),
        )
        .optional(),
      weaponDestiny: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            itemId: z.number().int().positive(),
            validBefore: finite.nonnegative().optional(),
            observations: z.array(
              z.object({ time: finite.nonnegative(), upgrades: z.number().int().nonnegative() }),
            ),
            stats: z.array(
              z.object({
                stat: z.string(),
                perUpgrade: finite.positive(),
                corroborated: z.boolean(),
              }),
            ),
          }),
        )
        .optional(),
      boomBassHits: z
        .array(
          z.object({
            eventIndex: z.number().int().nonnegative(),
            attackSpeedPercent: z.tuple([finite.nonnegative(), finite.nonnegative()]).optional(),
            estimatedWindupTicksSaved: z.number().int().positive().optional(),
          }),
        )
        .optional(),
      frozenHeartHits: z
        .array(
          z.object({
            eventIndex: z.number().int().nonnegative(),
            itemOwnerId: z.number().int().positive(),
            auraStart: finite.nonnegative().optional(),
            estimatedWindupTicksAdded: z.number().int().positive().optional(),
          }),
        )
        .optional(),
      shadowflameDamage: z
        .array(
          z.object({
            eventIndex: z.number().int().nonnegative(),
            bonusDamage: finite.positive(),
          }),
        )
        .optional(),
      goliathAttackDamage: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            amount: finite.positive(),
          }),
        )
        .optional(),
      witchfulAnnieDamage: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            effect: z.enum(["AnnieQ", "AnnieW", "AnnieE", "AnnieR"]),
            amount: finite.positive(),
          }),
        )
        .optional(),
      goliathAdaptive: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            stat: z.enum(["AD", "AP"]),
            amount: finite.positive(),
          }),
        )
        .optional(),
      muramanaAwe: z
        .array(
          z.object({
            participantId: z.number().int(),
            time: finite,
            maxMana: finite.positive(),
            bonusAD: finite.positive(),
          }),
        )
        .optional(),
      bloodthirsterHealing: z
        .array(
          z.object({ participantId: z.number().int(), time: finite, amount: finite.positive() }),
        )
        .optional(),
      enPassantHealing: z
        .array(
          z.object({
            participantId: z.number().int(),
            time: finite.nonnegative(),
            amount: finite.nonnegative(),
            hits: z.number().int().positive(),
          }),
        )
        .optional(),
      enPassantMarkerActivations: z
        .array(z.object({ participantId: z.number().int(), time: finite.nonnegative() }))
        .optional(),
      enPassantShieldDamage: z
        .array(
          z.object({
            participantId: z.number().int(),
            time: finite.nonnegative(),
            amount: finite.positive(),
          }),
        )
        .optional(),
      itemStatPeaks: z
        .array(
          z.object({
            participantId: z.number().int(),
            itemId: z.number().int(),
            stat: z.enum(["armor", "magicResistance", "abilityPower"]),
            time: finite,
            value: finite,
          }),
        )
        .optional(),
      seryldaSlows: z
        .array(
          z.object({
            participantId: z.number().int(),
            target: z.number().int(),
            start: finite,
            end: finite,
          }),
        )
        .optional(),
      hextechSoulSlows: z
        .array(
          z.object({
            participantId: z.number().int(),
            target: z.number().int(),
            start: finite,
            end: finite,
          }),
        )
        .optional(),
      ragebladeWindows: z
        .array(
          z.object({
            participantId: z.number().int(),
            start: finite,
            end: finite,
            fullStackStart: finite.optional(),
          }),
        )
        .optional(),
      eclipseShields: z
        .array(
          z.object({
            participantId: z.number().int(),
            time: finite,
            grant: z.object({ time: finite, amount: finite }).optional(),
            breakObservedAt: finite.optional(),
          }),
        )
        .optional(),
      apScaling: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            augmentId: z.number().int().positive(),
            time: finite.nonnegative(),
            amount: finite,
          }),
        )
        .optional(),
      blueBarrierShields: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            amount: finite.positive(),
          }),
        )
        .optional(),
      steadfasterEntries: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            time: finite.nonnegative(),
            armor: finite.positive(),
            magicResistance: finite.positive(),
          }),
        )
        .optional(),
      madScientistForms: z
        .array(
          z.object({
            participantId: z.number().int(),
            time: finite,
            form: z.enum(["tiny", "large"]),
          }),
        )
        .optional(),
      augmentActivations: z
        .array(
          z.object({
            participantId: z.number().int().positive(),
            augmentId: z.number().int().positive(),
            start: finite.nonnegative(),
            end: finite.nonnegative().optional(),
            earlyUltimateAt: finite.nonnegative().optional(),
            earlyUltimateHitIndices: z.array(z.number().int().nonnegative()).optional(),
            cooldownRefund: z
              .object({ seconds: finite.positive(), abilities: z.number().int().min(1).max(3) })
              .optional(),
            shieldGranted: z
              .object({ time: finite.nonnegative(), amount: finite.positive() })
              .optional(),
          }),
        )
        .optional(),
      bigBrainBreaks: z
        .array(
          z.object({
            time: finite.nonnegative(),
            participantId: z.number().int(),
            eventIndex: z.number().int().nonnegative().optional(),
          }),
        )
        .optional(),
      knightsVowImpact: z
        .array(
          z.object({
            kind: z.enum(["avoided", "healing"]),
            participantId: z.number().int(),
            allyId: z.number().int(),
            time: finite.nonnegative(),
            amount: finite.positive(),
          }),
        )
        .optional(),
      augmentHitHealing: z
        .array(
          z.object({
            time: finite.nonnegative(),
            participantId: z.number().int(),
            augmentId: z.number().int(),
            amount: finite.positive(),
            spell: z.string().optional(),
          }),
        )
        .optional(),
      unendingHealing: z
        .array(
          z.object({
            time: finite.nonnegative(),
            participantId: z.number().int(),
            amount: finite.positive(),
          }),
        )
        .optional(),
      squallSpreads: z
        .array(
          z.object({
            time: finite.nonnegative(),
            participantId: z.number().int(),
            primaryId: z.number().int(),
            targetId: z.number().int(),
            damageEventIndex: z.number().int().nonnegative().optional(),
            delayedDamageEventIndex: z.number().int().nonnegative().optional(),
          }),
        )
        .optional(),
      squallCounterBoundaries: z
        .array(
          z.object({
            participantId: z.number().int(),
            itemStart: finite.nonnegative(),
            firstSampleAt: finite.nonnegative(),
            baseline: finite.nonnegative(),
          }),
        )
        .optional(),
      bigBrainGrants: z.array(ShieldObservationSchema).optional(),
      bigBrainAbsorption: z.array(ShieldObservationSchema).optional(),
      autoAttackStarts: z
        .array(
          z.object({
            eventIndex: z.number().int().nonnegative(),
            start: finite.nonnegative(),
            estimatedRelease: finite.nonnegative().optional(),
          }),
        )
        .optional(),
    })
    .optional(),
  eliminations: z.array(EliminationSchema),
  positionSource: z.string().nullable().optional(),
  eliminationValidation: z.object({ kdaVerified: z.boolean().optional() }).default({}),
  progression: z
    .object({
      status: z.string().optional(),
      events: z.array(BuildEventSchema).default([]),
      purchases: z.array(BuildEventSchema).default([]),
    })
    .default({ events: [], purchases: [] }),
  matchDetails: DetailsSchema.nullable().optional(),
  advancedStats: AdvancedStatsSchema.optional(),
  localGrants: z
    .array(
      z.object({
        participantId: z.number(),
        marker: z.number(),
        ids: z.array(z.number()),
        source: z.enum(["confirmed", "inferred"]),
      }),
    )
    .optional(),
  augmentChoices: z
    .array(
      z.object({
        picked: z.number().int().positive(),
        passed: z.array(z.number().int().positive()).length(2),
        rerolled: z.array(z.number().int().positive()),
      }),
    )
    .optional(),
  augmentTrackers: TrackersSchema.nullable().optional(),
  itemTrackers: ItemTrackersSchema.nullable().optional(),
  nativeAttributes: z
    .object({
      schema: z.literal("league-native-attributes/v1"),
      revision: z.string(),
      status: z.enum(["partial", "unavailable"]),
      observations: z.array(
        z.object({
          time: finite,
          participantId: z.number(),
          values: z.object({ bonusArmor: finite, bonusMagicResistance: finite }),
        }),
      ),
      provenance: z
        .object({
          source: z.literal("recorded-hero-replication"),
          build: z.string(),
          supported: z.boolean(),
        })
        .optional(),
    })
    .nullable()
    .optional(),
  augmentStatBonuses: z
    .object({
      schema: z.literal("league-augment-stat-bonuses/v1"),
      revision: z.string(),
      status: z.enum(["partial", "unavailable"]),
      meaning: z.string(),
      players: z.array(
        z.object({
          participantId: z.number(),
          augmentId: z.number(),
          metrics: z.array(StatBonusMetricSchema),
        }),
      ),
    })
    .optional(),
  collectorBonusGold: z
    .array(
      z.object({
        participantId: z.number().int(),
        killTimes: z.array(finite),
        goldPerKill: z.number().int().positive(),
      }),
    )
    .optional(),
  itemDamage: z
    .array(
      z.object({
        eventIndex: z.number().int().nonnegative(),
        itemId: z.number().int(),
        participantId: z.number().int(),
        protectedParticipantId: z.number().int().optional(),
      }),
    )
    .optional(),
  augmentDamage: z
    .object({
      eventAttributions: z
        .array(
          z.object({ eventIndex: z.number().int().nonnegative(), augmentId: z.number().int() }),
        )
        .optional(),
      effectNames: z.record(z.string(), z.string()).optional(),
      players: z
        .array(
          z.object({
            participantId: z.number(),
            augments: z.array(
              z.object({
                augmentId: z.number(),
                damage: finite.nullable().optional(),
                hits: finite.optional(),
                instances: finite.optional(),
                championsHit: finite.nullable().optional(),
                firstHitAt: finite.nullable().optional(),
                lastHitAt: finite.nullable().optional(),
                largestHit: finite.nullable().optional(),
                eliminationTriggers: z
                  .object({
                    count: finite,
                    lastObservedAt: finite,
                    times: z.array(finite).optional(),
                  })
                  .optional(),
                metric: z.string().optional(),
                status: z.string().optional(),
                reason: z.string().optional(),
              }),
            ),
          }),
        )
        .default([]),
    })
    .nullable()
    .optional(),
  heavyHitterAutos: z.record(z.string(), z.array(finite.nonnegative())).optional(),
  ks: z
    .object({
      status: z.string(),
      threshold: finite.optional(),
      reason: z.string().nullable().optional(),
      events: z.array(KsEventSchema).default([]),
      players: z
        .array(z.object({ participantId: z.number(), ks: finite, assessedKills: finite }))
        .default([]),
    })
    .default({ status: "unavailable", events: [], players: [] }),
  spikes: z.array(SpikeSchema).default([]),
  itemNames: z.record(z.string(), z.string()).default({}),
  damageSamples: z
    .array(z.object({ time: finite, participantId: z.number(), cumulativeDamage: finite }))
    .default([]),
  sampleIntervalSeconds: finite.default(0),
});
export const CatalogEntrySchema = z.object({
  name: z.string(),
  description: z.string().default(""),
  icon: z.string().optional(),
  rarity: z.string().optional(),
  tier: z.string().optional(),
});
export const CatalogSchema = z.object({
  version: z.string().optional(),
  metadataVersion: z.string().optional(),
  patch: z.string().optional(),
  items: z.record(z.string(), CatalogEntrySchema),
  spells: z.record(z.string(), CatalogEntrySchema),
  augments: z.record(z.string(), CatalogEntrySchema),
  runes: z.record(z.string(), CatalogEntrySchema),
});
const SummaryPlayerSchema = z.object({
  id: z.number(),
  champion: z.string(),
  summonerName: z.string(),
  team: z.number(),
  kills: finite,
  deaths: finite,
  assists: finite.nullable().optional(),
  championDamage: finite,
  win: z.boolean(),
});
export const HistoryRowSchema = z.object({
  matchId: MatchIdSchema,
  build: z.string(),
  graphReady: z.boolean(),
  damageInstancesReady: z.boolean().default(false),
  href: z.string().optional(),
  summary: z.object({
    durationSeconds: finite,
    playedAt: z.string().nullable().optional(),
    queueId: z.number().nullable().optional(),
    mapId: z.number().nullable().optional(),
    selfParticipantId: z.number().nullable().optional(),
    participants: z.array(SummaryPlayerSchema),
  }),
  ks: z
    .object({
      players: z
        .array(z.object({ participantId: z.number(), ks: finite, assessedKills: finite }))
        .default([]),
    })
    .optional(),
});
export const HistorySchema = z.object({
  schema: z.literal("league-history/v1"),
  updatedAt: z.string(),
  matches: z.array(HistoryRowSchema),
  errorCount: z.number().default(0),
});
export const ProgressSchema = z.object({
  status: z.string(),
  message: z.string(),
  requestedAt: finite.optional(),
  stageStartedAt: finite.optional(),
  elapsedSeconds: finite.optional(),
  estimatedRemainingSeconds: finite.nullable().optional(),
  estimateLabel: z.string().nullable().optional(),
  downloadProgress: finite.nullable().optional(),
});
const DownloadQueueSchema = z.object({
  ids: z.array(z.string()),
  held: z.array(z.string()),
  paused: z.boolean(),
  active: z.string().nullable(),
  retryAt: z.string().nullable(),
  deferred: z.record(z.string(), z.string()),
});
export type DownloadQueue = z.infer<typeof DownloadQueueSchema>;
export const ImportEventSchema = z.object({
  queue: DownloadQueueSchema.optional(),
  replayAllowance: z.object({ remaining: z.number(), limited: z.boolean() }).optional(),
  matches: z.record(z.string(), ProgressSchema).default({}),
  indexRevision: z.string().nullable().optional(),
  observedAt: finite.optional(),
});
export const MatchEventSchema = z.object({
  revision: z.string(),
  progress: ProgressSchema.nullable().optional(),
});
export const PositionsSchema = z.object({
  events: z.array(EliminationSchema),
  source: z.string().optional(),
});

export type MatchData = z.infer<typeof MatchDataSchema>;
export type Player = z.infer<typeof PlayerSchema>;
export type Elimination = z.infer<typeof EliminationSchema>;
export type MatchDetails = z.infer<typeof DetailsSchema>;
export type AdvancedStats = z.infer<typeof AdvancedStatsSchema>;
export type Catalog = z.infer<typeof CatalogSchema>;
export type CatalogEntry = z.infer<typeof CatalogEntrySchema>;
export type Progress = z.infer<typeof ProgressSchema>;
export type HistoryRow = z.infer<typeof HistoryRowSchema>;
export type HistoryData = z.infer<typeof HistorySchema>;
export type Spike = z.infer<typeof SpikeSchema>;
export type BuildEvent = z.infer<typeof BuildEventSchema>;
export type TimeRange = { from: number; until: number };
