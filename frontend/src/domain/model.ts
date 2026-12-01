import { z } from "zod";

const finite = z.number().finite();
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
const MetricSchema = z.object({
  label: z.string(),
  value: finite.nullable(),
  unit: z.string(),
  scope: z.string().optional(),
  kind: z.string().optional(),
  lastObservedAt: finite.nullable().optional(),
  variableIndex: z.number().optional(),
  decimals: z.number().nullable().optional(),
  observationScope: z.string().optional(),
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
    ]),
  ),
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
  augmentTrackers: TrackersSchema.nullable().optional(),
  itemTrackers: ItemTrackersSchema.nullable().optional(),
  augmentDamage: z
    .object({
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
export const ImportEventSchema = z.object({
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
