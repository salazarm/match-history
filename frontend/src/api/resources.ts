import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Effect } from "effect";
import { useEffect, useState } from "react";
import { useUiStore } from "../app/store";
import { type AdvancedStats, ImportEventSchema, MatchEventSchema } from "../domain/model";
import { streamEvents } from "./client";
import {
  catalogQuery,
  historyQuery,
  invalidateHistory,
  invalidateMatch,
  matchQuery,
  statsQuery,
} from "./queries";

export const useCatalog = () => useQuery(catalogQuery);
export const useHistory = () => useQuery(historyQuery);
export function useMatch(matchId: string) {
  const client = useQueryClient();
  const [observed, setObserved] = useState<{ id: string; revision: string } | null>(null);
  const query = useQuery(matchQuery(matchId));
  useEffect(() => {
    const controller = new AbortController();
    void streamEvents(
      `/api/matches/${encodeURIComponent(matchId)}/events`,
      MatchEventSchema,
      (event) => {
        useUiStore.getState().setProgress(matchId, event.progress ?? null);
        setObserved((previous) =>
          previous?.id === matchId && previous.revision === event.revision
            ? previous
            : { id: matchId, revision: event.revision },
        );
      },
      controller.signal,
    );
    return () => controller.abort();
  }, [matchId]);
  const revision = query.data?.revision;
  useEffect(() => {
    if (!revision || observed?.id !== matchId || observed.revision === revision) return;
    const controller = new AbortController();
    Effect.runFork(
      invalidateMatch(client, matchId, "active").pipe(
        Effect.tap(() =>
          Effect.sync(() => {
            const updated = client.getQueryData(matchQuery(matchId).queryKey);
            if (updated && updated.revision !== revision)
              useUiStore.getState().notify("Analysis updated · You’re viewing the latest results");
          }),
        ),
        Effect.ignore,
      ),
      { signal: controller.signal },
    );
    return () => controller.abort();
  }, [client, matchId, observed, revision]);
  return query;
}
export function useMatchStats(matchId: string, initial?: AdvancedStats, revision?: string) {
  const query = useQuery({
    ...statsQuery(matchId, revision),
    enabled: false,
    initialData: initial,
  });
  return {
    data: query.data,
    error: query.error,
    isLoading: query.isFetching,
    load: () => {
      void query.refetch();
    },
  };
}
export function useImportEvents() {
  const client = useQueryClient();
  useEffect(() => {
    const controller = new AbortController();
    let revision: string | null | undefined;
    void streamEvents(
      "/api/import-events",
      ImportEventSchema,
      (event) => {
        const queuedDownloads = Object.values(event.matches).filter(
          ({ status }) => status === "queued" || status === "waiting",
        ).length;
        useUiStore.setState({ replayAllowance: event.replayAllowance, queuedDownloads });
        for (const [id, progress] of Object.entries(event.matches)) {
          const previous = useUiStore.getState().progress[id];
          useUiStore.getState().setProgress(id, progress);
          if (progress.status === "ready" && previous?.status !== "ready")
            Effect.runFork(invalidateMatch(client, id, "none").pipe(Effect.ignore));
        }
        if (revision !== event.indexRevision) {
          revision = event.indexRevision;
          Effect.runFork(invalidateHistory(client).pipe(Effect.ignore));
        }
      },
      controller.signal,
    );
    return () => controller.abort();
  }, [client]);
}
