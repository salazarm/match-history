import { memo, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useShallow } from "zustand/react/shallow";
import { type GraphMetric, type InstanceKind, type MatchView, useUiStore } from "../../app/store";
import { EliminationTimeline } from "../../components/EliminationTimeline";
import { Portrait } from "../../components/Portrait";
import { TimeWindow } from "../../components/TimeWindow";
import {
  at,
  cumulativeDamage,
  indexMatch,
  intervalPoints,
  kdaAt,
  ksAt,
  type Point,
} from "../../domain/analysis";
import { clock, number, playerColor, summonerName, teamColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import { type IntervalTargetIndex, indexIntervalTargets, intervalTargets } from "./intervalTargets";
import "./graphs.css";

const metrics: [GraphMetric, string][] = [
  ["cumulative", "Cumulative damage"],
  ["interval", "Damage per interval"],
  ["instances", "Damage instances"],
  ["ks", "KS over time"],
  ["gold", "Gold over time"],
  ["cs", "CS over time"],
];
const kinds: InstanceKind[] = ["all", "attack", "spell", "unknown"];
type Curve = { interpolate: boolean; id: number; color: string; points: Point[] };
export function graphCurves(
  data: MatchData,
  metric: GraphMetric,
  interval: number,
  kind: InstanceKind,
): Curve[] {
  const index = indexMatch(data);
  return data.players.map((player) => {
    let points: Point[];
    if (metric === "interval") points = intervalPoints(data, player.id, interval);
    else if (metric === "instances") points = index.instances.get(kind)?.get(player.id) ?? [];
    else if (metric === "ks") {
      points = ["available", "partial"].includes(data.ks.status) ? [{ time: 0, value: 0 }] : [];
      let value = 0;
      for (const event of [...data.ks.events].sort((a, b) => a.time - b.time))
        if (event.killer === player.id && event.classification === "ks")
          points.push({ time: event.time, value: ++value });
    } else if (metric === "gold" || metric === "cs") {
      points = [];
      for (const frame of data.advancedStats?.snapshots ?? []) {
        const values = frame.players.find((p) => p.id === player.id)?.values;
        const value =
          metric === "gold"
            ? values?.totalGold
            : typeof values?.minionsKilled === "number" &&
                typeof values.jungleMinionsKilled === "number"
              ? values.minionsKilled + values.jungleMinionsKilled
              : null;
        if (typeof value === "number") points.push({ time: frame.time, value });
      }
    } else points = index.cumulative.get(player.id) ?? [];
    return {
      id: player.id,
      interpolate: metric === "cumulative" && data.damageSamples.length > 0,
      color: playerColor(player),
      points: [...points].sort((a, b) => a.time - b.time),
    };
  });
}
function plotX(time: number, range: TimeRange): number {
  return 58 + ((time - range.from) / Math.max(0.001, range.until - range.from)) * 924;
}

function curveValue(curve: Curve, time: number): number {
  const { points, interpolate } = curve;
  if (interpolate) {
    const next = points.findIndex((point) => point.time > time);
    const left = points[next - 1],
      right = points[next];
    if (left && right)
      return (
        left.value + (right.value - left.value) * ((time - left.time) / (right.time - left.time))
      );
  }
  return at(points, time);
}

function plotPath(curve: Curve, range: TimeRange, max: number): string {
  const { points, interpolate } = curve;
  const first = points[0];
  if (!first || first.time > range.until) return "";
  const x = (time: number) => plotX(time, range);
  const y = (value: number) => 480 - (value / max) * 456;
  let path = `M${x(Math.max(range.from, first.time))},${y(curveValue(curve, Math.max(range.from, first.time)))}`;
  for (const point of points)
    if (point.time >= range.from && point.time <= range.until)
      path += interpolate
        ? `L${x(point.time).toFixed(2)},${y(point.value).toFixed(2)}`
        : `H${x(point.time).toFixed(2)}V${y(point.value).toFixed(2)}`;
  return interpolate ? `${path}L982,${y(curveValue(curve, range.until))}` : `${path}H982`;
}
const Plot = memo(function Plot({
  curves,
  enabled,
  range,
  inspectedTime,
  pinned,
  onInspect,
  onPin,
  onUnpin,
  onDismiss,
}: {
  curves: Curve[];
  enabled: number[];
  range: TimeRange;
  inspectedTime: number | null;
  pinned: boolean;
  onInspect: (time: number | null) => void;
  onPin: (time: number) => void;
  onUnpin: (time: number) => void;
  onDismiss: () => void;
}) {
  const clipId = useId(),
    keyboardTime = useRef(range.from);
  const [cursor, setCursor] = useState(range.from);
  const frame = useRef(0),
    pending = useRef<number | null>(null);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  const visible = useMemo(
    () => curves.filter((curve) => enabled.includes(curve.id)),
    [curves, enabled],
  );
  const maximum = useMemo(() => {
    let high = 1;
    for (const curve of visible) {
      high = Math.max(high, curveValue(curve, range.from), curveValue(curve, range.until));
      for (const p of curve.points)
        if (p.time >= range.from && p.time <= range.until) high = Math.max(high, p.value);
    }
    const scale = 10 ** Math.floor(Math.log10(high));
    return Math.ceil(high / scale) * scale;
  }, [visible, range]);
  const paths = useMemo(
    () =>
      visible.map((curve) => ({
        id: curve.id,
        color: curve.color,
        path: plotPath(curve, range, maximum),
      })),
    [visible, range, maximum],
  );
  const inspect = (event: { clientX: number; currentTarget: Element }) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const viewWidth = Math.min(rect.width, (rect.height * 1000) / 530);
    const viewLeft = rect.left + (rect.width - viewWidth) / 2;
    return Math.max(
      range.from,
      Math.min(
        range.until,
        range.from +
          ((((event.clientX - viewLeft) / Math.max(1, viewWidth)) * 1000 - 58) / 924) *
            (range.until - range.from),
      ),
    );
  };
  const guideX =
    inspectedTime !== null && inspectedTime >= range.from && inspectedTime <= range.until
      ? plotX(inspectedTime, range)
      : null;
  return (
    <div
      className="graph-interaction"
      role="slider"
      aria-valuemin={range.from}
      aria-valuemax={range.until}
      aria-valuenow={Math.max(range.from, Math.min(range.until, cursor))}
      aria-valuetext={clock(cursor)}
      aria-label="Match statistics over time"
      tabIndex={0}
      onFocus={() => {
        keyboardTime.current = Math.max(range.from, Math.min(range.until, keyboardTime.current));
        setCursor(keyboardTime.current);
        onInspect(keyboardTime.current);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          onDismiss();
          return;
        }
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onPin(keyboardTime.current);
          return;
        }
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        keyboardTime.current =
          event.key === "Home"
            ? range.from
            : event.key === "End"
              ? range.until
              : Math.max(
                  range.from,
                  Math.min(
                    range.until,
                    keyboardTime.current +
                      (event.key === "ArrowLeft" ? -1 : 1) * (event.shiftKey ? 30 : 5),
                  ),
                );
        setCursor(keyboardTime.current);
        onInspect(keyboardTime.current);
      }}
      onPointerMove={(event) => {
        pending.current = inspect(event);
        if (!frame.current)
          frame.current = requestAnimationFrame(() => {
            frame.current = 0;
            if (pending.current !== null) {
              keyboardTime.current = pending.current;
              setCursor(pending.current);
            }
            onInspect(pending.current);
          });
      }}
      onPointerLeave={() => {
        cancelAnimationFrame(frame.current);
        frame.current = 0;
        onInspect(null);
      }}
      onClick={(event) => {
        cancelAnimationFrame(frame.current);
        frame.current = 0;
        keyboardTime.current = inspect(event);
        setCursor(keyboardTime.current);
        onPin(keyboardTime.current);
      }}
      onContextMenu={(event) => {
        if (!pinned) return;
        event.preventDefault();
        cancelAnimationFrame(frame.current);
        frame.current = 0;
        keyboardTime.current = inspect(event);
        setCursor(keyboardTime.current);
        onUnpin(keyboardTime.current);
      }}
    >
      <svg className="damage-plot" viewBox="0 0 1000 530" aria-hidden="true">
        <defs>
          <clipPath id={clipId}>
            <rect x="58" y="20" width="924" height="460" />
          </clipPath>
        </defs>
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1="58" x2="982" y1={480 - i * 114} y2={480 - i * 114} stroke="#29343a" />
            <text x="47" y={485 - i * 114} textAnchor="end">
              {number((maximum * i) / 4)}
            </text>
            <text x={58 + i * 231} y="510" textAnchor="middle">
              {clock(range.from + ((range.until - range.from) * i) / 4)}
            </text>
          </g>
        ))}
        {paths.map((curve) => (
          <path
            key={curve.id}
            d={curve.path}
            fill="none"
            stroke={curve.color}
            strokeWidth="1.7"
            vectorEffect="non-scaling-stroke"
            clipPath={`url(#${clipId})`}
          />
        ))}
        {guideX !== null && (
          <line
            className="graph-guide"
            x1={guideX}
            x2={guideX}
            y1="24"
            y2="480"
            stroke={pinned ? "#c8aa6e" : "#f0e6d2"}
            strokeWidth={pinned ? 2 : 1}
            strokeDasharray={pinned ? undefined : "4 3"}
            vectorEffect="non-scaling-stroke"
            pointerEvents="none"
          />
        )}
      </svg>
    </div>
  );
});
function observedValue(curve: Curve | undefined, time: number): number | null {
  const first = curve?.points[0];
  return curve && first && time >= first.time ? curveValue(curve, time) : null;
}
const Readout = memo(function Readout({
  data,
  curves,
  enabled,
  time,
  metric,
  interval,
  pinned,
  onClose,
}: {
  data: MatchData;
  curves: Curve[];
  enabled: number[];
  time: number;
  metric: GraphMetric;
  interval: number;
  pinned: boolean;
  onClose: () => void;
}) {
  const values = data.players
    .filter((player) => enabled.includes(player.id))
    .map((player) => ({
      player,
      value: observedValue(
        curves.find((curve) => curve.id === player.id),
        time,
      ),
    }))
    .sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
  const targetIndex = useMemo<IntervalTargetIndex>(
    () => (data.damageSamples.length ? new Map() : indexIntervalTargets(data.events, interval)),
    [data.events, data.damageSamples.length, interval],
  );
  const events = data.eliminations.filter(
    (event) => Math.floor(event.time / 30) === Math.floor(time / 30),
  );
  return (
    <aside className="graph-readout" aria-label="Graph inspection">
      <header>
        <strong>{metric === "interval" ? "DAMAGE PER INTERVAL" : "VALUE · K/D/A · KS"}</strong>
        {pinned && <small>Pinned · Right-click the graph or press Esc to unpin</small>}
        <span>{clock(time)}</span>
        {pinned && (
          <button type="button" aria-label="Unpin graph inspection" onClick={onClose}>
            Unpin
          </button>
        )}
      </header>
      <div className="readout-body">
        <div className="readout-players">
          {values.map(({ player, value }) => {
            const victims =
              metric === "interval"
                ? intervalTargets(targetIndex, player.id, time, data.duration, interval)
                : new Map<number, number>();
            return (
              <div className="readout-player" key={player.id}>
                <Portrait alt="" champion={player.champion} size={23} />
                <span style={{ color: playerColor(player) }}>
                  {player.champion} · {summonerName(player.summoner)}
                </span>
                <strong>{value === null ? "—" : number(value)}</strong>
                {metric !== "interval" && (
                  <small>
                    {kdaAt(data, player.id, time)} · {ksAt(data, player.id, time)}
                  </small>
                )}
                {victims.size > 0 && (
                  <small className="readout-targets">
                    {[...victims]
                      .sort((a, b) => b[1] - a[1])
                      .map(
                        ([id, amount]) =>
                          (data.players.find((p) => p.id === id)?.champion ?? "Target") +
                          " " +
                          number(amount) +
                          " (" +
                          Math.round((amount / Math.max(1, value ?? 0)) * 100) +
                          "%)",
                      )
                      .join(" · ")}
                  </small>
                )}
              </div>
            );
          })}
        </div>
        {events.length > 0 && (
          <div className="readout-eliminations">
            <strong>{events.length} ELIMINATIONS</strong>
            {events.map((event) => {
              const killer = data.players.find((p) => p.id === event.killer),
                victim = data.players.find((p) => p.id === event.victim),
                ks = data.ks.events.find((e) => e.time === event.time && e.victim === event.victim);
              return (
                <div key={`${event.time}-${event.victim}`}>
                  <p>
                    {clock(event.time)} {killer?.summoner ?? "Environment"} → {victim?.summoner}
                  </p>
                  {ks && (ks.classification === "ks" || ks.contributions.length > 0) && (
                    <small>
                      {ks.classification === "ks" && (ks.contributions.length ? "KS · " : "KS")}
                      {ks.contributions
                        .map(
                          (c) =>
                            (data.players.find((p) => p.id === c.participantId)?.summoner ??
                              "Unknown") +
                            " " +
                            number(c.damage),
                        )
                        .join(" · ")}
                    </small>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
});
export function Graphs({ data }: { data: MatchData }) {
  const { metric, interval, instanceKind, range, enabled, showEliminations } = useUiStore(
    useShallow((state) => {
      const view = state.sessions[data.matchId];
      return {
        metric: view?.metric ?? "cumulative",
        interval: view?.interval ?? 60,
        instanceKind: view?.instanceKind ?? "all",
        range: view?.range,
        enabled: view?.enabled,
        showEliminations: view?.showEliminations ?? true,
      };
    }),
  );
  const actualRange = useMemo(
    () => range ?? { from: 0, until: data.duration },
    [range, data.duration],
  );
  const actualEnabled = useMemo(
    () => enabled ?? data.players.map((p) => p.id),
    [enabled, data.players],
  );
  const curves = useMemo(
    () => graphCurves(data, metric, interval, instanceKind),
    [data, metric, interval, instanceKind],
  );
  const availability = useMemo(
    () => ({
      gold: graphCurves(data, "gold", interval, instanceKind).some(
        (curve) => curve.points.length > 0,
      ),
      cs: graphCurves(data, "cs", interval, instanceKind).some((curve) => curve.points.length > 0),
      ks: ["available", "partial"].includes(data.ks.status),
      instances: !data.damageSamples.length || data.events.length > 0,
      cumulative: true,
      interval: true,
    }),
    [data, interval, instanceKind],
  );
  const [hover, setHover] = useState<number | null>(null),
    [pinned, setPinned] = useState<number | null>(null);
  const dismiss = useCallback(() => {
    setPinned(null);
    setHover(null);
  }, []);
  useEffect(() => {
    function key(event: KeyboardEvent) {
      if (event.key === "Escape") dismiss();
    }
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [dismiss]);
  const onInspect = useCallback((time: number | null) => setHover(time), []),
    onPin = useCallback((time: number) => setPinned(time), []);
  const onUnpin = useCallback((time: number) => {
    setPinned(null);
    setHover(time);
  }, []);
  const update = (change: Partial<MatchView>) =>
    useUiStore.getState().updateSession(data.matchId, change);
  const toggle = (id: number, checked: boolean) =>
    update({
      enabled: checked ? [...actualEnabled, id] : actualEnabled.filter((value) => value !== id),
    });
  const time = pinned ?? hover;
  return (
    <section className="graphs">
      <aside className="graph-controls">
        <h3>DAMAGE TO CHAMPIONS</h3>
        {metrics.map(([value, label]) => (
          <label key={value}>
            <input
              type="radio"
              name="graph-metric"
              value={value}
              checked={metric === value}
              disabled={!availability[value]}
              title={!availability[value] ? "Time-indexed observations unavailable" : undefined}
              onChange={() => {
                dismiss();
                update({ metric: value });
              }}
            />
            {label}
          </label>
        ))}
        {metric === "interval" && (
          <label className="field-label">
            Interval
            <select
              aria-label="Damage interval"
              value={interval}
              onChange={(event) => update({ interval: Number(event.target.value) })}
            >
              {[5, 10, 15, 30, 60, 120, 300].map((value) => (
                <option key={value} value={value} disabled={value < data.sampleIntervalSeconds}>
                  {value < 60 ? `${value} seconds` : `${value / 60} minute${value > 60 ? "s" : ""}`}
                </option>
              ))}
            </select>
          </label>
        )}
        {metric === "instances" && (
          <label className="field-label">
            Instance type
            <select
              aria-label="Damage instance classification"
              value={instanceKind}
              onChange={(event) => {
                const value = kinds.find((kind) => kind === event.target.value);
                if (value) update({ instanceKind: value });
              }}
            >
              {kinds.map((kind) => (
                <option key={kind} value={kind}>
                  {kind}
                </option>
              ))}
            </select>
          </label>
        )}
        <h3>EVENTS & PLAYERS</h3>
        <label>
          <input
            type="checkbox"
            checked={showEliminations}
            onChange={(event) => update({ showEliminations: event.target.checked })}
          />
          Champion eliminations
        </label>
        <small>Larger circles mean more eliminations. Hover or focus to inspect.</small>
        <small>
          {data.eliminations.length} eliminations ·{" "}
          {data.eliminationValidation.kdaVerified === false
            ? "Some totals unverified"
            : "K/D totals verified"}
        </small>
      </aside>
      <div className="graph-main">
        <Plot
          curves={curves}
          enabled={actualEnabled}
          range={actualRange}
          inspectedTime={time}
          pinned={pinned !== null}
          onInspect={onInspect}
          onPin={onPin}
          onUnpin={onUnpin}
          onDismiss={dismiss}
        />
        <p className="graph-caption">
          {metrics.find(([id]) => id === metric)?.[1]} · Match time
          {metric === "cumulative" && data.damageSamples.length > 0
            ? " \u00b7 Estimated between recorded samples"
            : ""}
        </p>
        {showEliminations && (
          <EliminationTimeline
            data={data}
            from={actualRange.from}
            until={actualRange.until}
            onSelect={(event) => setPinned(event.time)}
          />
        )}
        <TimeWindow
          duration={data.duration}
          value={actualRange}
          onChange={(value) => update({ range: value })}
          label="Graph time window"
        />
        <div className="graph-legend">
          {["100", "200"].map((team) => {
            const members = data.players.filter((player) => player.team === team);
            const selected = members.filter((player) => actualEnabled.includes(player.id)).length;
            const label = team === "100" ? "Blue team" : "Red team";
            return (
              <section key={team}>
                <h3 style={{ borderTopColor: teamColor(team) }}>
                  <label className="graph-team-toggle">
                    <input
                      type="checkbox"
                      checked={members.length > 0 && selected === members.length}
                      disabled={members.length === 0}
                      ref={(input) => {
                        if (input) input.indeterminate = selected > 0 && selected < members.length;
                      }}
                      onChange={(event) => {
                        const other = actualEnabled.filter(
                          (id) => !members.some((p) => p.id === id),
                        );
                        update({
                          enabled: event.target.checked
                            ? [...other, ...members.map((p) => p.id)]
                            : other,
                        });
                      }}
                    />
                    {label}
                  </label>
                </h3>
                {members.map((player) => (
                  <label
                    key={player.id}
                    className={player.isSelf ? "graph-player self" : "graph-player"}
                  >
                    <input
                      type="checkbox"
                      checked={actualEnabled.includes(player.id)}
                      onChange={(event) => toggle(player.id, event.target.checked)}
                    />
                    <Portrait alt="" champion={player.champion} size={36} isSelf={player.isSelf} />
                    <span>
                      <strong style={{ color: playerColor(player) }}>{player.champion}</strong>{" "}
                      {summonerName(player.summoner)}
                      <small>
                        {player.kills}/{player.deaths}/{player.assists ?? "—"} ·{" "}
                        {ksAt(data, player.id, data.duration)}
                      </small>
                    </span>
                    <strong>{number(cumulativeDamage(data, player.id, data.duration))}</strong>
                  </label>
                ))}
              </section>
            );
          })}
        </div>
        {time !== null &&
          createPortal(
            <Readout
              data={data}
              curves={curves}
              enabled={actualEnabled}
              time={time}
              metric={metric}
              interval={interval}
              pinned={pinned !== null}
              onClose={dismiss}
            />,
            document.body,
          )}
      </div>
    </section>
  );
}
