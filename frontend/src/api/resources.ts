import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Effect } from "effect";
import { useEffect, useState } from "react";
import { useUiStore } from "../app/store";
import {
  type AdvancedStats,
  ImportEventSchema,
  type MatchData,
  MatchEventSchema,
} from "../domain/model";
import { getAdvancedStats, getCatalog, getHistory, getMatch, streamEvents } from "./client";

export const matchKey = (id: string) => ["match", id];
export function useCatalog() {
  return useQuery({
    queryKey: ["catalog"],
    queryFn: ({ signal }) => getCatalog(signal),
    staleTime: Infinity,
  });
}
export function useHistory() {
  return useQuery({
    queryKey: ["history"],
    queryFn: ({ signal }) => getHistory(signal),
    staleTime: Infinity,
  });
}
export function useMatch(matchId: string) {
  const client = useQueryClient();
  const [observed, setObserved] = useState<{ id: string; revision: string } | null>(null);
  const query = useQuery({
    queryKey: matchKey(matchId),
    queryFn: ({ signal }) => getMatch(matchId, signal),
    staleTime: Infinity,
  });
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
      Effect.tryPromise(() => client.invalidateQueries({ queryKey: matchKey(matchId) })).pipe(
        Effect.tap(() =>
          Effect.sync(() => {
            const updated = client.getQueryData<MatchData>(matchKey(matchId));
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
    queryKey: ["stats", matchId, revision ?? "unversioned"],
    queryFn: ({ signal }) => getAdvancedStats(matchId, signal),
    enabled: false,
    initialData: initial,
    staleTime: Infinity,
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
        for (const [id, progress] of Object.entries(event.matches)) {
          const previous = useUiStore.getState().progress[id];
          useUiStore.getState().setProgress(id, progress);
          if (progress.status === "ready" && previous?.status !== "ready")
            void client.invalidateQueries({ queryKey: matchKey(id), refetchType: "none" });
        }
        if (revision !== event.indexRevision) {
          revision = event.indexRevision;
          void client.invalidateQueries({ queryKey: ["history"] });
        }
      },
      controller.signal,
    );
    return () => controller.abort();
  }, [client]);
}
