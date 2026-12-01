import type { KeyboardEvent, PointerEvent } from "react";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { TimeRange } from "../domain/model";
import "./TimeWindow.css";

export function clampWindow(value: TimeRange, duration: number): TimeRange {
  const width = Math.min(duration, Math.max(Math.min(1, duration), value.until - value.from));
  const from = Math.max(0, Math.min(duration - width, value.from));
  return { from, until: from + width };
}
export function TimeWindow({
  duration,
  value,
  onChange,
  label = "Time window",
}: {
  duration: number;
  value: TimeRange;
  onChange: (value: TimeRange) => void;
  label?: string;
}) {
  const track = useRef<HTMLFieldSetElement>(null),
    frame = useRef(0),
    pending = useRef<TimeRange | null>(null);
  const drag = useRef<{
    x: number;
    width: number;
    range: TimeRange;
    part: "from" | "until" | "body";
  } | null>(null);
  const latest = useRef(onChange);
  useLayoutEffect(() => {
    latest.current = onChange;
  }, [onChange]);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  function emit(next: TimeRange) {
    pending.current = next;
    if (!frame.current)
      frame.current = requestAnimationFrame(() => {
        frame.current = 0;
        if (pending.current) latest.current(pending.current);
      });
  }
  function begin(event: PointerEvent<HTMLElement>, part: "from" | "until" | "body") {
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = {
      x: event.clientX,
      width: track.current?.getBoundingClientRect().width || 1,
      range: value,
      part,
    };
  }
  function move(event: PointerEvent<HTMLElement>) {
    const d = drag.current;
    if (!d) return;
    const delta = ((event.clientX - d.x) / d.width) * duration,
      min = Math.min(1, duration);
    emit(
      d.part === "body"
        ? clampWindow({ from: d.range.from + delta, until: d.range.until + delta }, duration)
        : d.part === "from"
          ? {
              from: Math.max(0, Math.min(d.range.until - min, d.range.from + delta)),
              until: d.range.until,
            }
          : {
              from: d.range.from,
              until: Math.min(duration, Math.max(d.range.from + min, d.range.until + delta)),
            },
    );
  }
  function end() {
    drag.current = null;
    if (frame.current) {
      cancelAnimationFrame(frame.current);
      frame.current = 0;
    }
    if (pending.current) {
      latest.current(pending.current);
      pending.current = null;
    }
  }
  function key(event: KeyboardEvent<HTMLElement>, part: "from" | "until" | "body") {
    const delta = (event.shiftKey ? 30 : 5) * (event.key === "ArrowLeft" ? -1 : 1);
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    if (part === "body") {
      onChange(
        clampWindow(
          {
            from:
              event.key === "Home"
                ? 0
                : event.key === "End"
                  ? duration - (value.until - value.from)
                  : value.from + delta,
            until:
              event.key === "Home"
                ? value.until - value.from
                : event.key === "End"
                  ? duration
                  : value.until + delta,
          },
          duration,
        ),
      );
      return;
    }
    const at = event.key === "Home" ? 0 : event.key === "End" ? duration : value[part] + delta,
      min = Math.min(1, duration);
    onChange(
      part === "from"
        ? { from: Math.max(0, Math.min(value.until - min, at)), until: value.until }
        : { from: value.from, until: Math.min(duration, Math.max(value.from + min, at)) },
    );
  }
  const percent = (at: number) => (duration ? (at / duration) * 100 : 0);
  return (
    <fieldset className="time-window" ref={track} aria-label={label}>
      <div
        className="time-window-body"
        role="slider"
        tabIndex={0}
        aria-label={`${label}: move interval`}
        aria-valuemin={0}
        aria-valuemax={duration}
        aria-valuenow={value.from}
        style={{ left: `${percent(value.from)}%`, width: `${percent(value.until - value.from)}%` }}
        onPointerDown={(e) => begin(e, "body")}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={end}
        onLostPointerCapture={end}
        onKeyDown={(e) => key(e, "body")}
      />
      {(["from", "until"] satisfies Array<"from" | "until">).map((part) => (
        <button
          type="button"
          key={part}
          className="time-window-handle"
          role="slider"
          aria-label={`${label}: ${part === "from" ? "start" : "end"}`}
          aria-valuemin={0}
          aria-valuemax={duration}
          aria-valuenow={value[part]}
          style={{ left: `${percent(value[part])}%` }}
          onPointerDown={(e) => begin(e, part)}
          onPointerMove={move}
          onPointerUp={end}
          onPointerCancel={end}
          onLostPointerCapture={end}
          onKeyDown={(e) => key(e, part)}
        >
          <span aria-hidden="true">{part === "from" ? "‹" : "›"}</span>
        </button>
      ))}
    </fieldset>
  );
}
