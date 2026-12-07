import { Effect, Semaphore } from "effect";
import type { Catalog, MatchData } from "../domain/model";

const images = new Map<string, { image: HTMLImageElement; bytes: number }>();
const pending = new Map<string, Promise<void>>();
const permits = Semaphore.makeUnsafe(6);
const budget = 64 * 1024 * 1024;
let totalBytes = 0;
function preload(source: string): Promise<void> {
  const cached = images.get(source);
  if (cached) {
    images.delete(source);
    images.set(source, cached);
    return Promise.resolve();
  }
  const existing = pending.get(source);
  if (existing) return existing;
  const load = Effect.tryPromise(async () => {
    const image = new Image();
    image.src = source;
    await image.decode();
    return image;
  }).pipe(
    Effect.tap((image) =>
      Effect.sync(() => {
        const bytes = image.naturalWidth * image.naturalHeight * 4;
        images.set(source, { image, bytes });
        totalBytes += bytes;
        while (totalBytes > budget && images.size > 1) {
          const key = images.keys().next().value;
          if (!key) break;
          const value = images.get(key);
          if (value) totalBytes -= value.bytes;
          images.delete(key);
        }
      }),
    ),
    Effect.ignore,
    permits.withPermits(1),
    Effect.ensuring(
      Effect.sync(() => {
        pending.delete(source);
      }),
    ),
  );
  const promise = Effect.runPromise(load);
  pending.set(source, promise);
  return promise;
}
export function warmMatch(data: MatchData, catalog?: Catalog) {
  const sources = new Set(
    data.players.map((player) => `/assets/champions/${encodeURIComponent(player.champion)}.png`),
  );
  const details = data.advancedStats?.details ?? data.matchDetails;
  for (const player of details?.players ?? [])
    for (const kind of ["items", "spells", "augments"] as const)
      for (const id of player[kind]) {
        const icon = catalog?.[kind][String(id)]?.icon;
        if (icon) sources.add(icon.startsWith("/") ? icon : `/${icon}`);
      }
  return Effect.forEach(
    [...sources].slice(0, 128),
    (source) => Effect.promise(() => preload(source)),
    {
      concurrency: "unbounded",
      discard: true,
    },
  );
}
