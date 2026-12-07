import {
  type FocusEvent,
  type MouseEvent,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { clock, number } from "../domain/format";
import type { Elimination, MatchData } from "../domain/model";
import { Portrait } from "./Portrait";
import "./EliminationTimeline.css";

const blueColor = "#4da3ff";
const redColor = "#f0204a";

const lanes = [
  { team: "100", name: "Blue team", color: blueColor },
  { team: "200", name: "Red team", color: redColor },
] as const;

export function EliminationTimeline({
  data,
  from = 0,
  until,
  onSelect,
}: {
  data: MatchData;
  from?: number;
  until?: number;
  onSelect?: (event: Elimination) => void;
}) {
  const end = until ?? data.duration;
  const teams = new Map(data.players.map((player) => [player.id, player.team]));
  const [active, setActive] = useState<string | null>(null);
  const marker = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{
    left: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
  }>();
  const buckets = new Map<string, { team: string; start: number; items: Elimination[] }>();
  for (const event of data.eliminations) {
    if (event.time < from || event.time > end) continue;
    const killerTeam = event.killer === null ? undefined : teams.get(event.killer);
    const team = killerTeam === "100" || killerTeam === "200" ? killerTeam : "other";
    const start = Math.floor(event.time / 30) * 30;
    const key = `${team}:${start}`;
    const bucket = buckets.get(key) ?? { team, start, items: [] };
    bucket.items.push(event);
    buckets.set(key, bucket);
  }
  const selected = active === null ? undefined : buckets.get(active);
  const events = selected?.items ?? [];
  const eventCount = events.length;
  useLayoutEffect(() => {
    const bounds = marker.current?.getBoundingClientRect();
    const popup = dialog.current;
    if (active === null || eventCount === 0 || !bounds || !popup) return;
    const margin = 12;
    const above = Math.max(0, bounds.top - margin);
    const below = Math.max(0, window.innerHeight - bounds.bottom - margin);
    const placeAbove = popup.scrollHeight <= above || above > below;
    const width = popup.getBoundingClientRect().width;
    setPosition({
      left: Math.max(margin, Math.min(bounds.left, window.innerWidth - width - margin)),
      ...(placeAbove ? { bottom: window.innerHeight - bounds.top } : { top: bounds.bottom }),
      maxHeight: placeAbove ? above : below,
    });
  }, [active, eventCount]);
  useEffect(() => {
    if (active === null) return;
    const close = () => setActive(null);
    const onScroll = (event: Event) => {
      if (!(event.target instanceof Node && dialog.current?.contains(event.target))) close();
    };
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", close);
    };
  }, [active]);
  const open = (key: string, button: HTMLButtonElement) => {
    marker.current = button;
    setActive(key);
  };
  const color = (id: number | null) => {
    const team = id === null ? undefined : teams.get(id);
    return team === "100" ? blueColor : team === "200" ? redColor : undefined;
  };
  const portraitName = (id: number | null, size: number) => {
    const player = data.players.find((entry) => entry.id === id);
    if (!player) return <span>Environment</span>;
    return (
      <span className="elimination-dialog-player" style={{ color: color(id) }}>
        <Portrait champion={player.champion} size={size} />
        {player.summoner.split("#")[0]}
      </span>
    );
  };
  const markerHandlers = (key: string, items: Elimination[]) => ({
    onMouseEnter: (event: MouseEvent<HTMLButtonElement>) => open(key, event.currentTarget),
    onFocus: (event: FocusEvent<HTMLButtonElement>) => open(key, event.currentTarget),
    onClick: (event: MouseEvent<HTMLButtonElement>) => {
      open(key, event.currentTarget);
      const first = items[0];
      if (first) onSelect?.(first);
    },
  });
  const neutral = [...buckets].filter(([, bucket]) => bucket.team === "other");
  return (
    <fieldset
      className="elimination-track"
      aria-label="Elimination timeline"
      onMouseLeave={() => setActive(null)}
      onBlur={(event) => {
        if (
          !event.currentTarget.contains(event.relatedTarget) &&
          !dialog.current?.contains(event.relatedTarget)
        )
          setActive(null);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") setActive(null);
      }}
    >
      <span className="elimination-track-label">Eliminations</span>
      {lanes.map((lane) => (
        <fieldset className="elimination-lane" aria-label={lane.name} key={lane.team}>
          <span style={{ color: lane.color }}>{lane.name}</span>
          <div className="elimination-track-markers">
            {[...buckets]
              .filter(([, bucket]) => bucket.team === lane.team)
              .map(([key, { items, start }]) => {
                const size = Math.min(26, 8 + Math.sqrt(items.length) * 5);
                return (
                  <button
                    type="button"
                    key={key}
                    style={{
                      left: `${(((items[0]?.time ?? from) - from) / Math.max(1, end - from)) * 100}%`,
                      width: size,
                      height: size,
                      background: lane.color,
                    }}
                    aria-label={`${items.length} eliminations at ${clock(start)}`}
                    {...markerHandlers(key, items)}
                  />
                );
              })}
          </div>
        </fieldset>
      ))}
      {neutral.length > 0 && (
        <fieldset className="elimination-unassigned" aria-label="Unassigned eliminations">
          <span>Unassigned</span>
          {neutral.map(([key, { items, start }]) => (
            <button
              type="button"
              key={key}
              aria-label={`${items.length} eliminations at ${clock(start)}`}
              {...markerHandlers(key, items)}
            >
              {clock(start)} · {items.length}
            </button>
          ))}
        </fieldset>
      )}
      {selected &&
        createPortal(
          <div className="elimination-track-dialog" role="tooltip" ref={dialog} style={position}>
            <strong>
              {lanes.find((lane) => lane.team === selected.team)?.name ?? "Unassigned"} ·{" "}
              {events.length} eliminations · {clock(selected.start)}–
              {clock(Math.min(data.duration, selected.start + 30))}
            </strong>
            {events.map((event) => {
              const contribution = data.ks.events.find(
                (entry) => entry.time === event.time && entry.victim === event.victim,
              );
              return (
                <button
                  type="button"
                  key={`${event.time}-${event.victim}-${event.killer}`}
                  onClick={() => onSelect?.(event)}
                >
                  <time>{clock(event.time)}</time>
                  {portraitName(event.killer, 25)}
                  <span>→</span>
                  {portraitName(event.victim, 25)}
                  {event.assists && event.assists.length > 0 && (
                    <small className="elimination-dialog-details">
                      <span>Assists:</span>
                      {event.assists.map((id) => (
                        <span key={id}>{portraitName(id, 18)}</span>
                      ))}
                    </small>
                  )}
                  {contribution && contribution.contributions.length > 0 && (
                    <small className="elimination-dialog-details">
                      {contribution.classification === "ks" && <span>KS</span>}
                      {[...contribution.contributions]
                        .sort((a, b) => b.damage - a.damage)
                        .map((entry) => (
                          <span className="elimination-dialog-damage" key={entry.participantId}>
                            {portraitName(entry.participantId, 18)}
                            <span>
                              {number(entry.damage)}
                              {entry.share === undefined
                                ? ""
                                : ` (${Math.round(entry.share * 100)}%)`}
                            </span>
                          </span>
                        ))}
                    </small>
                  )}
                </button>
              );
            })}
          </div>,
          document.body,
        )}
    </fieldset>
  );
}
