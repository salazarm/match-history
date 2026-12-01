import { z } from "zod";
import {
  AdvancedStatsSchema,
  CatalogSchema,
  HistorySchema,
  MatchDataSchema,
  PositionsSchema,
} from "../domain/model";

async function request<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...options });
  const payload: unknown = await response.json();
  if (!response.ok) {
    const error = z.object({ error: z.string() }).safeParse(payload);
    throw new Error(error.success ? error.data.error : `Request failed (${response.status})`);
  }
  return schema.parse(payload);
}
export const getHistory = (signal?: AbortSignal) =>
  request("/cache/index.json", HistorySchema, { signal });
export const getMatch = (matchId: string, signal?: AbortSignal) =>
  request(`/api/matches/${encodeURIComponent(matchId)}`, MatchDataSchema, { signal });
export const getCatalog = (signal?: AbortSignal) =>
  request("/assets/match-catalog.json", CatalogSchema, { signal });
export const getAdvancedStats = (matchId: string, signal?: AbortSignal) =>
  request(`/api/matches/${encodeURIComponent(matchId)}/stats`, AdvancedStatsSchema, {
    method: "POST",
    signal,
  });
export const requestPositions = (matchId: string, signal?: AbortSignal) =>
  request(`/api/matches/${encodeURIComponent(matchId)}/positions`, PositionsSchema, {
    method: "POST",
    signal,
  });
export const requestAnalysis = (matchId: string) =>
  request(`/api/matches/${encodeURIComponent(matchId)}/analyze`, z.looseObject({}), {
    method: "POST",
  });
export const playSavedReplay = (matchId: string) =>
  request(
    `/api/matches/${encodeURIComponent(matchId)}/play`,
    z.object({ status: z.literal("launch_requested"), message: z.string() }),
    { method: "POST" },
  );
export const syncHistory = () =>
  request(
    "/api/sync",
    z.looseObject({
      status: z.string().optional(),
      addedIds: z.array(z.string()).optional(),
      changedIds: z.array(z.string()).optional(),
    }),
    { method: "POST" },
  );
export function reportError(error: unknown, phase: string) {
  const message = error instanceof Error ? error.message : String(error);
  void fetch("/api/diagnostics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      kind: "react-error",
      phase,
      message,
      stack: error instanceof Error ? error.stack : undefined,
    }),
  }).catch(() => {});
}
export async function streamEvents<T>(
  path: string,
  schema: z.ZodType<T>,
  onEvent: (value: T) => void,
  signal: AbortSignal,
): Promise<void> {
  while (!signal.aborted) {
    try {
      const response = await fetch(path, { cache: "no-store", signal });
      if (!response.ok || !response.body)
        throw new Error(`Update stream unavailable (${response.status})`);
      const reader = response.body.getReader(),
        decoder = new TextDecoder();
      let pending = "";
      try {
        while (!signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;
          pending += decoder.decode(value, { stream: true });
          let end = pending.indexOf("\n\n");
          while (end >= 0) {
            const packet = pending.slice(0, end);
            pending = pending.slice(end + 2);
            for (const line of packet.split("\n"))
              if (line.startsWith("data: ")) {
                const parsed: unknown = JSON.parse(line.slice(6));
                onEvent(schema.parse(parsed));
              }
            end = pending.indexOf("\n\n");
          }
        }
      } finally {
        await reader.cancel();
      }
    } catch (error) {
      if (signal.aborted) return;
      reportError(error, "live-updates");
    }
    if (!signal.aborted)
      await new Promise<void>((resolve) => {
        const timer = setTimeout(finish, 3000);
        function finish() {
          clearTimeout(timer);
          signal.removeEventListener("abort", finish);
          resolve();
        }
        signal.addEventListener("abort", finish, { once: true });
      });
  }
}
