import { type ReactNode, useEffect, useRef, useState } from "react";
import { Portrait } from "../../components/Portrait";
import { clampWindow } from "../../components/TimeWindow";
import { clock, playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import { indexPixels, nearestPixel, type PixelIndex } from "./hitTest";

export type ActionKind = "attack" | "spell" | "unknown";
const laneOffset: Record<ActionKind, number> = { attack: -1, spell: 0, unknown: 1 };
export const actionInks: Record<ActionKind, string> = {
  attack: "#d9b866",
  spell: "#53d9cb",
  unknown: "#a3a9b5",
};
type TimelineEvent = { time: number; source: number; kind: ActionKind };
type Bucket<Event> = { x: number; y: number; hits: Event[] };

export function ActionTimeline<Event extends TimelineEvent>({
  people,
  visible,
  windowRange,
  duration,
  compact = false,
  eventLabel,
  renderEvent,
  onRangeChange,
  onSelect,
  selectedEvent,
}: {
  people: MatchData["players"];
  visible: Event[];
  windowRange: TimeRange;
  duration: number;
  compact?: boolean;
  eventLabel: string;
  renderEvent: (event: Event) => ReactNode;
  onRangeChange?: (range: TimeRange) => void;
  onSelect?: (event: Event, canvas: HTMLCanvasElement) => void;
  selectedEvent?: Event;
}) {
  const [hover, setHover] = useState<{
    bucket: Bucket<Event>;
    events: Event[];
    x: number;
    y: number;
  } | null>(null);
  const [width, setWidth] = useState(800);
  const canvas = useRef<HTMLCanvasElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const pixels = useRef<PixelIndex<Bucket<Event>>>(new Map());
  const drag = useRef<{ x: number; range: TimeRange } | null>(null);
  const pointerFrame = useRef(0);
  const hoverTimeout = useRef(0);
  const span = Math.max(0.001, windowRange.until - windowRange.from);
  const rowHeight = compact ? 30 : 36;
  const axisHeight = 24;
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
  useEffect(
    () => () => {
      cancelAnimationFrame(pointerFrame.current);
      window.clearTimeout(hoverTimeout.current);
    },
    [],
  );
  function closeHover() {
    window.clearTimeout(hoverTimeout.current);
    hoverTimeout.current = window.setTimeout(() => setHover(null), 240);
  }
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const context = element.getContext("2d");
    if (!context) return;
    const ratio = Math.min(2, devicePixelRatio || 1),
      height = axisHeight + people.length * rowHeight;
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
      context.moveTo(x, axisHeight - 4);
      context.lineTo(x, height);
      context.stroke();
      context.fillStyle = "#a09b8c";
      context.fillText(clock(windowRange.from + (span * n) / 5), Math.min(width - 35, x), 12);
    }
    const rows = new Map(people.map((p, i) => [p.id, i])),
      bins = new Map<string, Bucket<Event>>();
    for (const hit of visible) {
      const row = rows.get(hit.source);
      if (row === undefined) continue;
      const x = Math.round(6 + ((hit.time - windowRange.from) / span) * (width - 12)),
        y = axisHeight + row * rowHeight + rowHeight / 2 + laneOffset[hit.kind] * (compact ? 5 : 6),
        key = `${row}-${x}-${hit.kind}`;
      const bucket = bins.get(key) || { x, y, hits: [] };
      bucket.hits.push(hit);
      bins.set(key, bucket);
    }
    const buckets = [...bins.values()];
    pixels.current = indexPixels(buckets);
    for (const bucket of buckets) {
      const hit = bucket.hits[0];
      if (!hit) continue;
      context.fillStyle = actionInks[hit.kind];
      if (hit.kind === "spell" && span <= 60) {
        context.beginPath();
        context.arc(bucket.x, bucket.y, 3, 0, Math.PI * 2);
        context.fill();
      } else context.fillRect(bucket.x - 1, bucket.y - 3, Math.min(4, bucket.hits.length + 1), 6);
    }
  }, [width, people, visible, windowRange.from, span, rowHeight, compact]);
  return (
    <div className="actions-grid">
      <div className="actions-labels" style={{ paddingTop: axisHeight }}>
        {people.map((p) => (
          <div key={p.id} style={{ height: rowHeight, color: playerColor(p) }}>
            <Portrait alt="" champion={p.champion} size={compact ? 20 : 24} />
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
          style={{ width: "100%", height: axisHeight + people.length * rowHeight }}
          tabIndex={0}
          aria-label={`${visible.length} recorded ${eventLabel}.${onRangeChange ? " Drag or use Left and Right to pan." : ""}${onSelect ? " Use Enter, Up, or Down to inspect an event." : ""}`}
          onKeyDown={(e) => {
            if (onSelect && ["Enter", "ArrowUp", "ArrowDown"].includes(e.key)) {
              e.preventDefault();
              const index = selectedEvent ? visible.indexOf(selectedEvent) : -1;
              const offset = e.key === "Enter" ? 0 : e.key === "ArrowUp" ? -1 : 1;
              const selected = visible[Math.max(0, Math.min(visible.length - 1, index + offset))];
              if (selected) onSelect(selected, e.currentTarget);
              return;
            }
            if (!onRangeChange || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
            e.preventDefault();
            const shift = (e.shiftKey ? 30 : 5) * (e.key === "ArrowLeft" ? -1 : 1);
            onRangeChange?.(
              clampWindow(
                { from: windowRange.from + shift, until: windowRange.until + shift },
                duration,
              ),
            );
          }}
          onPointerDown={(e) => {
            if (!onRangeChange) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = { x: e.clientX, range: windowRange };
          }}
          onPointerUp={(event) => {
            const start = drag.current;
            drag.current = null;
            if (!onSelect || (start && Math.abs(event.clientX - start.x) > 4)) return;
            const rect = event.currentTarget.getBoundingClientRect();
            const selected = nearestPixel(
              pixels.current,
              event.clientX - rect.left,
              event.clientY - rect.top,
            )?.hits[0];
            if (selected) onSelect(selected, event.currentTarget);
          }}
          onPointerCancel={() => {
            drag.current = null;
          }}
          onLostPointerCapture={() => {
            drag.current = null;
          }}
          onPointerLeave={() => {
            cancelAnimationFrame(pointerFrame.current);
            closeHover();
          }}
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
                duration,
              );
              cancelAnimationFrame(pointerFrame.current);
              pointerFrame.current = requestAnimationFrame(() => {
                onRangeChange?.(next);
                setHover(null);
              });
              return;
            }
            cancelAnimationFrame(pointerFrame.current);
            pointerFrame.current = requestAnimationFrame(() => {
              const bucket = nearestPixel(pixels.current, x - rect.left, y - rect.top);
              if (!bucket) {
                closeHover();
                return;
              }
              window.clearTimeout(hoverTimeout.current);
              setHover((current) =>
                current?.bucket === bucket
                  ? current
                  : {
                      bucket,
                      events: visible,
                      x: x - rect.left,
                      y: y - rect.top,
                    },
              );
            });
          }}
        />
        {hover?.events === visible && (
          <fieldset
            className="actions-tooltip"
            aria-label={`${hover.bucket.hits.length} ${eventLabel}`}
            onPointerEnter={() => window.clearTimeout(hoverTimeout.current)}
            onPointerLeave={closeHover}
            style={{
              left: Math.max(0, Math.min(width - 300, hover.x + 12)),
              top: hover.y + 12,
            }}
          >
            <strong>
              {hover.bucket.hits.length} {eventLabel}
            </strong>
            {hover.bucket.hits.slice(0, 8).map(renderEvent)}
            {hover.bucket.hits.length > 8 && <small>Zoom in to separate these events.</small>}
          </fieldset>
        )}
      </div>
    </div>
  );
}
