import { castEvidence } from "../../domain/castEvidence";
import { number, playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";

export function SkillshotStats({ data, range }: { data: MatchData; range: TimeRange }) {
  const counts = new Map<
    string,
    {
      owner: number;
      ability: string;
      landed: number;
      missed: number;
      nonChampion: number;
      unknown: number | null;
    }
  >();
  const linkedHits = new Set<number>();
  for (const cast of data.casts?.events ?? []) {
    if (!cast.skillshot || !cast.ability) continue;
    const { landed, hits } = castEvidence(cast, data.events, data.casts?.crowdControl);
    for (const { index } of hits) linkedHits.add(index);
    if (cast.time < range.from || cast.time > range.until) continue;
    const key = `${cast.participantId}:${cast.ability}`;
    const entry = counts.get(key) ?? {
      owner: cast.participantId,
      ability: cast.ability,
      landed: 0,
      missed: 0,
      nonChampion: 0,
      unknown: 0,
    };
    if (landed) {
      entry.landed++;
    } else if (cast.outcome === "missed") entry.missed++;
    else if (cast.outcome === "non-champion") entry.nonChampion++;
    else entry.unknown = (entry.unknown ?? 0) + 1;
    counts.set(key, entry);
  }
  for (const { eventIndex, ability } of data.casts?.skillshotHits ?? []) {
    const event = data.events[eventIndex];
    if (!event || linkedHits.has(eventIndex) || event[0] < range.from || event[0] > range.until)
      continue;
    const owner = event[1];
    const key = `${owner}:${ability}`;
    const row = counts.get(key) ?? {
      owner,
      ability,
      landed: 0,
      missed: 0,
      nonChampion: 0,
      unknown: null,
    };
    row.landed++;
    counts.set(key, row);
  }
  if (!counts.size)
    return (
      <p className="as-help">
        {data.casts
          ? "No skillshot casts identified in this time window."
          : "Skillshot data is unavailable for this replay."}
      </p>
    );
  const showNonChampion = Array.from(counts.values()).some((row) => row.nonChampion > 0);
  return (
    <>
      <p className="as-help">
        Landed requires replay evidence that the ability reached an enemy champion. A dash means the
        count could not be verified.
      </p>
      <div className="as-table-scroll">
        <table className="as-table" aria-label="Skillshot outcomes">
          <thead>
            <tr>
              <th scope="col">Champion</th>
              <th scope="col">Ability</th>
              <th scope="col">Landed</th>
              <th scope="col">Confirmed missed</th>
              {showNonChampion && <th scope="col">Non-champion hits</th>}
              <th scope="col">Outcome unknown</th>
            </tr>
          </thead>
          <tbody>
            {[...counts].map(([key, row]) => {
              const player = data.players.find((candidate) => candidate.id === row.owner);
              return (
                <tr key={key}>
                  <th scope="row" style={{ color: player ? playerColor(player) : undefined }}>
                    {player?.champion ?? "Unknown champion"}
                  </th>
                  <td>{row.ability}</td>
                  <td>{number(row.landed)}</td>
                  <td>{row.missed > 0 ? number(row.missed) : "—"}</td>
                  {showNonChampion && <td>{row.nonChampion ? number(row.nonChampion) : "—"}</td>}
                  <td>{row.unknown === null ? "—" : number(row.unknown)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
