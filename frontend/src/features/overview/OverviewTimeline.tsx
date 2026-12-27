import { EliminationTimeline } from "../../components/EliminationTimeline";
import { clampWindow, TimeWindow } from "../../components/TimeWindow";
import { clock } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import "./overviewTimeline.css";

export function OverviewTimeline({
  data,
  value,
  onChange,
  range,
  onRangeChange,
}: {
  data: MatchData;
  value: number;
  onChange: (value: number) => void;
  range?: TimeRange;
  onRangeChange?: (value: TimeRange | undefined) => void;
}) {
  const final = value >= data.duration;
  if (!data.analysisReady)
    return (
      <section className="overview-timeline" aria-label="Overview match timeline">
        <p className="overview-timeline-evidence">
          Analyze the replay to inspect everyone at a point in the match.
        </p>
      </section>
    );
  return (
    <section className="overview-timeline" aria-label="Overview match timeline">
      <div className="overview-timeline-heading">
        <strong>
          {range ? `${clock(range.from)}–${clock(range.until)}` : final ? "Final" : clock(value)}
        </strong>
        <span>
          {range
            ? `Loadout at ${clock(range.until)} · Item and augment totals for selected range`
            : final
              ? "Match results"
              : "Match state at the selected time"}
        </span>
        {onRangeChange && (
          <button
            type="button"
            aria-pressed={!!range}
            onClick={() =>
              onRangeChange(
                range
                  ? undefined
                  : clampWindow(
                      { from: 0, until: value > 0 ? value : data.duration },
                      data.duration,
                    ),
              )
            }
          >
            Range
          </button>
        )}
        <button type="button" disabled={!!range || final} onClick={() => onChange(data.duration)}>
          Final
        </button>
      </div>
      {range && onRangeChange ? (
        <TimeWindow
          duration={data.duration}
          value={range}
          onChange={onRangeChange}
          label="Overview range"
        />
      ) : (
        <input
          className="overview-time-slider"
          type="range"
          min={0}
          max={data.duration}
          step="any"
          value={value}
          onChange={(event) => onChange(event.currentTarget.valueAsNumber)}
          aria-label="Overview time"
          aria-valuetext={final ? `Final, ${clock(data.duration)}` : clock(value)}
        />
      )}
      <EliminationTimeline
        data={data}
        onSelect={range ? undefined : (event) => onChange(event.time)}
      />
      {range && range.until < data.duration && (
        <p className="overview-timeline-evidence">
          Only augments observed by {clock(range.until)} are shown. Picks without timing appear at
          Final.
        </p>
      )}
      {!range && !final && (
        <p className="overview-timeline-evidence">
          Damage and KDA through {clock(value)} · attributes use their latest recorded observation.
          Items are reconstructed from the build log and may be incomplete; augments appear only
          after their first recorded observation.
        </p>
      )}
    </section>
  );
}
