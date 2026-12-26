import { z } from "zod";

const answer = z.union([z.array(z.number()), z.boolean(), z.number(), z.literal("skip"), z.null()]);
const question = z.object({
  key: z.string(),
  match: z.string(),
  champion: z.string(),
  build: z.string(),
  played: z.string(),
  prompt: z.string(),
  kind: z.enum(["number", "grant", "replace", "yesno"]),
  rarity: z.string().nullable().optional(),
  count: z.number().optional(),
  choices: z.array(z.number()).optional(),
  suggested: z.array(z.number()),
  answer,
  dismissed: z.boolean(),
  check: z.string().optional(),
});
export const LabSchema = z.object({
  busy: z.boolean(),
  enabled: z.boolean(),
  failures: z.number(),
  latest: z.string().nullable(),
  predictions: z.record(
    z.string(),
    z.array(
      z.object({
        participantId: z.number(),
        marker: z.number(),
        ids: z.array(z.number()),
        source: z.enum(["confirmed", "inferred"]),
      }),
    ),
  ),
  coverage: z.record(z.string(), z.record(z.string(), z.number())),
  questions: z.array(question),
  items: z
    .array(
      z.object({
        build: z.string(),
        signal: z.string(),
        name: z.string(),
        support: z.number(),
        conflicts: z.number(),
      }),
    )
    .default([]),
  models: z.array(
    z.object({
      build: z.string(),
      signal: z.string(),
      augment: z.number(),
      support: z.number(),
      conflicts: z.number(),
      matches: z.record(z.string(), z.string()),
      against: z.array(z.string()),
    }),
  ),
});
export type Question = z.infer<typeof question>;
export type Answer = z.infer<typeof answer>;
export type LabCommand =
  | { action: "answer"; key: string; value: Answer }
  | { action: "dismiss"; match: string }
  | { action: "enabled"; value: boolean }
  | { action: "scan" };
