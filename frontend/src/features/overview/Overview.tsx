import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useCatalog, useMatchStats } from "../../api/resources";
import { Portrait } from "../../components/Portrait";
import type { Catalog, MatchData, Player, TimeRange } from "../../domain/model";
import { AssetIcon, type AssetKind, AugmentList, assetStatistics } from "./AssetIcon";
import { AugmentSlots, orderedAugmentIds, splitLoadoutAugments } from "./AugmentSlots";
import { FinalStats } from "./FinalStats";
import { OverviewTimeline } from "./OverviewTimeline";
import { createOverviewProjection } from "./overviewProjection";
import "./overview.css";

const metrics = [
  ["damage", "Champion damage", "totalDamageDealtToChampions"],
  ["taken", "Damage taken", "totalDamageTaken"],
  ["mitigated", "Mitigated damage", "damageSelfMitigated"],
  ["healing", "Healing", "totalHeal"],
  ["shield", "Shielding teammates", "totalDamageShieldedOnTeammates"],
  ["cc", "CC duration", "timeCCingOthers"],
] as const;
const number = (value: number | null | undefined) =>
  typeof value === "number" && Number.isFinite(value) ? Math.floor(value).toLocaleString() : "—";
const clock = (time: number | null | undefined) =>
  typeof time === "number" && Number.isFinite(time)
    ? `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`
    : "—";
const finite = (value: number | boolean | null | undefined) =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
function MetricIcon({ metric }: { metric: string }) {
  return <img className="mo-metric-icon" src={`/assets/metrics/${metric}.svg`} alt="" />;
}
function Cycle({
  label,
  choices,
  value,
  onChange,
  name,
}: {
  label: string;
  choices: string[];
  value: string;
  onChange: (value: string) => void;
  name: string;
}) {
  const change = (step: number) =>
    onChange(choices[(choices.indexOf(value) + step + choices.length) % choices.length] ?? value);
  return (
    <div className="mo-cycle">
      <button
        type="button"
        className="mo-cycle-arrow"
        aria-label={`Previous ${name}: ${label}`}
        onClick={() => change(-1)}
      >
        ‹
      </button>
      <button
        type="button"
        className="mo-cycle-label"
        aria-label={`Next ${name}: ${label}`}
        onClick={() => change(1)}
      >
        <MetricIcon metric={value} />
        <span>{label}</span>
      </button>
      <button
        type="button"
        className="mo-cycle-arrow"
        aria-label={`Next ${name}: ${label}`}
        onClick={() => change(1)}
      >
        ›
      </button>
    </div>
  );
}
function Nameplate({
  player,
  skin,
  selected,
  onSelect,
  buttonRef,
}: {
  player: Player;
  skin?: number | null;
  selected: boolean;
  onSelect: () => void;
  buttonRef: (button: HTMLButtonElement | null) => void;
}) {
  const artwork = `/api/artwork/${encodeURIComponent(player.champion)}/${typeof skin === "number" && skin >= 0 ? skin : 0}.jpg`;
  const [failed, setFailed] = useState<string | null>(null);
  return (
    <button
      ref={buttonRef}
      type="button"
      className="mo-player"
      aria-label={`Inspect ${player.champion}, ${player.summoner}${player.isSelf ? ", you" : ""}`}
      aria-pressed={selected}
      onClick={onSelect}
    >
      {failed !== artwork && (
        <img
          className="mo-nameplate-art"
          src={artwork}
          alt=""
          aria-hidden="true"
          onError={() => setFailed(artwork)}
        />
      )}
      <Portrait
        champion={player.champion}
        size={38}
        isSelf={player.isSelf}
        className="mo-portrait"
      />
      <span className="mo-names">
        <strong>{player.champion}</strong>
        <small>
          {player.summoner.split("#")[0]}
          {player.isSelf ? " · You" : ""}
        </small>
      </span>
    </button>
  );
}
function IconList({
  kind,
  ids,
  catalog,
  data,
  participantId,
  time,
  from,
  inventory = false,
  totalsOnly = false,
}: {
  kind: AssetKind;
  ids?: (number | null)[];
  catalog?: Catalog;
  data: MatchData;
  participantId?: number;
  time?: number;
  from?: number;
  inventory?: boolean;
  totalsOnly?: boolean;
}) {
  if (!ids) return <span className="mo-empty">Unavailable</span>;
  const slots = inventory
    ? Array.from({ length: 7 }, (_, index) => ids[index])
    : ids.filter((id) => id !== null && id !== 0);
  return (
    <div className="mo-icons">
      {slots.length ? (
        Object.entries(slots).map(([slot, id]) =>
          id ? (
            <AssetIcon
              key={`${slot}:${id}`}
              kind={kind}
              id={id}
              catalog={catalog}
              data={data}
              participantId={participantId}
              time={time}
              from={from}
              totalsOnly={totalsOnly}
            />
          ) : (
            <span
              key={`slot:${slot}`}
              className={`mo-icon ${id === 0 ? "mo-slot-empty" : "mo-slot-unknown"}`}
              role="img"
              aria-label={`Slot ${Number(slot) + 1}: ${id === 0 ? "empty" : "unavailable"}`}
            >
              {id === 0 ? "—" : "?"}
            </span>
          ),
        )
      ) : (
        <span className="mo-empty">None recorded</span>
      )}
    </div>
  );
}
export function Overview({
  data: originalData,
  onInspectPlayer,
  onAnalyze,
}: {
  data: MatchData;
  onInspectPlayer?: (id: number) => void;
  onAnalyze?: () => void;
}) {
  const [time, setTime] = useState(originalData.duration);
  const [range, setRange] = useState<TimeRange>();
  const endpoint = range?.until ?? time;
  const [view, setView] = useState<"scoreboard" | "final">("scoreboard");
  const viewId = useId();
  const requestedFinalStats = useRef<string | null>(null);
  const [metric, setMetric] = useState("damage"),
    [economy, setEconomy] = useState("gold");
  const [selected, setSelected] = useState<number | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null),
    playerRefs = useRef(new Map<number, HTMLButtonElement>());
  const catalogQuery = useCatalog(),
    catalog = catalogQuery.data;
  const stats = useMatchStats(
    originalData.matchId,
    originalData.advancedStats,
    originalData.revision,
  );
  const projection = useMemo(
    () => createOverviewProjection(originalData, stats.data),
    [originalData, stats.data],
  );
  const moment = useMemo(() => projection.at(endpoint), [projection, endpoint]);
  const data = moment.data;
  const assetData = useMemo(
    () => ({ ...originalData, augmentStatBonuses: data.augmentStatBonuses }),
    [originalData, data.augmentStatBonuses],
  );
  const details = moment.stats?.details ?? data.matchDetails;
  const map = details?.match?.mapId ?? data.mapId;
  const byId = new Map(details?.players.map((player) => [player.id, player]) ?? []),
    extras = new Map(moment.stats?.final.map((player) => [player.id, player.values]) ?? []);
  const value = (player: Player, key: string): number | null =>
    finite(byId.get(player.id)?.values[key] ?? extras.get(player.id)?.[key]);
  const definition = metrics.find((item) => item[0] === metric) ?? metrics[0];
  const metricValue = (player: Player) =>
    metric === "damage"
      ? !moment.final && !moment.damageKnown.get(player.id)
        ? null
        : (value(player, definition[2]) ?? player.expected)
      : value(player, definition[2]);
  const maximum = Math.max(1, ...data.players.map((player) => metricValue(player) ?? 0));
  const teams = [...new Set(data.players.map((player) => player.team))];
  const player = data.players.find((person) => person.id === selected),
    detail = player ? byId.get(player.id) : undefined;
  const { augments: playerAugments, empowerments: playerEmpowerments } = splitLoadoutAugments(
    player ? orderedAugmentIds(detail?.augments, data, player.id, moment.time) : [],
  );
  const stickerStats = data.augmentTrackers?.provenance?.heartsteelStickers?.observations
    .find((entry) => entry.participantId === player?.id)
    ?.samples.findLast((sample) => sample.time <= moment.time)?.stats;
  const stickerTotals = (
    [
      ["attackDamage", "attack damage", ""],
      ["abilityPower", "ability power", ""],
      ["abilityHaste", "ability haste", ""],
      ["attackSpeed", "attack speed", "%"],
      ["statAnvils", "stat anvils granted", ""],
      ["extraLevels", "levels and level cap", ""],
      ["health", "health", ""],
      ["omnivamp", "omnivamp", "%"],
    ] as const
  ).flatMap(([stat, label, unit]) => {
    const value = stickerStats?.[stat];
    return value ? [`+${number(value)}${unit} ${label}`] : [];
  });
  const earlierItems =
    range && player
      ? [
          ...new Set([
            ...(assetData.itemTrackers?.players
              .find((entry) => entry.participantId === player.id)
              ?.items.map((item) => item.itemId) ?? []),
            ...assetData.progression.purchases.flatMap((event) =>
              event.participantId === player.id && event.time <= range.until && event.itemId
                ? [event.itemId]
                : [],
            ),
            ...(assetData.itemDamage?.flatMap((hit) =>
              hit.participantId === player.id ? [hit.itemId] : [],
            ) ?? []),
          ]),
        ].filter(
          (id) =>
            !detail?.items.includes(id) &&
            assetStatistics(assetData, "items", id, player.id, range.until, range.from).some(
              (stat) => stat.selectionTotal,
            ),
        )
      : [];
  useEffect(() => {
    if (selected !== null) closeRef.current?.focus();
  }, [selected]);
  const close = () => {
    const id = selected;
    setSelected(null);
    if (id !== null) playerRefs.current.get(id)?.focus();
  };
  useEffect(() => {
    const revision = `${data.matchId}:${data.revision}`;
    if (view === "final" && !stats.data && requestedFinalStats.current !== revision) {
      requestedFinalStats.current = revision;
      stats.load();
    }
  }, [view, stats.data, stats.load, data.matchId, data.revision]);
  return (
    <section className="mo" aria-label="Match overview">
      <div className="mo-header">
        <div>
          <h2>{view === "scoreboard" ? "Scoreboard" : "Champion attributes"}</h2>
        </div>
        <div>
          {view === "scoreboard" && !details?.events.length && (
            <button type="button" onClick={stats.load} disabled={stats.isLoading}>
              {stats.isLoading ? "Loading…" : "Load match details"}
            </button>
          )}
          {onAnalyze && (
            <button type="button" onClick={onAnalyze}>
              Download &amp; analyze
            </button>
          )}
        </div>
      </div>
      <OverviewTimeline
        data={originalData}
        value={time}
        onChange={setTime}
        range={range}
        onRangeChange={(next) => {
          if (!next && range) setTime(range.until);
          setRange(next);
        }}
      />
      {view === "scoreboard" && stats.error && (
        <p className="mo-message mo-error" role="status">
          {stats.error.message}
        </p>
      )}
      {view === "scoreboard" && !details && (
        <p className="mo-message">
          Builds and additional statistics are unavailable until details are loaded for this match.
        </p>
      )}
      {view === "scoreboard" && catalogQuery.error && (
        <p className="mo-message mo-error">
          Item metadata could not be loaded.{" "}
          <button type="button" onClick={() => catalogQuery.refetch()}>
            Retry
          </button>
        </p>
      )}
      <div className="mo-view-switch" role="tablist" aria-label="Match overview view">
        {(["scoreboard", "final"] as const).map((choice) => (
          <button
            key={choice}
            type="button"
            role="tab"
            id={`${viewId}-${choice}`}
            data-overview-view={choice}
            aria-controls={`${viewId}-panel`}
            aria-selected={view === choice}
            tabIndex={view === choice ? 0 : -1}
            onClick={() => setView(choice)}
            onKeyDown={(event) => {
              if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
              event.preventDefault();
              const next =
                event.key === "Home"
                  ? "scoreboard"
                  : event.key === "End"
                    ? "final"
                    : view === "scoreboard"
                      ? "final"
                      : "scoreboard";
              setView(next);
              event.currentTarget.parentElement
                ?.querySelector<HTMLButtonElement>(`[data-overview-view="${next}"]`)
                ?.focus();
            }}
          >
            {choice === "scoreboard"
              ? "Scoreboard"
              : moment.final
                ? "Final stats"
                : "Champion stats"}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${viewId}-panel`} aria-labelledby={`${viewId}-${view}`}>
        {view === "scoreboard" ? (
          <div className={`mo-grid${player ? " mo-open" : ""}`}>
            <div className="mo-scoreboard">
              {teams.map((teamId) => {
                const members = data.players.filter((person) => person.team === teamId),
                  team = details?.teams.find((item) => String(item.id) === teamId);
                const labels: Record<string, string> = {
                  tower: "Turrets",
                  inhibitor: "Inhibitors",
                  dragon: "Dragons",
                  baron: "Barons",
                  riftHerald: "Heralds",
                  horde: "Void grubs",
                };
                const objectives = Object.entries(team?.objectives ?? {})
                  .filter(
                    ([key, objective]) =>
                      labels[key] &&
                      typeof objective.kills === "number" &&
                      (map !== 12 || ["tower", "inhibitor"].includes(key)),
                  )
                  .map(([key, objective]) => `${labels[key]}: ${objective.kills}`);
                const golds = members.map((person) => value(person, "goldEarned")),
                  totalGold = golds.every((amount) => amount !== null)
                    ? golds.reduce<number>((total, amount) => total + (amount ?? 0), 0)
                    : null;
                const totals = members.reduce<{
                  kills: number;
                  deaths: number;
                  assists: number | null;
                }>(
                  (total, person) => ({
                    kills: total.kills + person.kills,
                    deaths: total.deaths + person.deaths,
                    assists:
                      total.assists === null || person.assists == null
                        ? null
                        : total.assists + person.assists,
                  }),
                  { kills: 0, deaths: 0, assists: 0 },
                );
                return (
                  <section
                    key={teamId}
                    className={`mo-team${teamId === "200" ? " mo-team-red" : ""}`}
                  >
                    <div className="mo-teamhead">
                      <span>
                        {teamId === "100"
                          ? "BLUE TEAM"
                          : teamId === "200"
                            ? "RED TEAM"
                            : `TEAM ${teamId}`}
                        {typeof team?.win === "boolean"
                          ? team.win
                            ? " · VICTORY"
                            : " · DEFEAT"
                          : ""}
                      </span>
                      <small>
                        <strong className="mo-team-kda">
                          K / D / A {number(totals.kills)} / {number(totals.deaths)} /{" "}
                          {totals.assists === null ? "—" : number(totals.assists)}
                        </strong>
                        {totalGold !== null && (
                          <span className="mo-team-gold">
                            <MetricIcon metric="gold" />
                            Gold: {number(totalGold)}
                          </span>
                        )}
                        {objectives.join(" · ")}
                      </small>
                    </div>
                    <table className="mo-table">
                      <thead>
                        <tr>
                          <th scope="col">Player</th>
                          <th scope="col">K / D / A</th>
                          <th scope="col">
                            <Cycle
                              label={definition[1]}
                              choices={metrics.map((item) => item[0])}
                              value={metric}
                              onChange={setMetric}
                              name="combat statistic"
                            />
                          </th>
                          <th scope="col">
                            <Cycle
                              label={economy === "gold" ? "Gold" : "Minions"}
                              choices={["gold", "cs"]}
                              value={economy}
                              onChange={setEconomy}
                              name="economy statistic"
                            />
                          </th>
                          <th scope="col">
                            {moment.final
                              ? "Spells, augments & items"
                              : "Observed augments & items"}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {members.map((person) => {
                          const build = byId.get(person.id),
                            amount = metricValue(person),
                            ks = data.ks.players.find((item) => item.participantId === person.id);
                          const minions = value(person, "totalMinionsKilled"),
                            neutral = value(person, "neutralMinionsKilled"),
                            income =
                              economy === "gold"
                                ? value(person, "goldEarned")
                                : minions !== null && neutral !== null
                                  ? minions + neutral
                                  : null;
                          return (
                            <tr key={person.id} className={person.isSelf ? "mo-self" : undefined}>
                              <td>
                                <Nameplate
                                  player={person}
                                  skin={build?.skinId}
                                  selected={selected === person.id}
                                  onSelect={() => setSelected(person.id)}
                                  buttonRef={(button) => {
                                    if (button) playerRefs.current.set(person.id, button);
                                    else playerRefs.current.delete(person.id);
                                  }}
                                />
                              </td>
                              <td className="mo-kda">
                                {number(person.kills)} / {number(person.deaths)} /{" "}
                                {number(person.assists)}
                                {ks && (
                                  <div className="mo-empty">
                                    KS {ks.assessedKills < person.kills ? "≥" : ""}
                                    {number(ks.ks)}
                                  </div>
                                )}
                              </td>
                              <td>
                                {metric === "cc" ? clock(amount) : number(amount)}
                                <div className="mo-bar">
                                  <span
                                    style={{
                                      width: `${Math.max(0, Math.min(100, ((amount ?? 0) / maximum) * 100))}%`,
                                    }}
                                  />
                                </div>
                              </td>
                              <td>{number(income)}</td>
                              <td
                                title={
                                  !moment.final
                                    ? `Inventory: ${moment.inventories.get(person.id) ?? "unavailable"} from recorded build events`
                                    : undefined
                                }
                              >
                                <div className="mo-loadout">
                                  <section className="mo-spells" aria-label="Summoner spells">
                                    {Object.entries(build?.spells.filter(Boolean) ?? []).map(
                                      ([slot, id]) => (
                                        <AssetIcon
                                          key={`${slot}:${id}`}
                                          kind="spells"
                                          id={id}
                                          catalog={catalog}
                                          data={data}
                                        />
                                      ),
                                    )}
                                  </section>
                                  <AugmentSlots
                                    ids={build?.augments}
                                    participantId={person.id}
                                    catalog={catalog}
                                    data={assetData}
                                    time={moment.time}
                                    from={range?.from}
                                  />
                                  <IconList
                                    kind="items"
                                    ids={build?.items}
                                    participantId={person.id}
                                    time={moment.time}
                                    from={range?.from}
                                    catalog={catalog}
                                    data={assetData}
                                  />
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </section>
                );
              })}
            </div>
            {player && (
              <aside className="mo-panel" aria-label={`${player.champion} player details`}>
                <div className="mo-panelhead">
                  <div>
                    <h3>{player.champion}</h3>
                    <p className="mo-muted">{player.summoner}</p>
                    {detail?.role &&
                      !["NONE", "INVALID", "UNKNOWN"].includes(detail.role.toUpperCase()) && (
                        <p className="mo-muted">{detail.role.replaceAll("_", " ")}</p>
                      )}
                  </div>
                  <button ref={closeRef} type="button" className="mo-close" onClick={close}>
                    Close
                  </button>
                </div>
                {onInspectPlayer && (
                  <button type="button" onClick={() => onInspectPlayer(player.id)}>
                    View damage timeline
                  </button>
                )}
                <section>
                  <h4>Summoner spells</h4>
                  <IconList kind="spells" ids={detail?.spells} catalog={catalog} data={data} />
                </section>
                {playerAugments.length > 0 && (
                  <section>
                    <h4>Augments</h4>
                    <AugmentList
                      ids={playerAugments}
                      participantId={player.id}
                      catalog={catalog}
                      data={assetData}
                      time={moment.time}
                      from={range?.from}
                    />
                  </section>
                )}
                {playerEmpowerments.length > 0 && (
                  <section>
                    <h4>Pentakill map empowerments</h4>
                    <AugmentList
                      ids={playerEmpowerments}
                      participantId={player.id}
                      catalog={catalog}
                      data={assetData}
                      time={moment.time}
                      from={range?.from}
                    />
                  </section>
                )}
                {stickerTotals.length > 0 && (
                  <section>
                    <h4>HEARTSTEEL stickers</h4>
                    <ul>
                      {stickerTotals.map((label) => (
                        <li key={label}>{label}</li>
                      ))}
                    </ul>
                  </section>
                )}
                <section>
                  <h4>{moment.final ? "Final inventory" : "Observed inventory"}</h4>
                  <IconList
                    kind="items"
                    ids={detail?.items}
                    inventory
                    participantId={player.id}
                    time={moment.time}
                    from={range?.from}
                    catalog={catalog}
                    data={assetData}
                  />
                </section>
                {earlierItems.length > 0 && (
                  <section>
                    <h4>Earlier items with measured impact</h4>
                    <IconList
                      kind="items"
                      ids={earlierItems}
                      catalog={catalog}
                      data={assetData}
                      participantId={player.id}
                      time={moment.time}
                      from={range?.from}
                      totalsOnly
                    />
                  </section>
                )}
                <section>
                  <h4>Runes</h4>
                  {!detail?.runes?.styles.flatMap((style) => style.selections).length && (
                    <p className="mo-empty">
                      {detail?.runes
                        ? "Rune selections not provided for this match."
                        : "Rune selections unavailable."}
                    </p>
                  )}
                  {detail?.runes?.styles
                    .flatMap((style) => style.selections)
                    .filter((selection) => selection.id > 0)
                    .map((selection) => (
                      <div key={selection.id}>
                        <AssetIcon kind="runes" id={selection.id} catalog={catalog} data={data} />
                        <span>
                          {" "}
                          {catalog?.runes[String(selection.id)]?.name ?? `Rune ${selection.id}`}
                        </span>
                        {selection.values.length > 0 && (
                          <div className="mo-values">
                            Recorded counters: {selection.values.map(number).join(" / ")}
                          </div>
                        )}
                      </div>
                    ))}
                  {detail?.runes?.shards && Object.keys(detail.runes.shards).length > 0 && (
                    <p className="mo-values">
                      Stat shards:{" "}
                      {Object.entries(detail.runes.shards)
                        .map(([key, amount]) => `${key}: ${amount}`)
                        .join(" · ")}
                    </p>
                  )}
                </section>
                <section>
                  <h4>Recorded build events</h4>
                  <ol className="mo-list">
                    {details?.events
                      .filter(
                        (event) =>
                          event.participantId === player.id && event.type !== "ITEM_DESTROYED",
                      )
                      .sort((a, b) => a.time - b.time)
                      .map((event) => (
                        <li
                          key={`${event.time}:${event.type}:${event.itemId}:${event.beforeId}:${event.afterId}:${event.skillSlot}`}
                        >
                          <time>{clock(event.time)}</time>
                          {(event.type ?? "event")
                            .replace(/^ITEM_/, "")
                            .replaceAll("_", " ")
                            .toLowerCase()}
                          {event.itemId
                            ? ` · ${catalog?.items[String(event.itemId)]?.name ?? `Item ${event.itemId}`}`
                            : ""}
                          {event.beforeId || event.afterId
                            ? ` · ${event.beforeId || "—"} → ${event.afterId || "—"}`
                            : ""}
                          {event.skillSlot ? ` · Slot ${event.skillSlot}` : ""}
                        </li>
                      ))}
                  </ol>
                  {!details?.events.some(
                    (event) => event.participantId === player.id && event.type !== "ITEM_DESTROYED",
                  ) && <p className="mo-empty">No build events available.</p>}
                  <p className="mo-values">
                    {moment.final
                      ? "Events are recorded observations; they do not reconstruct final inventory."
                      : "Inventory is reconstructed from recorded build events and may be incomplete."}
                  </p>
                </section>
              </aside>
            )}
          </div>
        ) : (
          <FinalStats
            data={data}
            stats={stats.data ?? originalData.advancedStats}
            atTime={moment.time}
            loading={stats.isLoading}
            error={stats.error?.message}
            onLoad={stats.load}
          />
        )}
      </div>
      {view === "scoreboard" && catalog?.version && (
        <p className="mo-muted mo-meta">
          Item, spell, rune and augment metadata: patch {catalog.version}. Match patch:{" "}
          {details?.match?.patch ?? data.version ?? "unknown"}.
        </p>
      )}
    </section>
  );
}
