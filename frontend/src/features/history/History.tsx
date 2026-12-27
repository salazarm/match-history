import { useQueryClient } from "@tanstack/react-query";
import { Effect, Semaphore } from "effect";
import {
  lazy,
  memo,
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import { useShallow } from "zustand/react/shallow";
import { warmMatch } from "../../api/assets";
import { matchQuery } from "../../api/queries";
import { useCatalog, useHistory } from "../../api/resources";
import { refreshHistory } from "../../api/workflows";
import { useUiStore } from "../../app/store";
import { AnalyzeButton } from "../../components/AnalyzeButton";
import { Portrait } from "../../components/Portrait";
import { ProgressIndicator } from "../../components/ProgressIndicator";
import { clock, dateLabel, modeLabel, number, patchLabel } from "../../domain/format";
import type { HistoryRow } from "../../domain/model";
import "./history.css";

const PostgameReview =
  import.meta.env.MODE === "research"
    ? lazy(() => import("../lab/DecoderLab").then((m) => ({ default: m.PostgameReview })))
    : null;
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
function HistoryAnalysis({ row }: { row: HistoryRow }) {
  const progress = useUiStore((state) => state.progress[row.matchId]);
  if (row.damageInstancesReady || progress?.status === "ready")
    return <small>Analysis ready</small>;
  if (
    progress &&
    ["queued", "waiting", "downloading", "analyzing", "unavailable", "failed"].includes(
      progress.status,
    )
  ) {
    return (
      <>
        <ProgressIndicator matchId={row.matchId} compact />
        {progress.status === "failed" && <AnalyzeButton matchId={row.matchId} />}
      </>
    );
  }
  return (
    <>
      <AnalyzeButton matchId={row.matchId} />
      <small>{row.graphReady ? "Timeline available" : "Summary available"}</small>
    </>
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
    <article data-testid="history-row" className={`history-row history-${result.toLowerCase()}`}>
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
        <HistoryAnalysis row={row} />
      </div>
    </article>
  );
});

export function History() {
  const queued = useUiStore((state) => state.queuedDownloads);
  const allowance = useUiStore((state) => state.replayAllowance);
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
  const warmRow = useCallback(
    (id: string) => {
      const query = matchQuery(id);
      Effect.runFork(
        Effect.tryPromise(() => client.prefetchQuery(query)).pipe(
          Effect.flatMap(() => {
            const data = client.getQueryData(query.queryKey);
            return data && catalog.data ? warmMatch(data, catalog.data) : Effect.void;
          }),
          warmPermits.withPermits(1),
          Effect.ignore,
        ),
      );
    },
    [client, catalog.data, warmPermits],
  );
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
      refreshHistory(client).pipe(
        Effect.flatMap(({ added, changed }) => {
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
      {PostgameReview && (
        <Suspense fallback={null}>
          <PostgameReview />
        </Suspense>
      )}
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
          <option value="ready">Graphs available</option>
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
        {queued !== undefined && (
          <span
            className="replay-allowance"
            title="Includes paused downloads across all pages and filters"
          >
            {number(queued)} {queued === 1 ? "download" : "downloads"} queued
          </span>
        )}
        {allowance && (
          <span
            className="replay-allowance"
            title={
              allowance.limited
                ? "League confirmed the daily replay limit."
                : "Based on 50 downloads per UTC day. Downloads outside Match History may reduce this estimate."
            }
          >
            {allowance.limited ? "" : "Est. "}
            {allowance.remaining} replay {allowance.remaining === 1 ? "download" : "downloads"} left
            today
          </span>
        )}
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
