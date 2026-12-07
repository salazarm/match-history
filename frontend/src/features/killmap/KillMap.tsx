import { Effect } from "effect";
import { useEffect, useState } from "react";
import { requestPositions } from "../../api/client";
import { EliminationTimeline } from "../../components/EliminationTimeline";
import { Portrait } from "../../components/Portrait";
import { TimeWindow } from "../../components/TimeWindow";
import { clock } from "../../domain/format";
import type { Elimination, MatchData, TimeRange } from "../../domain/model";
import "./killmap.css";

export function project(
  position: { x: number; y: number } | null | undefined,
  mapId: number | null | undefined,
) {
  if (!position || mapId !== 12) return null;
  const x = (position.x + 28.43) / 12877.526;
  const y = 1 - (position.y + 19.028) / 12877.525;
  return Number.isFinite(x) && Number.isFinite(y) && x >= 0 && x <= 1 && y >= 0 && y <= 1
    ? { x: x * 100, y: y * 100 }
    : null;
}
export function KillMap({ data }: { data: MatchData }) {
  const [range, setRange] = useState<TimeRange>({ from: 0, until: data.duration }),
    [player, setPlayer] = useState("all"),
    [selected, setSelected] = useState<Elimination | null>(null);
  const [extra, setExtra] = useState<Elimination[] | null>(null),
    [error, setError] = useState(""),
    [retry, setRetry] = useState(0),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (data.positionSource && retry === 0) return;
    const controller = new AbortController();
    setBusy(true);
    setError("");
    Effect.runFork(
      requestPositions(data.matchId).pipe(
        Effect.tap((result) => Effect.sync(() => setExtra(result.events))),
        Effect.catch((error) => Effect.sync(() => setError(error.message))),
        Effect.ensuring(
          Effect.sync(() => {
            if (!controller.signal.aborted) setBusy(false);
          }),
        ),
      ),
      { signal: controller.signal },
    );
    return () => controller.abort();
  }, [data.matchId, data.positionSource, retry]);
  const events = extra || data.eliminations,
    located = events.flatMap((event) => {
      const point = project(event.position, data.mapId);
      return point ? [{ event, point }] : [];
    });
  const visible = located.filter(
    ({ event }) =>
      event.time >= range.from &&
      event.time <= range.until &&
      (player === "all" || event.killer === Number(player) || event.victim === Number(player)),
  );
  const name = (id: number | null) => {
    const p = data.players.find((p) => p.id === id);
    return p ? `${p.champion} · ${p.summoner.split("#")[0]}` : "Environment";
  };
  return (
    <section className="killmap">
      <h2>Kill Map</h2>
      <p className="killmap-intro">
        Howling Abyss · Each marker is an elimination at the victim’s recorded location. Hover or
        select a marker for details.
      </p>
      <div className="killmap-controls">
        <span>
          {clock(range.from)}–{clock(range.until)}
        </span>
        <select
          aria-label="Player"
          value={player}
          onChange={(e) => {
            setPlayer(e.target.value);
            setSelected(null);
          }}
        >
          <option value="all">All players</option>
          {data.players.map((p) => (
            <option key={p.id} value={p.id}>
              {name(p.id)}
            </option>
          ))}
        </select>
        <select
          aria-label="Window length"
          value=""
          onChange={(e) => {
            const width = Number(e.target.value) || data.duration;
            setRange({ from: Math.max(0, range.until - width), until: range.until });
          }}
        >
          <option value="" disabled>
            Window length
          </option>
          <option value="0">Whole match</option>
          {[30, 60, 120, 300].map((n) => (
            <option key={n} value={n}>
              {n < 60 ? `${n} seconds` : `${n / 60} minutes`}
            </option>
          ))}
        </select>
      </div>
      <TimeWindow
        duration={data.duration}
        value={range}
        onChange={setRange}
        label="Kill map interval"
      />
      <EliminationTimeline
        data={data}
        from={range.from}
        until={range.until}
        onSelect={setSelected}
      />
      {busy && <p role="status">Loading recorded locations…</p>}
      {error && (
        <p role="alert">
          {error}{" "}
          <button type="button" onClick={() => setRetry((n) => n + 1)}>
            Retry
          </button>
        </p>
      )}
      <div className="killmap-grid">
        <div className="killmap-map">
          {data.mapId === 12 ? (
            <img src="/assets/howling-abyss.png" alt="Howling Abyss minimap" />
          ) : (
            <div className="killmap-map-fallback">
              A calibrated minimap is not available for map {data.mapId ?? "unknown"}.
            </div>
          )}
          {visible.map(({ event, point }) => (
            <button
              type="button"
              key={`${event.time}-${event.victim}-${event.killer}`}
              className={`killmap-marker ${String(data.players.find((person) => person.id === event.killer)?.team) === "100" ? "killmap-marker-blue" : String(data.players.find((person) => person.id === event.killer)?.team) === "200" ? "killmap-marker-red" : "killmap-marker-neutral"}`}
              aria-pressed={selected === event}
              title={`${clock(event.time)} · ${name(event.killer)} eliminated ${name(event.victim)}`}
              style={{ left: `${point.x}%`, top: `${point.y}%` }}
              aria-label={`${clock(event.time)} ${name(event.killer)} eliminated ${name(event.victim)}`}
              onClick={() => setSelected(event)}
            />
          ))}
        </div>
        <aside className="killmap-aside">
          <p>
            {visible.length} shown · {located.length}/{events.length} locations
          </p>
          {selected && visible.some(({ event }) => event === selected) && (
            <div className="killmap-detail">
              <strong>
                {clock(selected.time)} · {name(selected.killer)} → {name(selected.victim)}
              </strong>
              <p>
                {selected.assists?.length
                  ? `Assists: ${selected.assists.map(name).join(", ")}`
                  : "No recorded assists"}
              </p>
            </div>
          )}
          <div className="killmap-events">
            {visible.map(({ event }) => (
              <button
                type="button"
                key={`${event.time}-${event.victim}-${event.killer}`}
                onClick={() => setSelected(event)}
                aria-pressed={selected === event}
              >
                <time>{clock(event.time)}</time>
                <Portrait
                  champion={
                    data.players.find((person) => person.id === event.victim)?.champion ?? "Unknown"
                  }
                  size={26}
                  alt=""
                />
                <span>
                  {name(event.killer)} → {name(event.victim)}
                </span>
              </button>
            ))}
          </div>
          {!visible.length && <p>No recorded eliminations in this interval.</p>}
        </aside>
      </div>
      <p className="feature-muted">
        Teal: blue-team killer · Rose: red-team killer. Events without recorded coordinates are
        omitted.
      </p>
    </section>
  );
}
