import { Effect, Schedule } from "effect";
import { z } from "zod";
import {
  AdvancedStatsSchema,
  CatalogSchema,
  HistorySchema,
  MatchDataSchema,
  PositionsSchema,
} from "../domain/model";

const ErrorResponse = z.object({ error: z.string() });

function request<T>(path: string, schema: z.ZodType<T>, options: RequestInit = {}) {
  return Effect.gen(function* () {
    const { response, payload } = yield* Effect.tryPromise({
      try: async (interruption) => {
        const response = await fetch(path, { cache: "no-store", ...options, signal: interruption });
        const payload: unknown = await response.json();
        return { response, payload };
      },
      catch: (error) => (error instanceof Error ? error : new Error(String(error))),
    });
    if (!response.ok) {
      const error = ErrorResponse.safeParse(payload);
      return yield* Effect.fail(
        new Error(error.success ? error.data.error : `Request failed (${response.status})`),
      );
    }
    const result = schema.safeParse(payload);
    return result.success ? result.data : yield* Effect.fail(result.error);
  });
}
export const getHistory = (signal?: AbortSignal) =>
  Effect.runPromise(request("/cache/index.json", HistorySchema), { signal });
export const getMatch = (matchId: string, signal?: AbortSignal) =>
  Effect.runPromise(request(`/api/matches/${encodeURIComponent(matchId)}`, MatchDataSchema), {
    signal,
  });
export const getCatalog = (signal?: AbortSignal) =>
  Effect.runPromise(request("/assets/match-catalog.json", CatalogSchema, { cache: "default" }), {
    signal,
  });
export const getAdvancedStats = (matchId: string, signal?: AbortSignal) =>
  Effect.runPromise(
    request(`/api/matches/${encodeURIComponent(matchId)}/stats`, AdvancedStatsSchema, {
      method: "POST",
    }),
    { signal },
  );
export const requestPositions = (matchId: string) =>
  request(`/api/matches/${encodeURIComponent(matchId)}/positions`, PositionsSchema, {
    method: "POST",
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
  Effect.runFork(
    Effect.tryPromise((signal) =>
      fetch("/api/diagnostics", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: "react-error",
          phase,
          message,
          stack: error instanceof Error ? error.stack : undefined,
        }),
        signal,
      }),
    ).pipe(Effect.ignore),
  );
}
function readEvents<T>(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  schema: z.ZodType<T>,
  onEvent: (value: T) => void,
) {
  return Effect.tryPromise({
    try: async (interruption) => {
      const decoder = new TextDecoder();
      let pending = "";
      while (!interruption.aborted) {
        const { value, done } = await reader.read();
        if (done || interruption.aborted) break;
        pending += decoder.decode(value, { stream: true });
        let end = pending.indexOf("\n\n");
        while (end >= 0 && !interruption.aborted) {
          const packet = pending.slice(0, end);
          pending = pending.slice(end + 2);
          for (const line of packet.split("\n")) {
            if (line.startsWith("data: ") && !interruption.aborted) {
              const parsed: unknown = JSON.parse(line.slice(6));
              onEvent(schema.parse(parsed));
            }
          }
          end = pending.indexOf("\n\n");
        }
      }
    },
    catch: (error) => error,
  });
}

export async function streamEvents<T>(
  path: string,
  schema: z.ZodType<T>,
  onEvent: (value: T) => void,
  signal: AbortSignal,
): Promise<void> {
  const listen = Effect.gen(function* () {
    const response = yield* Effect.tryPromise({
      try: (interruption) => fetch(path, { cache: "no-store", signal: interruption }),
      catch: (error) => error,
    });
    if (!response.ok || !response.body) {
      return yield* Effect.fail(new Error(`Update stream unavailable (${response.status})`));
    }
    const body = response.body;
    yield* Effect.acquireUseRelease(
      Effect.try({ try: () => body.getReader(), catch: (error) => error }),
      (reader) => readEvents(reader, schema, onEvent),
      (reader) =>
        Effect.tryPromise(() => reader.cancel()).pipe(
          Effect.ignore,
          Effect.andThen(Effect.sync(() => reader.releaseLock())),
        ),
    );
  }).pipe(
    Effect.catch((error) =>
      Effect.sync(() => {
        if (!signal.aborted) reportError(error, "live-updates");
      }),
    ),
    Effect.repeat(Schedule.spaced("3 seconds")),
  );

  await Effect.runPromiseExit(listen, { signal });
}
