import type { Catalog, MatchData } from "../domain/model";

const images = new Map<string, { image: HTMLImageElement; bytes: number }>();
const pending = new Map<string, Promise<void>>();
const jobs: Array<() => Promise<void>> = [];
let active = 0,
  totalBytes = 0;
const budget = 64 * 1024 * 1024;
function drain() {
  while (active < 6 && jobs.length) {
    const job = jobs.shift();
    if (!job) break;
    active++;
    void job().finally(() => {
      active--;
      drain();
    });
  }
}
function preload(source: string): Promise<void> {
  const cached = images.get(source);
  if (cached) {
    images.delete(source);
    images.set(source, cached);
    return Promise.resolve();
  }
  const existing = pending.get(source);
  if (existing) return existing;
  const promise = new Promise<void>((resolve) => {
    jobs.push(async () => {
      try {
        const image = new Image();
        image.src = source;
        await image.decode();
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
      } catch {
        /* A failed speculative load must not prevent navigation or retry. */
      } finally {
        pending.delete(source);
        resolve();
      }
    });
    drain();
  });
  pending.set(source, promise);
  return promise;
}
export async function warmMatch(data: MatchData, catalog?: Catalog): Promise<void> {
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
  await Promise.all([...sources].slice(0, 128).map(preload));
}
