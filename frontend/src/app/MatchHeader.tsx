import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { getMatch, playSavedReplay } from "../api/client";
import { matchKey } from "../api/resources";
import { clock, dateLabel, modeLabel, number, patchLabel } from "../domain/format";
import type { MatchData } from "../domain/model";
import { useUiStore } from "./store";

function damageQuality(data: MatchData): string {
  if (!data.analysisReady) return "Summary only · Analysis not ready";
  if (!data.events.length && !data.damageSamples.length) return "No damage observations";
  const matched = data.players.filter(
    (player) => Math.floor(player.decoded) === player.expected,
  ).length;
  const observations = data.events.length
    ? `${number(data.events.length)} ${data.events.length === 1 ? "instance" : "instances"}`
    : `${number(data.damageSamples.length)} observations`;
  return `${matched}/${data.players.length} damage totals matched · ${observations}`;
}
export function MatchHeader() {
  const [playing, setPlaying] = useState(false);
  const notify = useUiStore((state) => state.notify);
  const location = useLocation();
  const match = location.pathname.match(/^\/matches\/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html$/),
    id = match?.[1];
  const query = useQuery<MatchData>({
    queryKey: matchKey(id ?? ""),
    queryFn: ({ signal }) => getMatch(id ?? "", signal),
    enabled: false,
  });
  const data = query.data;
  const mode = data ? modeLabel(data.queueId, data.mapId) : null;
  const map = data?.mapId === 12 ? "Howling Abyss" : data?.mapId === 11 ? "Summoner’s Rift" : null;
  return (
    <header className="app-header" data-testid="app-header">
      <Link
        className="app-emblem"
        to="/history.html"
        aria-label={id ? "Back to match history" : "Match history"}
      >
        <img
          src={id ? "/assets/back-arrow.svg" : "/assets/app-icon.svg"}
          width="76"
          height="76"
          alt=""
        />
        {id && <span>HISTORY</span>}
      </Link>
      <div className="app-heading">
        <h1>{id ? "MATCH ANALYSIS" : "MATCH HISTORY"}</h1>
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
              : "Loading match result…"}
          </p>
        )}
      </div>
      {id && (
        <section className="app-match-meta" aria-label="Match information" aria-busy={!data}>
          <time className="app-match-date" dateTime={data?.playedAt ?? undefined}>
            {data
              ? data.playedAt
                ? dateLabel(data.playedAt)
                : "Date unavailable"
              : "Loading match date…"}
          </time>
          <span className="app-match-mode">
            {data ? `${mode}${map && map !== mode ? ` · ${map}` : ""}` : "Loading mode…"}
          </span>
          <small
            className="app-match-quality"
            role="note"
            aria-label="Data quality"
            title="Damage totals compare recorded damage with the final match summary. Counts describe available observations, not an estimated completeness percentage."
          >
            {data ? damageQuality(data) : "Checking recorded observations…"}
          </small>
          <button
            className="app-play-replay"
            type="button"
            disabled={!data || playing}
            title="Open this saved replay in League of Legends"
            onClick={() => {
              if (!id || playing) return;
              setPlaying(true);
              void playSavedReplay(id)
                .then((result) => notify(result.message))
                .catch((error: unknown) =>
                  notify(
                    error instanceof Error ? error.message : "The replay could not be opened.",
                  ),
                )
                .finally(() => setPlaying(false));
            }}
          >
            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
              <path d="M3 1.5 10 6 3 10.5Z" fill="currentColor" />
            </svg>
            {playing ? "Opening…" : "Play replay"}
          </button>
        </section>
      )}
    </header>
  );
}
