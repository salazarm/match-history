import { useQueryClient } from "@tanstack/react-query";
import { Effect, Exit, Semaphore } from "effect";
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { useShallow } from "zustand/react/shallow";
import { warmMatch } from "../../api/assets";
import { getMatch, requestAnalysis, syncHistory } from "../../api/client";
import { matchKey, useCatalog, useHistory } from "../../api/resources";
import { useUiStore } from "../../app/store";
import { Portrait } from "../../components/Portrait";
import { ProgressIndicator } from "../../components/ProgressIndicator";
import { clock, dateLabel, modeLabel, number, patchLabel } from "../../domain/format";
import type { HistoryRow, MatchData } from "../../domain/model";
import "./history.css";

export type HistoryFilters = {
  search: string;
  availability: string;
  outcome: string;
  mode: string;
};
export function filterHistory(rows: HistoryRow[], filters: HistoryFilters) {
  const query = filters.search.trim().toLocaleLowerCase();
  return rows.filter((row) => {
    const self = row.summary.participants.find((p) => p.id === row.summary.selfParticipantId);
    if (
      (filters.availability === "ready" && !row.graphReady) ||
      (filters.availability === "instances" && !row.damageInstancesReady) ||
      (filters.availability === "summary" && row.graphReady)
    )
      return false;
    if (filters.outcome !== "all" && (!self || self.win !== (filters.outcome === "victory")))
      return false;
    if (filters.mode !== "all" && String(row.summary.queueId) !== filters.mode) return false;
    return (
      !query ||
      `${row.matchId} ${row.summary.participants.map((p) => `${p.champion} ${p.summonerName}`).join(" ")}`
        .toLocaleLowerCase()
        .includes(query)
    );
  });
}
function AnalyzeButton({ matchId }: { matchId: string }) {
  const progress = useUiStore((state) => state.progress[matchId]),
    notify = useUiStore((state) => state.notify),
    [pending, setPending] = useState(false);
  const busy =
    pending ||
    (!!progress && ["queued", "downloading", "analyzing", "waiting"].includes(progress.status));
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => {
        setPending(true);
        Effect.runFork(
          requestAnalysis(matchId).pipe(
            Effect.tap(() => Effect.sync(() => notify("Download and analysis queued"))),
            Effect.catch((error) => Effect.sync(() => notify(error.message))),
            Effect.ensuring(Effect.sync(() => setPending(false))),
          ),
        );
      }}
    >
      {busy ? "Processing…" : "Download & analyze"}
    </button>
  );
}
export const IndividualRow = memo(function IndividualRow({
  row,
  onWarm,
}: {
  row: HistoryRow;
  onWarm: (id: string) => void;
}) {
  const self = row.summary.participants.find((p) => p.id === row.summary.selfParticipantId),
    max = Math.max(1, ...row.summary.participants.map((p) => p.championDamage));
  const result = self ? (self.win ? "Victory" : "Defeat") : "Match";
  return (
    <article
      data-testid="history-row"
      className={`history-row history-${result.toLowerCase()}`}
      onPointerEnter={() => onWarm(row.matchId)}
      onFocus={() => onWarm(row.matchId)}
    >
      <div className="history-result">
        <strong>{result}</strong>
        <span>{clock(row.summary.durationSeconds)}</span>
        <small>{dateLabel(row.summary.playedAt)}</small>
        <small>
          {patchLabel(row.build)} · {modeLabel(row.summary.queueId, row.summary.mapId)}
        </small>
      </div>
      <div className="history-teams">
        {[100, 200].map((team) => (
          <div className="history-team" key={team}>
            <div className="history-team-heading">
              <span>{team === 100 ? "Blue" : "Red"} team</span>
              <small>K / D / A · KS</small>
              <small>Damage</small>
            </div>
            {row.summary.participants
              .filter((p) => p.team === team)
              .map((player) => {
                const ks = row.ks?.players.find((p) => p.participantId === player.id)?.ks;
                const ratio = player.championDamage / max;
                return (
                  <div
                    key={player.id}
                    className={`history-player ${self?.id === player.id ? "history-self" : ""}`}
                    title={self?.id === player.id ? `${player.summonerName}, you` : undefined}
                  >
                    <Portrait
                      champion={player.champion}
                      size={28}
                      isSelf={self?.id === player.id}
                      alt={player.champion}
                    />
                    <span
                      className="history-player-name"
                      title={`${player.champion} · ${player.summonerName}`}
                    >
                      {player.summonerName.split("#")[0]}
                    </span>
                    <span className="history-kda">
                      {player.kills}/{player.deaths}/{player.assists ?? "—"}{" "}
                      <small>· KS {ks ?? "—"}</small>
                    </span>
                    <span
                      className="history-damage"
                      title={`${Math.round(ratio * 100)}% of highest damage in this match`}
                    >
                      <span>{number(player.championDamage)}</span>
                      <i
                        style={{
                          width: `${ratio * 100}%`,
                          background:
                            ratio >= 0.999 ? "#ff6666" : ratio >= 0.75 ? "#dfb66f" : "#a09b8c",
                        }}
                      />
                    </span>
                  </div>
                );
              })}
          </div>
        ))}
      </div>
      <div className="history-row-actions">
        <Link
          to={`/matches/${row.matchId}.html`}
          onPointerEnter={() => onWarm(row.matchId)}
          onFocus={() => onWarm(row.matchId)}
        >
          Match details
        </Link>
        {!row.graphReady && <AnalyzeButton matchId={row.matchId} />}
        <small>{row.graphReady ? "Analysis ready" : "Summary available"}</small>
        <ProgressIndicator matchId={row.matchId} compact />
      </div>
    </article>
  );
});

export function History() {
  const query = useHistory(),
    catalog = useCatalog(),
    client = useQueryClient();
  const view = useUiStore(
    useShallow((state) => ({
      search: state.history.search,
      availability: state.history.availability,
      outcome: state.history.outcome,
      mode: state.history.mode,
      page: state.history.page,
      filtersOpen: state.history.filtersOpen,
    })),
  );
  const update = useUiStore((state) => state.updateHistory),
    notify = useUiStore((state) => state.notify),
    [syncing, setSyncing] = useState(false),
    [feedback, setFeedback] = useState("");
  const list = useRef<HTMLDivElement>(null),
    search = useRef<HTMLInputElement>(null),
    scrollFrame = useRef(0),
    warmed = useRef(new Set<string>()),
    [warmPermits] = useState(() => Semaphore.makeUnsafe(2));
  const filtered = useMemo(
    () =>
      filterHistory(query.data?.matches || [], {
        search: view.search,
        availability: view.availability,
        outcome: view.outcome,
        mode: view.mode,
      }),
    [query.data?.matches, view.search, view.availability, view.outcome, view.mode],
  );
  const pageCount = Math.max(1, Math.ceil(filtered.length / 15)),
    page = Math.min(view.page, pageCount - 1),
    rows = useMemo(() => filtered.slice(page * 15, page * 15 + 15), [filtered, page]);
  const warm = useCallback(
    (id: string) =>
      warmPermits.withPermits(1)(
        Effect.uninterruptible(
          Effect.suspend(() => {
            if (warmed.current.has(id)) return Effect.void;
            warmed.current.add(id);
            return Effect.tryPromise(() =>
              client.prefetchQuery({
                queryKey: matchKey(id),
                queryFn: ({ signal }) => getMatch(id, signal),
                staleTime: Infinity,
              }),
            ).pipe(
              Effect.flatMap(() => {
                const data = client.getQueryData<MatchData>(matchKey(id));
                if (data && catalog.data) return warmMatch(data, catalog.data);
                return Effect.sync(() => {
                  warmed.current.delete(id);
                });
              }),
              Effect.onExit((exit) =>
                Effect.sync(() => {
                  if (Exit.isFailure(exit)) warmed.current.delete(id);
                }),
              ),
              Effect.ignore,
            );
          }),
        ),
      ),
    [client, catalog.data, warmPermits],
  );
  const warmRow = useCallback(
    (id: string) => {
      Effect.runFork(warm(id));
    },
    [warm],
  );
  useEffect(() => {
    const controller = new AbortController();
    Effect.runFork(
      Effect.sleep("150 millis").pipe(
        Effect.andThen(
          Effect.forEach(rows, (row) => warm(row.matchId), {
            concurrency: 2,
            discard: true,
          }),
        ),
      ),
      { signal: controller.signal },
    );
    return () => controller.abort();
  }, [rows, warm]);
  const loaded = !!query.data;
  useLayoutEffect(() => {
    if (loaded && list.current) list.current.scrollTop = useUiStore.getState().history.scroll;
  }, [loaded]);
  useEffect(() => {
    const element = list.current;
    return () => {
      cancelAnimationFrame(scrollFrame.current);
      if (element) useUiStore.getState().updateHistory({ scroll: element.scrollTop });
    };
  }, []);
  useEffect(() => {
    function key(event: KeyboardEvent) {
      if (
        event.key !== "/" ||
        event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLTextAreaElement ||
        event.target instanceof HTMLSelectElement
      )
        return;
      event.preventDefault();
      search.current?.focus();
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const select = (change: Partial<HistoryFilters>) => {
    update({ ...change, page: 0, scroll: 0 });
    if (list.current) list.current.scrollTop = 0;
  };
  const changePage = (next: number) => {
    update({ page: next, scroll: 0 });
    if (list.current) list.current.scrollTop = 0;
  };
  function refresh() {
    if (syncing) return;
    setSyncing(true);
    const showFeedback = (message: string) =>
      Effect.sync(() => {
        setFeedback(message);
        notify(message);
      });
    Effect.runFork(
      syncHistory().pipe(
        Effect.flatMap((result) =>
          Effect.tryPromise(() => query.refetch()).pipe(Effect.as(result)),
        ),
        Effect.flatMap((result) => {
          const added = result.addedIds?.length || 0;
          const changed = result.changedIds?.length || 0;
          return showFeedback(
            added || changed
              ? `History updated · ${added} new ${added === 1 ? "game" : "games"} · ${changed} refreshed`
              : "Checked League · no new games or summary changes",
          );
        }),
        Effect.catch((error) => showFeedback(error.message)),
        Effect.ensuring(Effect.sync(() => setSyncing(false))),
      ),
    );
  }
  const modes = [
    ...new Set(
      (query.data?.matches || [])
        .map((row) => row.summary.queueId)
        .filter((id) => id !== undefined && id !== null),
    ),
  ];
  return (
    <section className="history">
      <div className="history-toolbar">
        <input
          ref={search}
          aria-label="Search match history"
          placeholder="Search champion, summoner or match ID"
          value={view.search}
          onChange={(e) => select({ search: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "Escape") select({ search: "" });
          }}
        />
        <select
          aria-label="Analysis availability"
          value={view.availability}
          onChange={(e) => select({ availability: e.target.value })}
        >
          <option value="all">All games</option>
          <option value="ready">Analysis ready</option>
          <option value="instances">Damage instances ready</option>
          <option value="summary">Not analyzed</option>
        </select>
        <button
          type="button"
          aria-expanded={view.filtersOpen}
          onClick={() => update({ filtersOpen: !view.filtersOpen })}
        >
          Filters{view.outcome !== "all" || view.mode !== "all" ? " •" : ""}
        </button>
        <span className="history-count">{number(filtered.length)} games</span>
        <button type="button" disabled={syncing} onClick={() => void refresh()}>
          {syncing ? "Checking…" : "Refresh"}
        </button>
        <nav aria-label="Match history pages">
          <button
            type="button"
            aria-label="Previous page"
            disabled={page === 0}
            onClick={() => changePage(page - 1)}
          >
            ‹
          </button>
          <span>
            {page + 1} / {pageCount}
          </span>
          <button
            type="button"
            aria-label="Next page"
            disabled={page >= pageCount - 1}
            onClick={() => changePage(page + 1)}
          >
            ›
          </button>
        </nav>
      </div>
      {view.filtersOpen && (
        <div className="history-filters">
          <label>
            Result{" "}
            <select value={view.outcome} onChange={(e) => select({ outcome: e.target.value })}>
              <option value="all">All results</option>
              <option value="victory">Victory</option>
              <option value="defeat">Defeat</option>
            </select>
          </label>
          <label>
            Mode{" "}
            <select value={view.mode} onChange={(e) => select({ mode: e.target.value })}>
              <option value="all">All modes</option>
              {modes.map((id) => (
                <option key={id} value={id}>
                  {modeLabel(id)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => select({ outcome: "all", mode: "all", availability: "all", search: "" })}
          >
            Clear filters
          </button>
        </div>
      )}
      {feedback && (
        <p className="history-feedback" role="status">
          {feedback}
        </p>
      )}
      {query.error && (
        <p role="alert">
          {query.error.message}{" "}
          <button type="button" onClick={() => void query.refetch()}>
            Try again
          </button>
        </p>
      )}
      <div
        className="history-list"
        ref={list}
        onScroll={() => {
          cancelAnimationFrame(scrollFrame.current);
          scrollFrame.current = requestAnimationFrame(() => {
            if (list.current) update({ scroll: list.current.scrollTop });
          });
        }}
      >
        {query.isPending ? (
          <p role="status">Loading match history…</p>
        ) : !rows.length ? (
          <p className="history-empty">
            {query.data?.matches.length
              ? "No games match these filters."
              : "No games saved yet. Refresh after a match to check League."}
          </p>
        ) : (
          rows.map((row) => <IndividualRow key={row.matchId} row={row} onWarm={warmRow} />)
        )}
      </div>
    </section>
  );
}
