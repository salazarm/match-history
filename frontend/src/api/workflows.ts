import type { QueryClient } from "@tanstack/react-query";
import { Effect } from "effect";
import { playSavedReplay, requestAnalysis, syncHistory } from "./client";
import { invalidateHistory, invalidateMatch } from "./queries";

export const launchReplay = (id: string) =>
  playSavedReplay(id).pipe(Effect.map((result) => result.message));

export const queueAnalysis = (id: string) =>
  requestAnalysis(id).pipe(
    Effect.map(() => ({
      status: "queued" as const,
      message: "Queued for analysis",
      requestedAt: Date.now() / 1000,
      elapsedSeconds: 0,
    })),
  );

export const refreshHistory = (client: QueryClient) =>
  syncHistory().pipe(
    Effect.tap((result) =>
      Effect.forEach(
        new Set([...(result.addedIds ?? []), ...(result.changedIds ?? [])]),
        (id) => invalidateMatch(client, id, "none"),
        { discard: true },
      ).pipe(Effect.andThen(invalidateHistory(client, true))),
    ),
    Effect.map((result) => ({
      added: result.addedIds?.length ?? 0,
      changed: result.changedIds?.length ?? 0,
    })),
  );
