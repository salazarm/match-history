import { Portrait } from "../../components/Portrait";
import { clock, number, playerColor } from "../../domain/format";
import type { MatchData } from "../../domain/model";
import { Actions } from "../actions/Actions";
import "./spikes.css";

export function Spikes({
  data,
  onInspect,
}: {
  data: MatchData;
  onInspect?: (id: number, from: number, until: number) => void;
}) {
  const timelines = useUiStore((state) => state.spikeTimelines);
  const setTimeline = useUiStore((state) => state.setSpikeTimeline);
  const spikes = [...(data.spikes || [])].sort(
    (a, b) => a.start - b.start || a.end - b.end || a.participantId - b.participantId,
  );
  return (
    <section className="spikes">
      {spikes.length > 0 && (
        <fieldset
          className="actions-switch spike-timeline-switch"
          aria-label="Timelines for all spikes"
        >
          <label>
            <input
              type="checkbox"
              checked={timelines.casts}
              onChange={(event) => setTimeline("casts", event.currentTarget.checked)}
            />
            Casts
          </label>
          <label>
            <input
              type="checkbox"
              checked={timelines.hits}
              onChange={(event) => setTimeline("hits", event.currentTarget.checked)}
            />
            Hits
          </label>
        </fieldset>
      )}
      {!spikes.length && <p>No damage spikes were identified in this match.</p>}
      {spikes.map((spike) => {
        const player = data.players.find((p) => p.id === spike.participantId);
        if (!player) return null;
        const outcomes = data.eliminations.filter(
            (event) =>
              event.time >= spike.start &&
              event.time <= spike.end &&
              (event.killer === player.id || event.assists?.includes(player.id)),
          ),
          kills = outcomes.filter((event) => event.killer === player.id).length,
          assists = outcomes.length - kills;
        return (
          <article
            className="spike-card"
            key={`${spike.participantId}-${spike.start}-${spike.end}`}
          >
            <header>
              <Portrait alt="" champion={player.champion} size={40} />
              <div>
                <h3 style={{ color: playerColor(player) }}>
                  {player.champion} <small>{player.summoner.split("#")[0]}</small>
                </h3>
                <span>
                  {clock(spike.start)}–{clock(spike.end)}
                </span>
              </div>
              <strong>{number(spike.damage)} damage</strong>
              {onInspect && (
                <button type="button" onClick={() => onInspect(player.id, spike.start, spike.end)}>
                  Inspect interval
                </button>
              )}
            </header>
            <div className="spike-context">
              <span>{number(spike.dps)} DPS</span>
              <span>
                {spike.ratio ? `${spike.ratio.toFixed(1)}× baseline` : "No damage in baseline"}
              </span>
              <span>
                {spike.progression?.level
                  ? `Level ${spike.progression.level}`
                  : "Level unavailable"}
              </span>
              <strong>
                {kills} kills ·{" "}
                {data.eliminations.every((e) => Array.isArray(e.assists)) ? assists : "—"} assists
              </strong>
            </div>
            {spike.recentPurchases?.length ? (
              <p className="feature-muted">
                Recent purchases:{" "}
                {spike.recentPurchases
                  .map(
                    (p) => `${data.itemNames?.[String(p.itemId)] || p.itemId} (${clock(p.time)})`,
                  )
                  .join(", ")}
              </p>
            ) : null}
            {(timelines.casts || timelines.hits) && (
              <Actions
                data={data}
                range={{ from: spike.start, until: spike.end }}
                participantIds={[player.id]}
                compact
                opponentsOnly
                compactTimelines={timelines}
              />
            )}
            {outcomes.length > 0 && (
              <div className="spike-outcomes">
                {outcomes.map((event) => {
                  const victim = data.players.find((p) => p.id === event.victim);
                  return (
                    <span key={`${event.time}-${event.victim}-${event.killer}`}>
                      <time>{clock(event.time)}</time>{" "}
                      {event.killer === player.id ? "Kill" : "Assist"} →{" "}
                      {victim?.champion || "Unknown"} · {victim?.summoner.split("#")[0]}
                    </span>
                  );
                })}
              </div>
            )}
          </article>
        );
      })}
    </section>
  );
}

import { useUiStore } from "../../app/store";
