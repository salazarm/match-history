import { useEffect, useMemo, useRef, useState } from "react";
import { castEvidence } from "../../domain/castEvidence";
import { clock, number, playerColor } from "../../domain/format";
import type { MatchData, TimeRange } from "../../domain/model";
import { ActionAbility } from "./ActionAbility";
import { ActionTimeline } from "./ActionTimeline";

type Player = MatchData["players"][number];

export function CastTimeline({
  data,
  players,
  range,
  compact = false,
  onZoom,
  onShowHits,
}: {
  data: MatchData;
  players: Player[];
  range: TimeRange;
  compact?: boolean;
  onZoom?: (range: TimeRange) => void;
  onShowHits?: (indices: number[]) => void;
}) {
  const [selectedId, setSelectedId] = useState<string>();
  const [onlyLinked, setOnlyLinked] = useState(false);
  const view = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const roster = useMemo(
    () => new Map(data.players.map((player) => [player.id, player])),
    [data.players],
  );
  const casts = useMemo(() => {
    const activePlayers = new Set(players.map((player) => player.id));
    return (data.casts?.events ?? [])
      .filter(
        (cast) =>
          cast.time >= range.from &&
          cast.time <= range.until &&
          activePlayers.has(cast.participantId),
      )
      .map((cast) => {
        const { hits, effects, projectileCollision, targetReveal, landed } = castEvidence(
          cast,
          data.events,
          data.casts?.crowdControl,
        );
        return {
          ...cast,
          source: cast.participantId,
          kind: "spell" as const,
          linked: hits,
          effects,
          projectileCollision,
          targetReveal,
          landed,
        };
      })
      .sort((a, b) => a.time - b.time);
  }, [data.casts, data.events, players, range.from, range.until]);
  const hitCount = casts.filter((cast) => cast.landed).length;
  const visible = onlyLinked ? casts.filter((cast) => cast.landed) : casts;
  const selected = visible.find((cast) => cast.id === selectedId);
  function dismiss() {
    setSelectedId(undefined);
    trigger.current?.focus();
  }

  useEffect(() => {
    if (!selected) return;
    const host = view.current;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape" && host?.contains(document.activeElement)) {
        event.stopPropagation();
        setSelectedId(undefined);
        trigger.current?.focus();
      }
    }
    host?.addEventListener("keydown", closeOnEscape);
    return () => host?.removeEventListener("keydown", closeOnEscape);
  }, [selected]);

  if (!data.casts) {
    return <p className="cast-empty">Cast data is unavailable for this replay.</p>;
  }

  const selectedPlayer = selected ? roster.get(selected.participantId) : undefined;
  const impact = selected?.projectileCollision ?? selected?.targetReveal;
  const impactTarget = impact ? roster.get(impact.targetId) : undefined;
  return (
    <div className="cast-view" ref={view}>
      <header className="cast-toolbar">
        <p>
          {number(casts.length)} recorded {casts.length === 1 ? "cast" : "casts"}
        </p>
        {(hitCount > 0 || onlyLinked) && (
          <label>
            <input
              type="checkbox"
              checked={onlyLinked}
              onChange={(event) => {
                setOnlyLinked(event.currentTarget.checked);
              }}
            />
            Confirmed hits only
          </label>
        )}
        {onZoom && (range.from > 0 || range.until < data.duration) && (
          <button
            className="cast-quiet-button"
            type="button"
            onClick={() => onZoom({ from: 0, until: data.duration })}
          >
            Full match
          </button>
        )}
      </header>
      {visible.length === 0 ? (
        <p className="cast-empty">
          {players.length === 0
            ? "Select a player to see their timeline."
            : onlyLinked
              ? "No confirmed hits in this time window."
              : "No recorded casts in this time window."}
        </p>
      ) : (
        <>
          <ActionTimeline
            people={players}
            visible={visible}
            windowRange={range}
            duration={data.duration}
            compact={compact}
            eventLabel="casts"
            onRangeChange={onZoom}
            selectedEvent={selected}
            onSelect={(cast, canvas) => {
              trigger.current = canvas;
              setSelectedId(cast.id);
            }}
            renderEvent={(cast) => (
              <div key={cast.id}>
                {clock(cast.time)} ·{" "}
                <ActionAbility
                  champion={roster.get(cast.participantId)?.champion}
                  name={cast.ability}
                  fallback="Unidentified cast"
                />
                <small>
                  {cast.landed
                    ? "Hit confirmed"
                    : cast.outcome === "missed"
                      ? "Missed"
                      : cast.outcome === "non-champion"
                        ? "Hit a non-champion"
                        : "Outcome unknown"}
                </small>
              </div>
            )}
          />
          {selected && (
            <aside className="cast-inspector" aria-label="Cast details">
              <div className="cast-inspector-heading">
                <div>
                  <h3>
                    <ActionAbility
                      champion={selectedPlayer?.champion}
                      name={selected.ability}
                      fallback="Unidentified cast"
                    />
                  </h3>
                  <div className="feature-muted">
                    {selectedPlayer?.champion ?? "Unknown player"} · {clock(selected.time)}
                  </div>
                </div>
                <button className="cast-quiet-button" type="button" onClick={dismiss}>
                  Close details
                </button>
              </div>
              {!selected.landed && (
                <p>
                  {selected.outcome === "missed"
                    ? selected.projectileFlightSeconds === undefined
                      ? "Missed"
                      : `Projectile expired at full range · ${selected.projectileFlightSeconds.toFixed(2)}s flight`
                    : selected.outcome === "non-champion"
                      ? "Projectile hit a non-champion target."
                      : selected.echoCast
                        ? "Original cast outcome unknown"
                        : "Outcome unknown"}
                </p>
              )}
              {selected.chargeSeconds !== undefined && (
                <p>Charged for {selected.chargeSeconds.toFixed(2)}s</p>
              )}
              {selected.cooldownRefundSeconds !== undefined && (
                <p title="Reconstructed from spell rank, ability haste, and the resumed cooldown timer">
                  Cooldown refunded {number(selected.cooldownRefundSeconds)}s
                </p>
              )}
              {(selected.landed || selected.outcome === "non-champion") &&
                selected.projectileFlightSeconds !== undefined && (
                  <p>Projectile flight {selected.projectileFlightSeconds.toFixed(2)}s</p>
                )}
              {selected.projectileTravelUnits !== undefined && selected.outcome !== "missed" && (
                <p title="Estimated from projectile flight time and missile speed">
                  Estimated travel{" "}
                  {selected.projectileTravelUnits < 100
                    ? "under 100"
                    : number(Math.round(selected.projectileTravelUnits / 100) * 100)}{" "}
                  units
                </p>
              )}
              {selected.projectileParameters && (
                <p>
                  Projectile speed {number(selected.projectileParameters.speedUnitsPerSecond)}{" "}
                  units/s · Range {number(selected.projectileParameters.rangeUnits)} units
                </p>
              )}
              {selected.echoCast && (
                <>
                  <p>
                    {selected.echoCast.kind === "volley"
                      ? `Echo Cast volley launched ${selected.echoCast.delayFromLaunch.toFixed(2)}s after the original.`
                      : selected.echoCast.kind === "area-activation"
                        ? "Echo Cast clone observed. Champion damage could not be verified."
                        : `${selected.echoCast.kind === "inferred-area" ? "Inferred Echo Cast hit" : "Echo Cast hit"} ${(selected.echoCast.time - selected.time).toFixed(2)}s after the original cast.`}
                  </p>
                  {selected.echoCast.damage.length > 0 && (
                    <p>
                      {number(selected.echoCast.damage.reduce((sum, hit) => sum + hit.amount, 0))}{" "}
                      {selected.echoCast.kind === "inferred-area" ? "inferred" : "recorded"} clone
                      champion damage
                    </p>
                  )}
                  {selected.echoCast.kind === "volley" &&
                    !!selected.echoCast.secondaryDamage?.length && (
                      <p>
                        {number(
                          selected.echoCast.secondaryDamage.reduce(
                            (sum, hit) => sum + hit.amount,
                            0,
                          ),
                        )}{" "}
                        secondary clone damage
                      </p>
                    )}
                  {selected.echoCast.kind === "volley" &&
                    !!selected.echoCast.ludensDamage?.length && (
                      <p>
                        {number(
                          selected.echoCast.ludensDamage.reduce((sum, hit) => sum + hit.amount, 0),
                        )}{" "}
                        Luden’s Echo damage triggered by the clone
                      </p>
                    )}
                  {selected.echoCast.kind === "volley" &&
                    !!selected.echoCast.ludensPrimaryDamage?.length && (
                      <p>
                        {number(
                          selected.echoCast.ludensPrimaryDamage.reduce(
                            (sum, hit) => sum + hit.amount,
                            0,
                          ),
                        )}{" "}
                        inferred Luden’s Echo primary-target damage
                      </p>
                    )}
                  {selected.echoCast.kind === "inferred-area" &&
                    !!selected.echoCast.hemorrhageDamage?.length && (
                      <p>
                        {number(
                          selected.echoCast.hemorrhageDamage.reduce(
                            (sum, hit) => sum + hit.amount,
                            0,
                          ),
                        )}{" "}
                        recorded clone Hemorrhage damage
                      </p>
                    )}
                </>
              )}
              {impact && (
                <p>
                  {selected.projectileCollision ? "Projectile hit" : "Zap! revealed"}{" "}
                  <span style={{ color: impactTarget ? playerColor(impactTarget) : undefined }}>
                    {impactTarget?.champion ?? "Unknown target"}
                  </span>
                </p>
              )}
              {selected.effects.length > 0 && (
                <ul aria-label="Linked crowd control">
                  {selected.effects.map(({ index, effect }) => {
                    const victim = roster.get(effect.targetId);
                    return (
                      <li key={index}>
                        <span style={{ color: victim ? playerColor(victim) : undefined }}>
                          {victim?.champion ?? "Unknown target"}
                        </span>
                        <span>
                          {
                            {
                              root: "Rooted",
                              charm: "Charmed",
                              knockup: "Knocked up",
                              stun: "Stunned",
                              slow: "Slowed",
                              hook: "Hooked",
                            }[effect.kind]
                          }{" "}
                          for {(effect.end - effect.start).toFixed(2)}s
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
              {selected.linked.length > 0 && (
                <>
                  <p>
                    {number(selected.linked.reduce((total, { event }) => total + event[3], 0))}{" "}
                    linked damage
                  </p>
                  <ul aria-label="Linked damage events">
                    {selected.linked.map(({ index, event: [time, , target, amount] }) => {
                      const victim = roster.get(target);
                      return (
                        <li key={index}>
                          <span style={{ color: victim ? playerColor(victim) : undefined }}>
                            {victim?.champion ?? "Unknown target"}
                          </span>
                          <span>
                            +{(time - selected.time).toFixed(2)}s · {number(amount)} damage
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                  {onShowHits && (
                    <button
                      className="cast-quiet-button"
                      type="button"
                      onClick={() => onShowHits(selected.linked.map(({ index }) => index))}
                    >
                      Show linked hits
                    </button>
                  )}
                </>
              )}
            </aside>
          )}
        </>
      )}
    </div>
  );
}
