import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useMatchStats } from "../../api/resources";
import { EliminationTimeline } from "../../components/EliminationTimeline";
import { Portrait } from "../../components/Portrait";
import { TimeWindow } from "../../components/TimeWindow";
import type { MatchData } from "../../domain/model";
import { CrowdControlStats } from "./CrowdControlStats";
import { groups, type StatDefinition } from "./definitions";
import { createStatsModel, type Statistic } from "./model";
import { SkillshotStats } from "./SkillshotStats";
import "./stats.css";

const clock = (time: number) =>
  `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`;
export function Stats({ data }: { data: MatchData }) {
  const [range, setRange] = useState({ from: 0, until: data.duration });
  const [category, setCategory] = useState("All stats"),
    [search, setSearch] = useState("");
  const [view, setView] = useState("table"),
    [metric, setMetric] = useState("1:0");
  const [source, setSource] = useState("Point to or select a value to see how it was obtained.");
  const extra = useMatchStats(data.matchId, data.advancedStats, data.revision);
  const requested = useRef<string | null>(null);
  const requestKey = `${data.matchId}:${data.revision}`;
  useEffect(() => {
    if (!extra.data && requested.current !== requestKey) {
      requested.current = requestKey;
      extra.load();
    }
  }, [extra.data, extra.load, requestKey]);
  const model = useMemo(() => createStatsModel(data), [data]);
  const at = useMemo(
    () => model.window(range.from, range.until, extra.data),
    [model, range, extra.data],
  );
  const people = useMemo(
    () => [...data.players].sort((a, b) => Number(a.team) - Number(b.team)),
    [data.players],
  );
  const wanted = search.trim().toLocaleLowerCase();
  const visible = groups
    .map(([name, definitions]) => ({
      name,
      definitions: definitions.filter(
        (definition) =>
          (category === "All stats" || category === name) &&
          definition[0].toLocaleLowerCase().includes(wanted),
      ),
    }))
    .filter((group) => group.definitions.length);
  const [groupIndex, metricIndex] = metric.split(":").map(Number);
  const comparison: StatDefinition = groups[groupIndex ?? 1]?.[1][metricIndex ?? 0] ?? [
    "Damage to champions",
    "totalDamageDealtToChampions",
    "totalDamageDoneToChampions",
    "out",
  ];
  const comparisonResults = people.map((player) => ({
    player,
    result: at.get(player, comparison),
  }));
  const maximum = Math.max(0, ...comparisonResults.map((item) => item.result.value ?? 0));
  const describe = (champion: string, definition: StatDefinition, value: Statistic) =>
    `${champion} · ${definition[0]}: ${value.text} — ${value.source}`;
  const end = range.until >= data.duration - 0.001;
  return (
    <section className="as" aria-label="Advanced statistics">
      <h2 className="as-title">Advanced Statistics</h2>
      <p className="as-help">
        Compare all ten players. Drag a time window or select an elimination to compare that
        interval.
      </p>
      <div className="as-controls">
        <time>
          {range.from > 0
            ? `${clock(range.from)}–${clock(range.until)}`
            : end
              ? "Final"
              : clock(range.until)}
        </time>
        <div style={{ flex: 1, minWidth: 240 }}>
          <TimeWindow
            duration={data.duration}
            value={range}
            onChange={setRange}
            label="Statistics time window"
          />
        </div>
        <button type="button" onClick={() => setRange({ from: 0, until: data.duration })}>
          FINAL
        </button>
        <label>
          View{" "}
          <select
            aria-label="Statistics view"
            value={view}
            onChange={(event) => setView(event.target.value)}
          >
            <option value="table">Table</option>
            <option value="compare">Compare players</option>
            <option value="skillshots">Skillshots</option>
            <option value="crowd-control">Crowd control</option>
          </select>
        </label>
        {view === "table" ? (
          <>
            <select
              aria-label="Statistics category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              {["All stats", ...groups.map((group) => group[0])].map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
            <input
              type="search"
              className="as-search"
              placeholder="Find a stat"
              aria-label="Find a stat"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </>
        ) : view === "compare" ? (
          <select
            aria-label="Comparison metric"
            value={metric}
            onChange={(event) => setMetric(event.target.value)}
          >
            {groups.map(([name, definitions], group) => (
              <optgroup key={name} label={name}>
                {definitions.map((definition, index) => (
                  <option key={definition[0]} value={`${group}:${index}`}>
                    {definition[0]}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        ) : null}
      </div>
      <EliminationTimeline
        data={data}
        from={range.from}
        until={range.until}
        onSelect={(event) => {
          const width = range.until - range.from,
            until = Math.min(data.duration, Math.max(width, event.time));
          setRange({ from: Math.max(0, until - width), until });
        }}
      />
      <p className="as-load" role="status">
        {extra.isLoading
          ? "Loading additional recorded counters; replay reconstruction is already available…"
          : (extra.error?.message ??
            `${range.from > 0 ? `Counters within ${clock(range.from)}–${clock(range.until)} · Attributes at ${clock(range.until)}` : `Event statistics through ${clock(range.until)}`}${at.frameTime !== null ? ` · Counters last observed at ${clock(at.frameTime)}` : ""}${end && range.from === 0 ? " · End-only totals available at Final." : ""}`)}
      </p>
      {extra.error && (
        <button type="button" onClick={extra.load}>
          Retry recorded counters
        </button>
      )}
      <div className="as-source" role="note" aria-label="Selected statistic source">
        {source}
      </div>
      {view === "crowd-control" ? (
        <CrowdControlStats data={data} range={range} />
      ) : view === "skillshots" ? (
        <SkillshotStats data={data} range={range} />
      ) : view === "table" ? (
        <div className="as-table-scroll">
          <table className="as-table" aria-label="Advanced match statistics">
            <thead>
              <tr>
                <th rowSpan={2} scope="col">
                  STATISTIC
                </th>
                {[...new Set(people.map((player) => player.team))].map((team) => (
                  <th
                    key={team}
                    colSpan={people.filter((player) => player.team === team).length}
                    scope="colgroup"
                    className={String(team) === "100" ? "as-team-blue" : "as-team-red"}
                  >
                    {String(team) === "100" ? "BLUE TEAM" : "RED TEAM"}
                  </th>
                ))}
              </tr>
              <tr>
                {people.map((player) => (
                  <th
                    key={player.id}
                    scope="col"
                    className={`as-player${player.isSelf ? " as-self" : ""}`}
                    title={`${player.champion} · ${player.summoner}`}
                  >
                    <Portrait champion={player.champion} size={28} isSelf={player.isSelf} />
                    <span>{player.champion}</span>
                    <small>{player.summoner}</small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map(({ name, definitions }) => (
                <Fragment key={name}>
                  <tr className="as-group">
                    <th colSpan={people.length + 1} scope="rowgroup">
                      {name}
                    </th>
                  </tr>
                  {definitions.map((definition) => {
                    const results = people.map((player) => at.get(player, definition)),
                      best = Math.max(0, ...results.map((value) => value.value ?? 0));
                    return (
                      <tr key={definition[0]}>
                        <th scope="row">{definition[0]}</th>
                        {people.map((player, index) => {
                          const value = results[index] ?? {
                              value: null,
                              text: "—",
                              source: "Unavailable",
                            },
                            description = describe(player.champion, definition, value);
                          return (
                            <td
                              key={player.id}
                              className={`${player.isSelf ? "as-self " : ""}${value.value === null ? "as-missing" : value.value > 0 && value.value === best ? "as-best" : ""}`}
                              title={description}
                            >
                              <button
                                type="button"
                                className="as-stat-value"
                                aria-label={description}
                                onMouseEnter={() => setSource(description)}
                                onFocus={() => setSource(description)}
                                onClick={() => setSource(description)}
                              >
                                {value.text}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </Fragment>
              ))}
              {!visible.length && (
                <tr>
                  <td colSpan={people.length + 1}>
                    No matching statistics. Try a different category or search.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      ) : (
        <section className="as-compare" aria-label="Player comparison">
          {[...new Set(people.map((player) => player.team))].map((team) => (
            <section
              key={team}
              className={`as-compare-team${String(team) === "200" ? " as-red" : ""}`}
            >
              <h3>{String(team) === "100" ? "BLUE TEAM" : "RED TEAM"}</h3>
              {comparisonResults
                .filter((item) => item.player.team === team)
                .map(({ player, result }) => {
                  const description = describe(player.champion, comparison, result);
                  return (
                    <button
                      type="button"
                      key={player.id}
                      className={`as-compare-row${player.isSelf ? " as-self" : ""}`}
                      aria-label={description}
                      title={description}
                      onFocus={() => setSource(description)}
                      onMouseEnter={() => setSource(description)}
                      onClick={() => setSource(description)}
                    >
                      <span className="as-compare-name">
                        {player.champion} · {player.summoner}
                        {player.isSelf ? " · You" : ""}
                      </span>
                      <span className="as-compare-track">
                        <span
                          className="as-compare-bar"
                          style={{
                            width: `${maximum > 0 ? (Math.max(0, result.value ?? 0) / maximum) * 100 : 0}%`,
                          }}
                        />
                      </span>
                      <span
                        className={`as-compare-value${result.value === null ? " as-compare-missing" : ""}`}
                      >
                        {result.text}
                      </span>
                    </button>
                  );
                })}
            </section>
          ))}
        </section>
      )}
      <p className="as-foot">
        — = no evidence for this time. Point to, focus or select a value to show its source above
        the table. Gold, attributes and other counters use the latest recorded snapshot; they are
        never interpolated.
      </p>
    </section>
  );
}
