import { type QueryClient, queryOptions } from "@tanstack/react-query";
import { Effect } from "effect";
import { getAdvancedStats, getCatalog, getHistory, getMatch, getSummoner } from "./client";
import { BackendUnavailable } from "./transport";

const retry = (count: number, error: Error) => count < 1 && error instanceof BackendUnavailable;
export const matchKey = (id: string) => ["match", id] as const;
const statsKey = (id: string) => ["stats", id] as const;
export const summonerQuery = queryOptions({
  queryKey: ["summoner"],
  queryFn: ({ signal }) => getSummoner(signal),
  refetchInterval: 15_000,
  retry,
});

export const historyQuery = queryOptions({
  queryKey: ["history"],
  queryFn: ({ signal }) => getHistory(signal),
  staleTime: Infinity,
  retry,
});

export const catalogQuery = queryOptions({
  queryKey: ["catalog"],
  queryFn: ({ signal }) => getCatalog(signal),
  staleTime: Infinity,
  retry,
});

export const matchQuery = (id: string) =>
  queryOptions({
    queryKey: matchKey(id),
    queryFn: ({ signal }) => getMatch(id, signal),
    gcTime: 2 * 60 * 1000,
    staleTime: Infinity,
    retry,
  });

export const statsQuery = (id: string, revision?: string) =>
  queryOptions({
    queryKey: [...statsKey(id), revision ?? "unversioned"],
    queryFn: ({ signal }) => getAdvancedStats(id, signal),
    staleTime: Infinity,
    retry,
  });

export const invalidateHistory = (client: QueryClient, throwOnError = false) =>
  Effect.tryPromise({
    try: () => client.invalidateQueries({ queryKey: historyQuery.queryKey }, { throwOnError }),
    catch: (cause) =>
      cause instanceof Error ? cause : new Error("History could not be refreshed"),
  });

export const invalidateMatch = (client: QueryClient, id: string, refetchType: "active" | "none") =>
  Effect.tryPromise(() =>
    Promise.all([
      client.invalidateQueries({ queryKey: matchKey(id), refetchType }),
      client.invalidateQueries({ queryKey: statsKey(id), refetchType: "none" }),
    ]),
  ).pipe(Effect.asVoid);
