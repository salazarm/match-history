import { playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";

type ControlKind = NonNullable<NonNullable<MatchData["casts"]>["crowdControl"]>[number]["kind"];

type Span = { start: number; end: number };

function coveredTime(spans: Span[]) {
  let total = 0;
  let end = 0;
  for (const span of spans.toSorted((a, b) => a.start - b.start)) {
    total += Math.max(0, span.end - Math.max(end, span.start));
    end = Math.max(end, span.end);
  }
  return total;
}

export function CrowdControlStats({ data, range }: { data: MatchData; range: TimeRange }) {
  const rows = new Map<
    string,
    {
      owner: number;
      ability: string;
      kind: ControlKind;
      instances: number;
      targets: Map<number, Span[]>;
    }
  >();
  for (const effect of data.casts?.crowdControl ?? []) {
    const start = Math.max(range.from, effect.start);
    const end = Math.min(range.until, effect.end);
    if (end <= start) continue;
    const key = `${effect.participantId}:${effect.ability}`;
    const row = rows.get(key) ?? {
      owner: effect.participantId,
      ability: effect.ability,
      kind: effect.kind,
      instances: 0,
      targets: new Map<number, Span[]>(),
    };
    const spans = row.targets.get(effect.targetId) ?? [];
    spans.push({ start, end });
    row.targets.set(effect.targetId, spans);
    row.instances += 1;
    rows.set(key, row);
  }
  if (!rows.size)
    return <p className="as-help">No verified crowd control durations in this time window.</p>;
  return (
    <>
      <p className="as-help">
        Observed crowd control with recorded start and end times. Overlaps from the same ability on
        the same target count once in the duration.
      </p>
      <div className="as-table-scroll">
        <table className="as-table" aria-label="Observed crowd control">
          <thead>
            <tr>
              <th scope="col">Champion</th>
              <th scope="col">Ability</th>
              <th scope="col">Effect</th>
              <th scope="col">Paired applications</th>
              <th scope="col">Enemy champions</th>
              <th scope="col">Observed duration</th>
            </tr>
          </thead>
          <tbody>
            {[...rows].map(([key, row]) => {
              const player = data.players.find((candidate) => candidate.id === row.owner);
              const seconds = [...row.targets.values()].reduce(
                (sum, spans) => sum + coveredTime(spans),
                0,
              );
              return (
                <tr key={key}>
                  <th scope="row" style={{ color: player ? playerColor(player) : undefined }}>
                    {player?.champion ?? "Unknown champion"}
                  </th>
                  <td>{row.ability}</td>
                  <td>
                    {
                      {
                        root: "Root",
                        charm: "Charm",
                        knockup: "Knockup",
                        stun: "Stun",
                        slow: "Slow",
                        hook: "Hook",
                      }[row.kind]
                    }
                  </td>
                  <td>{row.instances.toLocaleString()}</td>
                  <td>{row.targets.size.toLocaleString()}</td>
                  <td>{seconds.toFixed(2)}s</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
