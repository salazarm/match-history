import { useEffect, useMemo, useRef, useState } from "react";
import { Portrait } from "../../components/Portrait";
import { clampWindow, TimeWindow } from "../../components/TimeWindow";
import { clock, number, playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import "./actions.css";

type Kind = "attack" | "spell" | "unknown";
type Hit = {
  id: number;
  time: number;
  source: number;
  target: number;
  amount: number;
  kind: Kind;
};
type Bucket = { x: number; y: number; hits: Hit[] };
const inks: Record<Kind, string> = { attack: "#d9b866", spell: "#53d9cb", unknown: "#a3a9b5" };
export function Actions({
  data,
  range,
  participantIds,
  compact = false,
  opponentsOnly = false,
}: {
  data: MatchData;
  range?: TimeRange;
  participantIds?: number[];
  compact?: boolean;
  opponentsOnly?: boolean;
}) {
  const [local, setLocal] = useState<TimeRange>(range || { from: 0, until: data.duration }),
    [enabled, setEnabled] = useState(() => new Set(data.players.map((p) => p.id))),
    [kinds, setKinds] = useState<Set<Kind>>(new Set(["attack", "spell", "unknown"]));
  const [hover, setHover] = useState<{ bucket: Bucket; x: number; y: number } | null>(null),
    [width, setWidth] = useState(800);
  const canvas = useRef<HTMLCanvasElement>(null),
    host = useRef<HTMLDivElement>(null),
    buckets = useRef<Bucket[]>([]),
    drag = useRef<{ x: number; range: TimeRange } | null>(null),
    pointerFrame = useRef(0);
  const windowRange = range || local,
    span = Math.max(0.001, windowRange.until - windowRange.from),
    rowHeight = compact ? 38 : 58;
  const people = useMemo(
    () =>
      data.players.filter(
        (p) => (!participantIds || participantIds.includes(p.id)) && enabled.has(p.id),
      ),
    [data.players, participantIds, enabled],
  );
  const hits = useMemo(() => {
    const result: Hit[] = [];
    for (const raw of data.events) {
      const [time, source, target, amount, , classification] = raw;
      const kind: Kind =
        classification === "attack" ? "attack" : classification === "spell" ? "spell" : "unknown";
      if (
        opponentsOnly &&
        data.players.find((p) => p.id === source)?.team ===
          data.players.find((p) => p.id === target)?.team
      )
        continue;
      result.push({ id: result.length, time, source, target, amount, kind });
    }
    return result.sort((a, b) => a.time - b.time);
  }, [data, opponentsOnly]);
  const visible = useMemo(
    () =>
      hits.filter(
        (hit) =>
          hit.time >= windowRange.from &&
          hit.time <= windowRange.until &&
          enabled.has(hit.source) &&
          kinds.has(hit.kind) &&
          (!participantIds || participantIds.includes(hit.source)),
      ),
    [hits, windowRange.from, windowRange.until, enabled, kinds, participantIds],
  );
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) setWidth(Math.max(20, entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  useEffect(() => () => cancelAnimationFrame(pointerFrame.current), []);
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const context = element.getContext("2d");
    if (!context) return;
    const ratio = Math.min(2, devicePixelRatio || 1),
      height = 32 + people.length * rowHeight;
    element.width = Math.round(width * ratio);
    element.height = Math.round(height * ratio);
    context.scale(ratio, ratio);
    context.fillStyle = "#010d16";
    context.fillRect(0, 0, width, height);
    context.font = "11px Segoe UI";
    context.textBaseline = "middle";
    for (let n = 0; n <= 5; n++) {
      const x = 6 + (n / 5) * (width - 12);
      context.strokeStyle = "#23343d";
      context.beginPath();
      context.moveTo(x, 24);
      context.lineTo(x, height);
      context.stroke();
      context.fillStyle = "#a09b8c";
      context.fillText(clock(windowRange.from + (span * n) / 5), Math.min(width - 35, x), 12);
    }
    const rows = new Map(people.map((p, i) => [p.id, i])),
      bins = new Map<string, Bucket>();
    for (const hit of visible) {
      const row = rows.get(hit.source);
      if (row === undefined) continue;
      const x = Math.round(6 + ((hit.time - windowRange.from) / span) * (width - 12)),
        y =
          32 +
          row * rowHeight +
          rowHeight / 2 +
          { attack: -1, spell: 0, unknown: 1 }[hit.kind] * (compact ? 6 : 9),
        key = `${row}-${x}-${hit.kind}`;
      const bucket = bins.get(key) || { x, y, hits: [] };
      bucket.hits.push(hit);
      bins.set(key, bucket);
    }
    buckets.current = [...bins.values()];
    for (const bucket of buckets.current) {
      const hit = bucket.hits[0];
      if (!hit) continue;
      context.fillStyle = inks[hit.kind];
      if (hit.kind === "spell" && span <= 60) {
        context.beginPath();
        context.arc(bucket.x, bucket.y, 3, 0, Math.PI * 2);
        context.fill();
      } else context.fillRect(bucket.x - 1, bucket.y - 3, Math.min(4, bucket.hits.length + 1), 6);
    }
  }, [width, people, visible, windowRange.from, span, rowHeight, compact]);
  function toggle(id: number) {
    setEnabled((previous) => {
      const next = new Set(previous);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
    setHover(null);
  }
  const name = (id: number) => {
    const p = data.players.find((p) => p.id === id);
    return p ? `${p.champion} · ${p.summoner.split("#")[0]}` : "Unknown";
  };
  return (
    <section className={`actions ${compact ? "actions-compact" : ""}`}>
      {!compact && (
        <>
          <h2>Action Timeline</h2>
          <p className="feature-muted">
            Recorded damage instances, including attacks and spell effects. These markers do not
            imply a cast.
          </p>
          <div className="actions-legend">
            {[100, 200].map((team) => {
              const members = data.players.filter((p) => Number(p.team) === team);
              return (
                <div key={team}>
                  <label>
                    <input
                      type="checkbox"
                      checked={members.every((p) => enabled.has(p.id))}
                      onChange={() =>
                        setEnabled((previous) => {
                          const next = new Set(previous),
                            all = members.every((p) => next.has(p.id));
                          for (const p of members) all ? next.delete(p.id) : next.add(p.id);
                          return next;
                        })
                      }
                    />
                    {team === 100 ? "Blue" : "Red"} team
                  </label>
                  {members.map((p) => (
                    <label key={p.id} style={{ color: playerColor(p) }}>
                      <input
                        type="checkbox"
                        checked={enabled.has(p.id)}
                        onChange={() => toggle(p.id)}
                      />
                      <Portrait alt="" champion={p.champion} size={24} />
                      {p.champion} · {p.summoner.split("#")[0]}
                    </label>
                  ))}
                </div>
              );
            })}
          </div>
          <TimeWindow
            duration={data.duration}
            value={windowRange}
            onChange={setLocal}
            label="Action timeline interval"
          />
        </>
      )}
      <div className="actions-filters">
        {(["attack", "spell", "unknown"] satisfies Kind[]).map((kind) => (
          <label key={kind} style={{ color: inks[kind] }}>
            <input
              type="checkbox"
              checked={kinds.has(kind)}
              onChange={() =>
                setKinds((previous) => {
                  const next = new Set(previous);
                  next.has(kind) ? next.delete(kind) : next.add(kind);
                  return next;
                })
              }
            />
            {kind === "attack" ? "Attacks" : kind === "spell" ? "Spell effects" : "Unclassified"}
          </label>
        ))}
        <span>
          {number(visible.length)} instances · {clock(windowRange.from)}–{clock(windowRange.until)}
        </span>
      </div>
      <div className="actions-grid">
        <div className="actions-labels" style={{ paddingTop: 32 }}>
          {people.map((p) => (
            <div key={p.id} style={{ height: rowHeight, color: playerColor(p) }}>
              <Portrait alt="" champion={p.champion} size={compact ? 22 : 30} />
              <span>
                {p.champion}
                <small>{p.summoner.split("#")[0]}</small>
              </span>
            </div>
          ))}
        </div>
        <div ref={host} className="actions-canvas">
          <canvas
            ref={canvas}
            style={{ width: "100%", height: 32 + people.length * rowHeight }}
            tabIndex={0}
            aria-label={`${visible.length} recorded damage instances. Drag to pan; arrow keys pan the interval.`}
            onKeyDown={(e) => {
              if (range || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
              e.preventDefault();
              const shift = (e.shiftKey ? 30 : 5) * (e.key === "ArrowLeft" ? -1 : 1);
              setLocal(
                clampWindow(
                  { from: local.from + shift, until: local.until + shift },
                  data.duration,
                ),
              );
            }}
            onPointerDown={(e) => {
              if (range) return;
              e.currentTarget.setPointerCapture(e.pointerId);
              drag.current = { x: e.clientX, range: local };
            }}
            onPointerUp={() => {
              drag.current = null;
            }}
            onPointerCancel={() => {
              drag.current = null;
            }}
            onLostPointerCapture={() => {
              drag.current = null;
            }}
            onPointerLeave={() => setHover(null)}
            onPointerMove={(e) => {
              const x = e.clientX,
                y = e.clientY,
                rect = e.currentTarget.getBoundingClientRect();
              if (drag.current) {
                const delta = ((x - drag.current.x) / width) * span;
                const next = clampWindow(
                  {
                    from: drag.current.range.from - delta,
                    until: drag.current.range.until - delta,
                  },
                  data.duration,
                );
                cancelAnimationFrame(pointerFrame.current);
                pointerFrame.current = requestAnimationFrame(() => {
                  setLocal(next);
                  setHover(null);
                });
                return;
              }
              cancelAnimationFrame(pointerFrame.current);
              pointerFrame.current = requestAnimationFrame(() => {
                const nearby = buckets.current
                  .filter(
                    (b) =>
                      Math.abs(b.x - (x - rect.left)) < 7 && Math.abs(b.y - (y - rect.top)) < 8,
                  )
                  .sort(
                    (a, b) => Math.abs(a.x - (x - rect.left)) - Math.abs(b.x - (x - rect.left)),
                  );
                const bucket = nearby[0];
                setHover(bucket ? { bucket, x: x - rect.left, y: y - rect.top } : null);
              });
            }}
          />
          {hover && (
            <div
              className="actions-tooltip"
              role="tooltip"
              style={{ left: Math.max(0, Math.min(width - 300, hover.x + 12)), top: hover.y + 12 }}
            >
              <strong>{hover.bucket.hits.length} damage instances</strong>
              {hover.bucket.hits.slice(0, 8).map((hit) => (
                <div key={hit.id}>
                  {clock(hit.time)} · {name(hit.source)} → {name(hit.target)} · {number(hit.amount)}{" "}
                  damage
                </div>
              ))}
              {hover.bucket.hits.length > 8 && <small>Zoom in to separate these instances.</small>}
            </div>
          )}
        </div>
      </div>
      {people.length === 0 && <p>Select a player to see their timeline.</p>}
    </section>
  );
}
