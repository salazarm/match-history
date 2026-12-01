import { EliminationTimeline } from "../../components/EliminationTimeline";
import { TimeWindow } from "../../components/TimeWindow";
import { clock } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import "./overviewTimeline.css";

export function OverviewTimeline({
  data,
  value,
  onChange,
}: {
  data: MatchData;
  value: TimeRange;
  onChange: (value: TimeRange) => void;
}) {
  const final = value.until >= data.duration;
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
        <strong>{final ? "Final" : clock(value.until)}</strong>
        <span>{final ? "Match results" : "Snapshot at the end of the selected window"}</span>
        <button
          type="button"
          disabled={final}
          onClick={() => onChange({ from: 0, until: data.duration })}
        >
          Final
        </button>
      </div>
      <TimeWindow
        duration={data.duration}
        value={value}
        onChange={onChange}
        label="Overview time window"
      />
      <EliminationTimeline
        data={data}
        onSelect={(event) => onChange({ from: Math.max(0, event.time - 30), until: event.time })}
      />
      {!final && (
        <p className="overview-timeline-evidence">
          Damage and KDA through {clock(value.until)} · attributes use their latest recorded
          observation. Items are reconstructed from the build log and may be incomplete; augments
          appear only after their first recorded observation.
        </p>
      )}
    </section>
  );
}
