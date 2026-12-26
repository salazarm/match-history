import { useId, useMemo, useState } from "react";
import { AnalyzeButton } from "../../components/AnalyzeButton";
import { Portrait } from "../../components/Portrait";
import { clampWindow, TimeWindow } from "../../components/TimeWindow";
import { clock, number, playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import { AbilityDamage } from "./AbilityDamage";
import { ActionAbility } from "./ActionAbility";
import { ActionTimeline, actionInks as inks, type ActionKind as Kind } from "./ActionTimeline";
import { CastTimeline } from "./CastTimeline";
import "./actions.css";

type Hit = {
  id: number;
  time: number;
  source: number;
  target: number;
  amount: number;
  kind: Kind;
};
export function Actions({
  data,
  range,
  participantIds,
  compact = false,
  opponentsOnly = false,
  compactTimelines,
}: {
  data: MatchData;
  range?: TimeRange;
  participantIds?: number[];
  compact?: boolean;
  opponentsOnly?: boolean;
  compactTimelines?: { casts: boolean; hits: boolean };
}) {
  const [local, setLocal] = useState<TimeRange>(range || { from: 0, until: data.duration }),
    [enabled, setEnabled] = useState(() => new Set(data.players.map((p) => p.id))),
    [kinds, setKinds] = useState<Set<Kind>>(new Set(["attack", "spell", "unknown"]));
  const [view, setView] = useState<"hits" | "casts">(!compact && data.casts ? "casts" : "hits");
  const [linkedHits, setLinkedHits] = useState<ReadonlySet<number> | null>(null);
  const [onlyBoomBass, setOnlyBoomBass] = useState(false);
  const [onlyFrozenHeart, setOnlyFrozenHeart] = useState(false);
  const [showAbilityDamage, setShowAbilityDamage] = useState(false);
  const abilityDamageId = useId();
  const showingCasts = !compact && view === "casts";
  const showCasts = compact ? (compactTimelines?.casts ?? false) : showingCasts;
  const showHits = compact ? (compactTimelines?.hits ?? true) : !showingCasts;
  const windowRange = range || local;
  const people = useMemo(
    () =>
      data.players.filter(
        (p) => (!participantIds || participantIds.includes(p.id)) && enabled.has(p.id),
      ),
    [data.players, participantIds, enabled],
  );
  const boomBassHits = useMemo(
    () => new Map(data.casts?.boomBassHits?.map((hit) => [hit.eventIndex, hit])),
    [data.casts?.boomBassHits],
  );
  const frozenHeartHits = useMemo(
    () => new Map(data.casts?.frozenHeartHits?.map((hit) => [hit.eventIndex, hit])),
    [data.casts?.frozenHeartHits],
  );
  const autoAttackStarts = useMemo(
    () => new Map(data.casts?.autoAttackStarts?.map((hit) => [hit.eventIndex, hit])),
    [data.casts?.autoAttackStarts],
  );
  const bigBrainBreaks = useMemo(
    () => new Set(data.casts?.bigBrainBreaks?.map((entry) => entry.eventIndex)),
    [data.casts?.bigBrainBreaks],
  );
  const hits = useMemo(() => {
    const result: Hit[] = [];
    for (const [index, raw] of data.events.entries()) {
      const [time, source, target, amount, , classification] = raw;
      const kind: Kind =
        classification === "attack" ? "attack" : classification === "spell" ? "spell" : "unknown";
      if (
        opponentsOnly &&
        data.players.find((p) => p.id === source)?.team ===
          data.players.find((p) => p.id === target)?.team
      )
        continue;
      result.push({ id: index, time, source, target, amount, kind });
    }
    return result.sort((a, b) => a.time - b.time);
  }, [data, opponentsOnly]);
  const visible = useMemo(
    () =>
      hits.filter(
        (hit) =>
          hit.time >= windowRange.from &&
          hit.time <= windowRange.until &&
          enabled.has(hit.source) &&
          (linkedHits
            ? linkedHits.has(hit.id)
            : onlyBoomBass || onlyFrozenHeart
              ? (!onlyBoomBass || boomBassHits.has(hit.id)) &&
                (!onlyFrozenHeart || frozenHeartHits.has(hit.id))
              : kinds.has(hit.kind)) &&
          (!participantIds || participantIds.includes(hit.source)),
      ),
    [
      hits,
      windowRange.from,
      windowRange.until,
      enabled,
      kinds,
      linkedHits,
      participantIds,
      onlyBoomBass,
      boomBassHits,
      onlyFrozenHeart,
      frozenHeartHits,
    ],
  );
  function toggle(id: number) {
    setEnabled((previous) => {
      const next = new Set(previous);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }
  const name = (id: number) => {
    const p = data.players.find((p) => p.id === id);
    return p ? `${p.champion} · ${p.summoner.split("#")[0]}` : "Unknown";
  };
  if (!compact && !data.events.length && !data.casts?.events.length) {
    return (
      <section className="actions">
        <h2>Replay needed for Actions</h2>
        <p>
          {data.matchId.startsWith("LOCAL_")
            ? "This local replay has no decoded casts or hits."
            : "Download the replay to see individual casts and hits. Timeline samples alone cannot show those events."}
        </p>
        <AnalyzeButton matchId={data.matchId} />
      </section>
    );
  }
  return (
    <section className={`actions ${compact ? "actions-compact" : ""}`}>
      {!compact && (
        <>
          <fieldset className="actions-switch" aria-label="Action timeline view">
            <button
              type="button"
              aria-pressed={showingCasts}
              onClick={() => {
                setView("casts");
              }}
            >
              Casts
            </button>
            <button
              type="button"
              aria-pressed={!showingCasts}
              onClick={() => {
                setView("hits");
                setLinkedHits(null);
              }}
            >
              Hits
            </button>
          </fieldset>
          <div className="actions-legend">
            {[100, 200].map((team) => {
              const members = data.players.filter((p) => Number(p.team) === team);
              return (
                <div key={team}>
                  <label>
                    <input
                      type="checkbox"
                      checked={members.every((p) => enabled.has(p.id))}
                      onChange={() =>
                        setEnabled((previous) => {
                          const next = new Set(previous),
                            all = members.every((p) => next.has(p.id));
                          for (const p of members) all ? next.delete(p.id) : next.add(p.id);
                          return next;
                        })
                      }
                    />
                    {team === 100 ? "Blue" : "Red"} team
                  </label>
                  {members.map((p) => (
                    <label key={p.id} style={{ color: playerColor(p) }}>
                      <input
                        type="checkbox"
                        checked={enabled.has(p.id)}
                        onChange={() => toggle(p.id)}
                      />
                      <Portrait alt="" champion={p.champion} size={24} />
                      {p.champion} · {p.summoner.split("#")[0]}
                    </label>
                  ))}
                </div>
              );
            })}
          </div>
          <TimeWindow
            duration={data.duration}
            value={windowRange}
            onChange={setLocal}
            label="Action timeline interval"
          />
        </>
      )}
      {showCasts && data.casts?.coverage === "mel-radiant-barrage" && (
        <p>Verified casts for this replay cover Mel’s Radiant Barrage.</p>
      )}
      {showCasts && data.casts?.coverage === "verified-abilities" && (
        <p>Showing abilities verified against replay cast totals.</p>
      )}
      {showCasts && (
        <CastTimeline
          data={data}
          players={people}
          range={windowRange}
          compact={compact}
          onZoom={range ? undefined : (next) => setLocal(clampWindow(next, data.duration))}
          onShowHits={
            compact && !showHits
              ? undefined
              : (indices) => {
                  const times = indices.flatMap((index) => {
                    const hit = data.events[index];
                    return hit ? [hit[0]] : [];
                  });
                  setLinkedHits(new Set(indices));
                  setLocal(
                    clampWindow(
                      {
                        from: Math.min(windowRange.from, ...times),
                        until: Math.max(windowRange.until, ...times),
                      },
                      data.duration,
                    ),
                  );
                  setView("hits");
                }
          }
        />
      )}
      {showHits && (
        <>
          {!compact && (
            <p className="feature-muted">Damage recorded from attacks and spell effects.</p>
          )}
          <div className="actions-filters">
            {linkedHits ? (
              <button
                className="cast-quiet-button"
                type="button"
                onClick={() => setLinkedHits(null)}
              >
                Clear linked hits
              </button>
            ) : (
              (["attack", "spell", "unknown"] satisfies Kind[]).map((kind) => (
                <label key={kind} style={{ color: inks[kind] }}>
                  <input
                    type="checkbox"
                    checked={kinds.has(kind)}
                    onChange={() =>
                      setKinds((previous) => {
                        const next = new Set(previous);
                        next.has(kind) ? next.delete(kind) : next.add(kind);
                        return next;
                      })
                    }
                  />
                  {kind === "attack"
                    ? "Attacks"
                    : kind === "spell"
                      ? "Spell effects"
                      : "Unclassified"}
                </label>
              ))
            )}
            {!compact && !linkedHits && boomBassHits.size > 0 && (
              <label>
                <input
                  type="checkbox"
                  checked={onlyBoomBass}
                  onChange={(event) => {
                    setOnlyBoomBass(event.currentTarget.checked);
                  }}
                />
                Boom and Bass only
              </label>
            )}
            {!compact && !linkedHits && frozenHeartHits.size > 0 && (
              <label>
                <input
                  type="checkbox"
                  checked={onlyFrozenHeart}
                  onChange={(event) => {
                    setOnlyFrozenHeart(event.currentTarget.checked);
                  }}
                />
                Frozen Heart active
              </label>
            )}
            <span>
              {number(visible.length)} {linkedHits ? "linked hit" : "instance"}
              {visible.length === 1 ? "" : "s"} · {clock(windowRange.from)}–
              {clock(windowRange.until)}
            </span>
            {!compact && (
              <button
                className="cast-quiet-button"
                type="button"
                aria-expanded={showAbilityDamage}
                aria-controls={abilityDamageId}
                onClick={() => setShowAbilityDamage((open) => !open)}
              >
                Ability damage
              </button>
            )}
          </div>
          <ActionTimeline
            people={people}
            visible={visible}
            windowRange={windowRange}
            duration={data.duration}
            compact={compact}
            eventLabel="damage instances"
            onRangeChange={range ? undefined : setLocal}
            renderEvent={(hit) => {
              const boom = boomBassHits.get(hit.id);
              const frozenHeart = frozenHeartHits.get(hit.id);
              const timing = autoAttackStarts.get(hit.id);
              const start = timing?.start;
              const release = timing?.estimatedRelease;
              return (
                <div key={hit.id}>
                  {clock(hit.time)} · {name(hit.source)} → {name(hit.target)} · {number(hit.amount)}{" "}
                  damage
                  <small>
                    <ActionAbility
                      champion={data.players.find((player) => player.id === hit.source)?.champion}
                      effect={data.events[hit.id]?.[6] ?? undefined}
                      fallback={hit.kind === "attack" ? "Basic attack" : "Unidentified hit"}
                    />
                  </small>
                  {boom && (
                    <small>
                      The Boom and the Bass
                      {boom.attackSpeedPercent &&
                        ` · Observed attack speed ${boom.attackSpeedPercent[0]}% → ${boom.attackSpeedPercent[1]}% of base`}
                    </small>
                  )}
                  {bigBrainBreaks.has(hit.id) && <small>Big Brain shield broke</small>}
                  {boom?.estimatedWindupTicksSaved !== undefined && (
                    <small>
                      Estimated windup saved{" "}
                      {number(Math.round((boom.estimatedWindupTicksSaved * 1000) / 30))} ms
                    </small>
                  )}
                  {start !== undefined && start <= hit.time && (
                    <small>
                      Start to impact {number(Math.round((hit.time - start) * 1000))} ms
                    </small>
                  )}
                  {start !== undefined && release !== undefined && (
                    <small>
                      Estimated windup {number(Math.round((release - start) * 1000))} ms · Estimated
                      flight {number(Math.round((hit.time - release) * 1000))} ms
                    </small>
                  )}
                  {frozenHeart && (
                    <small>
                      Frozen Heart active{" "}
                      {start !== undefined &&
                      frozenHeart.auraStart !== undefined &&
                      frozenHeart.auraStart < start
                        ? "from start to impact"
                        : "at impact"}{" "}
                      · {name(frozenHeart.itemOwnerId)}
                    </small>
                  )}
                  {frozenHeart?.estimatedWindupTicksAdded !== undefined && (
                    <small>
                      Estimated Frozen Heart windup delay{" "}
                      {number(Math.round((frozenHeart.estimatedWindupTicksAdded * 1000) / 30))} ms
                    </small>
                  )}
                </div>
              );
            }}
          />
          {!compact && (
            <div id={abilityDamageId} hidden={!showAbilityDamage}>
              {showAbilityDamage && (
                <AbilityDamage
                  events={data.events}
                  augmentDamage={data.augmentDamage}
                  itemDamage={data.itemDamage}
                  indices={visible.map((hit) => hit.id)}
                  players={people}
                />
              )}
            </div>
          )}
          {people.length === 0 && <p>Select a player to see their timeline.</p>}
        </>
      )}
    </section>
  );
}
