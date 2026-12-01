import { useId, useState } from "react";
import { Portrait } from "../../components/Portrait";
import {
  RIOT_HASTE_UNVERIFIED,
  unverifiedChampionAttributes,
} from "../../domain/attributeEvidence";
import { clock } from "../../domain/format";
import type { AdvancedStats, MatchData, Player } from "../../domain/model";
import "./final-stats.css";

type Attribute = {
  key: string;
  label: string;
  short: string;
  group: "Offense" | "Defense" | "Utility";
  primary?: boolean;
};
export const championAttributes: Attribute[] = [
  { key: "attackDamage", label: "Attack damage", short: "AD", group: "Offense", primary: true },
  { key: "abilityPower", label: "Ability power", short: "AP", group: "Offense", primary: true },
  {
    key: "attackSpeed",
    label: "Attack speed, recorded value",
    short: "Atk speed",
    group: "Offense",
  },
  { key: "attackRange", label: "Attack range", short: "Range", group: "Offense" },
  {
    key: "critChance",
    label: "Critical strike chance, recorded value",
    short: "Crit",
    group: "Offense",
  },
  {
    key: "critDamage",
    label: "Critical strike damage, recorded value",
    short: "Crit dmg",
    group: "Offense",
  },
  { key: "armorPen", label: "Flat armor penetration", short: "Armor pen", group: "Offense" },
  {
    key: "armorPenPercent",
    label: "Armor penetration, recorded percentage value",
    short: "Armor pen %",
    group: "Offense",
  },
  {
    key: "bonusArmorPenPercent",
    label: "Bonus armor penetration, recorded percentage value",
    short: "Bonus armor pen",
    group: "Offense",
  },
  { key: "magicPen", label: "Flat magic penetration", short: "Magic pen", group: "Offense" },
  {
    key: "magicPenPercent",
    label: "Magic penetration, recorded percentage value",
    short: "Magic pen %",
    group: "Offense",
  },
  {
    key: "bonusMagicPenPercent",
    label: "Bonus magic penetration, recorded percentage value",
    short: "Bonus magic pen",
    group: "Offense",
  },
  { key: "lifesteal", label: "Life steal, recorded value", short: "Life steal", group: "Offense" },
  { key: "omnivamp", label: "Omnivamp, recorded value", short: "Omnivamp", group: "Offense" },
  { key: "spellVamp", label: "Spell vamp, recorded value", short: "Spell vamp", group: "Offense" },
  {
    key: "physicalVamp",
    label: "Physical vamp, recorded value",
    short: "Physical vamp",
    group: "Offense",
  },
  { key: "armor", label: "Armor", short: "Armor", group: "Defense", primary: true },
  { key: "magicResist", label: "Magic resistance", short: "MR", group: "Defense", primary: true },
  { key: "healthMax", label: "Maximum health", short: "Max HP", group: "Defense", primary: true },
  {
    key: "health",
    label: "Current health at the last observation",
    short: "Health",
    group: "Defense",
  },
  {
    key: "healthRegen",
    label: "Health regeneration, recorded value",
    short: "HP regen",
    group: "Defense",
  },
  {
    key: "ccReduction",
    label: "Crowd control reduction, recorded value",
    short: "Tenacity",
    group: "Defense",
  },
  { key: "abilityHaste", label: "Ability haste", short: "AH", group: "Utility", primary: true },
  {
    key: "movementSpeed",
    label: "Movement speed",
    short: "Move speed",
    group: "Utility",
    primary: true,
  },
  {
    key: "powerMax",
    label: "Maximum resource",
    short: "Max resource",
    group: "Utility",
    primary: true,
  },
  {
    key: "power",
    label: "Current resource at the last observation",
    short: "Resource",
    group: "Utility",
  },
  {
    key: "powerRegen",
    label: "Resource regeneration, recorded value",
    short: "Resource regen",
    group: "Utility",
  },
  {
    key: "cooldownReduction",
    label: "Cooldown reduction, recorded value",
    short: "CDR",
    group: "Utility",
  },
  { key: "level", label: "Champion level", short: "Level", group: "Utility" },
  { key: "xp", label: "Experience", short: "XP", group: "Utility" },
];
export type AttributeObservation = { value: number; time: number };
export type ChampionAttributeRow = {
  player: Player;
  values: Map<string, AttributeObservation>;
  unverified: ReadonlySet<string>;
  from: number | null;
  until: number | null;
};
type AttributeIndex = {
  players: Map<number, Map<string, AttributeObservation[]>>;
  unverified: ReadonlySet<string>;
};
const attributeKeys = new Set(championAttributes.map((attribute) => attribute.key));
const statIndexes = new WeakMap<AdvancedStats, Map<number, AttributeIndex>>();
function indexAttributes(stats: AdvancedStats | undefined, duration: number): AttributeIndex {
  if (!stats) return { players: new Map(), unverified: new Set() };
  let durations = statIndexes.get(stats);
  const cached = durations?.get(duration);
  if (cached) return cached;
  const index: AttributeIndex = {
    players: new Map(),
    unverified: unverifiedChampionAttributes(stats, duration),
  };
  const snapshots = stats.snapshots
    .filter(
      (snapshot) =>
        Number.isFinite(snapshot.time) && snapshot.time >= 0 && snapshot.time <= duration,
    )
    .toSorted((a, b) => a.time - b.time);
  for (const snapshot of snapshots) {
    for (const player of snapshot.players) {
      const fields = index.players.get(player.id) ?? new Map<string, AttributeObservation[]>();
      index.players.set(player.id, fields);
      for (const [key, value] of Object.entries(player.values)) {
        if (
          !attributeKeys.has(key) ||
          index.unverified.has(key) ||
          typeof value !== "number" ||
          !Number.isFinite(value)
        )
          continue;
        const readings = fields.get(key) ?? [];
        readings.push({ value, time: snapshot.time });
        fields.set(key, readings);
      }
    }
  }
  if (!durations) {
    durations = new Map();
    statIndexes.set(stats, durations);
  }
  durations.set(duration, index);
  return index;
}
function attributeAt(readings: AttributeObservation[], time: number) {
  let low = 0,
    high = readings.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    const reading = readings[middle];
    if (reading && reading.time <= time) low = middle + 1;
    else high = middle;
  }
  return readings[low - 1];
}
export function finalChampionStats(
  data: MatchData,
  stats?: AdvancedStats,
  atTime = data.duration,
): ChampionAttributeRow[] {
  const index = indexAttributes(stats ?? data.advancedStats, data.duration);
  const cutoff = Math.min(data.duration, Math.max(0, atTime));
  return [...data.players]
    .sort((a, b) => Number(a.team) - Number(b.team))
    .map((player) => {
      const values = new Map<string, AttributeObservation>();
      for (const [key, readings] of index.players.get(player.id) ?? []) {
        const reading = attributeAt(readings, cutoff);
        if (reading) values.set(key, reading);
      }
      const times = [...values.values()].map((observation) => observation.time);
      return {
        player,
        values,
        unverified: index.unverified,
        from: times.length ? Math.min(...times) : null,
        until: times.length ? Math.max(...times) : null,
      };
    });
}
const format = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 2 });
function observationSource(
  player: Player,
  attribute: Attribute,
  observation: AttributeObservation | undefined,
  duration: number,
  unverified = false,
) {
  if (unverified) return `${player.champion} · ${attribute.label}: ${RIOT_HASTE_UNVERIFIED}`;
  if (!observation) return `${player.champion} · ${attribute.label}: no recorded observation.`;
  return `${player.champion} · ${attribute.label}: ${format(observation.value)}. Recorded at ${clock(observation.time)}; match ended at ${clock(duration)}. This is a recorded observation, not an interpolated match-end value.`;
}
export function FinalStats({
  data,
  stats,
  loading,
  error,
  onLoad,
  atTime,
}: {
  data: MatchData;
  stats?: AdvancedStats;
  loading?: boolean;
  error?: string;
  onLoad?: () => void;
  atTime?: number;
}) {
  const time = atTime ?? data.duration;
  const [more, setMore] = useState(false);
  const tableId = useId();
  const [inspected, setInspected] = useState<{ playerId: number; key: string } | null>(null);
  const rows = finalChampionStats(data, stats, time);
  const observed = new Set(rows.flatMap((row) => [...row.values.keys()]));
  const additional = championAttributes.filter(
    (attribute) => !attribute.primary && observed.has(attribute.key),
  );
  const columns = championAttributes.filter(
    (attribute) => attribute.primary || (more && observed.has(attribute.key)),
  );
  const groups = ["Offense", "Defense", "Utility"].map((name) => ({
    name,
    columns: columns.filter((attribute) => attribute.group === name),
  }));
  const selectedRow = rows.find((row) => row.player.id === inspected?.playerId),
    selectedAttribute = championAttributes.find((attribute) => attribute.key === inspected?.key);
  const source =
    selectedRow && selectedAttribute
      ? observationSource(
          selectedRow.player,
          selectedAttribute,
          selectedRow.values.get(selectedAttribute.key),
          data.duration,
          selectedRow.unverified.has(selectedAttribute.key),
        )
      : "Point to or focus a value to see its actual observation time.";
  const haveValues = rows.some((row) => row.values.size > 0);
  return (
    <section className="mo-final" aria-label="Final champion statistics">
      <div className="mo-final-intro">
        <div>
          <p>
            {time < data.duration
              ? `Champion attributes recorded through ${clock(time)}.`
              : "Latest recorded champion attributes for every player."}
          </p>
          <small>
            Match ended at {clock(data.duration)}. Observations may be earlier; missing values are
            shown as —.
          </small>
        </div>
        <div className="mo-final-actions">
          {additional.length > 0 && (
            <button
              type="button"
              aria-expanded={more}
              aria-controls={tableId}
              onClick={() => setMore((value) => !value)}
            >
              {more ? "Essential attributes" : `More attributes (${additional.length})`}
            </button>
          )}
          {onLoad && (
            <button type="button" disabled={loading} onClick={onLoad}>
              {loading ? "Loading…" : haveValues ? "Refresh observations" : "Load observations"}
            </button>
          )}
        </div>
      </div>
      {loading && (
        <p className="mo-muted" role="status">
          Loading recorded champion attributes…
        </p>
      )}
      {error && (
        <p className="mo-error" role="status">
          {error}
        </p>
      )}
      {!haveValues && !loading && (
        <p className="mo-final-empty">
          No champion attribute observations have been recorded for this match. Match totals are not
          used to invent these values.
        </p>
      )}
      <div className="mo-final-source" role="note" aria-label="Champion attribute source">
        {source}
      </div>
      <section className="mo-final-scroll" aria-label="Champion attribute comparison">
        <table id={tableId} className="mo-final-table">
          <caption>
            {more
              ? "Additional observed attributes are included. Scroll horizontally to compare every column."
              : "Champion attributes grouped by team. Values use each attribute’s latest recorded observation."}
          </caption>
          <thead>
            <tr>
              <th rowSpan={2} scope="col" className="mo-final-name-heading">
                Champion
              </th>
              {groups.map((group) => (
                <th key={group.name} colSpan={group.columns.length} scope="colgroup">
                  {group.name}
                </th>
              ))}
              <th rowSpan={2} scope="col" className="mo-final-observed">
                Observed
              </th>
            </tr>
            <tr>
              {columns.map((attribute) => (
                <th key={attribute.key} scope="col">
                  <abbr title={attribute.label}>{attribute.short}</abbr>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[...new Set(rows.map((row) => row.player.team))].map((team) => (
              <TeamRows
                key={team}
                team={team}
                rows={rows.filter((row) => row.player.team === team)}
                columns={columns}
                duration={data.duration}
                inspect={(playerId, key) => setInspected({ playerId, key })}
              />
            ))}
          </tbody>
        </table>
      </section>
    </section>
  );
}
function TeamRows({
  team,
  rows,
  columns,
  duration,
  inspect,
}: {
  team: string;
  rows: ChampionAttributeRow[];
  columns: Attribute[];
  duration: number;
  inspect: (playerId: number, key: string) => void;
}) {
  return (
    <>
      <tr className={`mo-final-team mo-final-team-${team}`}>
        <th colSpan={columns.length + 2} scope="rowgroup">
          {team === "100" ? "Blue team" : team === "200" ? "Red team" : `Team ${team}`}
        </th>
      </tr>
      {rows.map(({ player, values, unverified, from, until }) => (
        <tr key={player.id} className={player.isSelf ? "mo-final-self" : undefined}>
          <th scope="row">
            <div className="mo-final-player">
              <Portrait champion={player.champion} size={28} isSelf={player.isSelf} />
              <span>
                <strong>{player.champion}</strong>
                <small>
                  {player.summoner}
                  {player.isSelf ? " · You" : ""}
                </small>
              </span>
            </div>
          </th>
          {columns.map((attribute) => {
            const value = values.get(attribute.key),
              description = observationSource(
                player,
                attribute,
                value,
                duration,
                unverified.has(attribute.key),
              );
            return (
              <td key={attribute.key}>
                <button
                  type="button"
                  className={`mo-final-value${value ? "" : " mo-final-missing"}`}
                  aria-label={description}
                  title={description}
                  onFocus={() => inspect(player.id, attribute.key)}
                  onMouseEnter={() => inspect(player.id, attribute.key)}
                  onClick={() => inspect(player.id, attribute.key)}
                >
                  {value ? format(value.value) : "—"}
                </button>
              </td>
            );
          })}
          <td
            className="mo-final-observed"
            title={
              from === null || until === null
                ? "No attribute observations"
                : `Attribute observations range from ${clock(from)} to ${clock(until)}. Each value retains its own timestamp.`
            }
          >
            {until === null
              ? "—"
              : from !== null && from !== until
                ? `${clock(from)}–${clock(until)}`
                : clock(until)}
          </td>
        </tr>
      ))}
    </>
  );
}
