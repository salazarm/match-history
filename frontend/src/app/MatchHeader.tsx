import { useQuery } from "@tanstack/react-query";
import { Effect } from "effect";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { matchQuery, summonerQuery } from "../api/queries";
import { launchReplay } from "../api/workflows";
import { clock, dateLabel, modeLabel, patchLabel } from "../domain/format";
import { useUiStore } from "./store";

export function MatchHeader() {
  const [playing, setPlaying] = useState(false);
  const notify = useUiStore((state) => state.notify);
  const location = useLocation();
  const match = location.pathname.match(/^\/matches\/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html$/),
    id = match?.[1];
  const settingsPage = location.pathname === "/settings.html";
  const showBack = Boolean(id) || settingsPage;
  const query = useQuery({
    ...matchQuery(id ?? ""),
    enabled: false,
  });
  const data = query.data;
  const summoner = useQuery(summonerQuery).data?.name;
  const incomplete = data?.players.find((p) => p.incompleteDamage);
  const analysisNotice =
    data &&
    (incomplete
      ? `${incomplete.champion} · ${incomplete.expected - Math.trunc(incomplete.decoded)} damage missing from replay hits`
      : !data.analysisReady
        ? "Summary only · Analysis not ready"
        : !data.events.length && !data.damageSamples.length
          ? "No damage observations"
          : null);
  const mode = data ? modeLabel(data.queueId, data.mapId) : null;
  const map = data?.mapId === 12 ? "Howling Abyss" : data?.mapId === 11 ? "Summoner’s Rift" : null;
  return (
    <header className="app-header" data-testid="app-header">
      <Link
        className="app-emblem"
        to="/history.html"
        aria-label={showBack ? "Back to match history" : "Match history"}
      >
        <img
          src={showBack ? "/assets/back-arrow.svg" : "/assets/app-icon.svg"}
          width="76"
          height="76"
          alt=""
        />
        {showBack && <span>HISTORY</span>}
      </Link>
      <div className="app-heading">
        <h1>{settingsPage ? "Settings" : id ? "MATCH ANALYSIS" : "MATCH HISTORY"}</h1>
        {id && (
          <p
            className={
              data?.result === "victory"
                ? "outcome-victory"
                : data?.result === "defeat"
                  ? "outcome-defeat"
                  : "app-header-pending"
            }
          >
            {data
              ? `${data.result?.toUpperCase() ?? "MATCH"} · ${clock(data.duration)} · ${patchLabel(data.version)}`
              : query.error
                ? "Match unavailable"
                : "Opening match details…"}
          </p>
        )}
      </div>
      {!id && summoner && <span className="app-summoner app-summoner-history">{summoner}</span>}
      {id && (
        <section
          className="app-match-meta"
          aria-label="Match information"
          aria-busy={query.isPending}
        >
          {summoner && <span className="app-summoner">{summoner}</span>}
          <time className="app-match-date" dateTime={data?.playedAt ?? undefined}>
            {data ? (data.playedAt ? dateLabel(data.playedAt) : "Date unavailable") : null}
          </time>
          <span className="app-match-mode">
            {data ? `${mode}${map && map !== mode ? ` · ${map}` : ""}` : null}
          </span>
          {analysisNotice && (
            <small className="app-header-pending" role="note" aria-label="Data quality">
              {analysisNotice}
            </small>
          )}
          <button
            className="app-play-replay"
            type="button"
            disabled={!data || playing}
            title="Open this saved replay in League of Legends"
            onClick={() => {
              if (!id || playing) return;
              setPlaying(true);
              Effect.runFork(
                launchReplay(id).pipe(
                  Effect.tap((message) => Effect.sync(() => notify(message))),
                  Effect.catch((error) => Effect.sync(() => notify(error.message))),
                  Effect.ensuring(Effect.sync(() => setPlaying(false))),
                ),
              );
            }}
          >
            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
              <path d="M3 1.5 10 6 3 10.5Z" fill="currentColor" />
            </svg>
            {playing ? "Opening…" : "Play replay"}
          </button>
        </section>
      )}
      {window.matchHistorySettings && !window.matchHistoryTitleBar && (
        <Link className="settings-link" to="/settings.html">
          Settings
        </Link>
      )}
    </header>
  );
}
