import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { CatalogSchema, HistorySchema, MatchDataSchema } from "./model";

const minimal = () => ({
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
      summoner: "Anonymous",
      team: "100",
      kills: 0,
      deaths: 0,
      assists: null,
      expected: 0,
      decoded: 0,
    },
  ],
  events: [],
  eliminations: [],
});
function metricValues(value: unknown): number[] {
  if (!value || typeof value !== "object") return [];
  if (Array.isArray(value)) return value.flatMap((child: unknown) => metricValues(child));
  if ("metrics" in value && Array.isArray(value.metrics))
    return value.metrics.flatMap((metric: unknown) =>
      metric && typeof metric === "object" && "value" in metric && typeof metric.value === "number"
        ? [metric.value]
        : [],
    );
  return Object.values(value).flatMap((child: unknown) => metricValues(child));
}
function trackedValues(value: unknown): number[] {
  if (!value || typeof value !== "object") return [];
  return [
    "augmentTrackers" in value ? value.augmentTrackers : null,
    "itemTrackers" in value ? value.itemTrackers : null,
  ].flatMap(metricValues);
}
describe("renderer boundary contracts", () => {
  it("preserves zero and missing values separately in tracked effects", () => {
    const parsed = MatchDataSchema.parse({
      ...minimal(),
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
                  { label: "Damage", value: 0, unit: "damage" },
                  { label: "Healing", value: null, unit: "healing" },
                ],
              },
            ],
          },
        ],
      },
    });
    expect(
      parsed.augmentTrackers?.players[0]?.augments[0]?.metrics.map((metric) => metric.value),
    ).toEqual([0, null]);
  });
  it("accepts environmental eliminations and unspecified numeric formatting", () => {
    const parsed = MatchDataSchema.parse({
      ...minimal(),
      eliminations: [{ time: 30, killer: null, victim: 1 }],
      ks: {
        status: "partial",
        events: [{ time: 30, killer: null, victim: 1, classification: "unknown" }],
        players: [],
      },
      augmentTrackers: {
        status: "partial",
        players: [
          {
            participantId: 1,
            augments: [
              {
                augmentId: 5,
                status: "partial",
                metrics: [{ label: "Damage", value: 5.5, unit: "damage", decimals: null }],
              },
            ],
          },
        ],
      },
    });
    expect(parsed.eliminations[0]?.killer).toBeNull();
    expect(parsed.ks.events[0]?.killer).toBeNull();
    expect(parsed.augmentTrackers?.players[0]?.augments[0]?.metrics[0]?.value).toBe(5.5);
  });
  it("rejects non-finite numbers and wrong match identifiers at the boundary", () => {
    expect(MatchDataSchema.safeParse({ ...minimal(), duration: Infinity }).success).toBe(false);
    expect(MatchDataSchema.safeParse({ ...minimal(), matchId: "../private" }).success).toBe(false);
    expect(
      CatalogSchema.safeParse({ items: {}, spells: {}, augments: {}, runes: {} }).success,
    ).toBe(true);
  });
  const root = process.env.MATCH_HISTORY_CONTRACT_ROOT;
  it.skipIf(!root)("accepts the local history and bundled asset catalog", () => {
    if (!root) return;
    expect(
      HistorySchema.safeParse(JSON.parse(readFileSync(join(root, "history.json"), "utf8"))).success,
    ).toBe(true);
    expect(
      CatalogSchema.safeParse(JSON.parse(readFileSync(join(root, "catalog.json"), "utf8"))).success,
    ).toBe(true);
  });
  it.skipIf(!root)(
    "accepts locally projected match datasets without stripping tracked numeric effects",
    () => {
      if (!root) return;
      const files = readdirSync(root).filter((file) => /^\d+\.json$/.test(file));
      const failures: Record<string, number> = {};
      let passed = 0;
      for (const file of files) {
        const raw: unknown = JSON.parse(readFileSync(join(root, file), "utf8"));
        const parsed = MatchDataSchema.safeParse(raw);
        if (parsed.success) {
          passed++;
          expect(
            trackedValues(parsed.data),
            "Recorded numeric effect values must survive the renderer boundary",
          ).toEqual(trackedValues(raw));
        } else
          for (const issue of parsed.error.issues) {
            const key = `${issue.path.map((part) => (typeof part === "number" ? "*" : String(part))).join(".")}: ${issue.message}`;
            failures[key] = (failures[key] ?? 0) + 1;
          }
      }
      writeFileSync(
        join(root, "validation.json"),
        JSON.stringify({ documents: files.length, passed, failures }, null, 2),
      );
      expect(failures, JSON.stringify({ documents: files.length, passed, failures })).toEqual({});
      expect(files.length).toBeGreaterThan(0);
    },
    30_000,
  );
});
