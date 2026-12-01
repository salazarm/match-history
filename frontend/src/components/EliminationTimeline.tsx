import { useState } from "react";
import { clock, number } from "../domain/format";
import type { Elimination, MatchData } from "../domain/model";
import { Portrait } from "./Portrait";
import "./EliminationTimeline.css";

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
  const [active, setActive] = useState<number | null>(null);
  const buckets = new Map<number, Elimination[]>();
  for (const event of data.eliminations) {
    if (event.time < from || event.time > end) continue;
    const key = Math.floor(event.time / 30);
    const bucket = buckets.get(key) || [];
    bucket.push(event);
    buckets.set(key, bucket);
  }
  const events = active === null ? [] : buckets.get(active) || [];
  const name = (id: number | null) => {
    const p = data.players.find((p) => p.id === id);
    return p ? `${p.champion} · ${p.summoner.split("#")[0]}` : "Environment";
  };
  return (
    <fieldset
      className="elimination-track"
      aria-label="Elimination timeline"
      onMouseLeave={() => setActive(null)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setActive(null);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") setActive(null);
      }}
    >
      <span className="elimination-track-label">Eliminations</span>
      <div className="elimination-track-markers">
        {[...buckets].map(([key, items]) => (
          <button
            type="button"
            key={key}
            style={{
              left: `${(((items[0]?.time || 0) - from) / Math.max(1, end - from)) * 100}%`,
              width: Math.min(26, 8 + Math.sqrt(items.length) * 5),
              height: Math.min(26, 8 + Math.sqrt(items.length) * 5),
            }}
            aria-label={`${items.length} eliminations at ${clock(key * 30)}`}
            onMouseEnter={() => setActive(key)}
            onFocus={() => setActive(key)}
            onClick={() => {
              setActive(key);
              const first = items[0];
              if (first) onSelect?.(first);
            }}
          />
        ))}
      </div>
      {events.length > 0 && (
        <div className="elimination-track-dialog" role="tooltip">
          <strong>
            {events.length} eliminations · {clock((active || 0) * 30)}–
            {clock(Math.min(data.duration, ((active || 0) + 1) * 30))}
          </strong>
          {events.map((event) => {
            const killer = data.players.find((p) => p.id === event.killer),
              victim = data.players.find((p) => p.id === event.victim);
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
                {killer && <Portrait alt="" champion={killer.champion} size={25} />}
                <span>{name(event.killer)}</span>
                <span>→</span>
                {victim && <Portrait alt="" champion={victim.champion} size={25} />}
                <span>{name(event.victim)}</span>
                {event.assists && event.assists.length > 0 && (
                  <small>Assists: {event.assists.map(name).join(", ")}</small>
                )}
                {contribution && contribution.contributions.length > 0 && (
                  <small>
                    {contribution.classification === "ks" ? "KS · " : ""}
                    {[...contribution.contributions]
                      .sort((a, b) => b.damage - a.damage)
                      .map(
                        (entry) =>
                          `${name(entry.participantId)} ${number(entry.damage)}${entry.share === undefined ? "" : ` (${Math.round(entry.share * 100)}%)`}`,
                      )
                      .join(" · ")}
                  </small>
                )}
              </button>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}
