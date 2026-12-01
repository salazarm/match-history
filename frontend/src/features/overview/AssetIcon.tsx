import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Catalog, MatchData } from "../../domain/model";

export type AssetKind = "items" | "spells" | "augments" | "runes";
export type TooltipStatistic = { label: string; value: string; detail: string };
const clock = (time: number) =>
  `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, "0")}`;
export function assetStatistics(
  data: MatchData,
  kind: AssetKind,
  id: number,
  participantId?: number,
): TooltipStatistic[] {
  if (participantId === undefined || !["items", "augments"].includes(kind)) return [];
  const tracker =
    kind === "augments"
      ? data.augmentTrackers?.players
          .find((player) => player.participantId === participantId)
          ?.augments.find((augment) => augment.augmentId === id)
      : data.itemTrackers?.players
          .find((player) => player.participantId === participantId)
          ?.items.find((item) => item.itemId === id);
  const metrics = tracker?.metrics ?? [],
    statistics: TooltipStatistic[] = [];
  for (const metric of metrics) {
    if (metric.value === null || !Number.isFinite(metric.value)) continue;
    const scope =
      metric.scope === "enemy-champions"
        ? "Enemy champions"
        : metric.scope === "all-targets"
          ? "All targets"
          : metric.scope === "champions"
            ? "Champions"
            : "Targets not specified by Riot";
    statistics.push({
      label: metric.label || "Recorded counter",
      value:
        metric.value.toLocaleString(undefined, {
          maximumFractionDigits: Number.isInteger(metric.decimals)
            ? Math.max(0, Math.min(6, metric.decimals ?? 2))
            : 2,
        }) + (metric.unit === "percent" ? "%" : ""),
      detail: `${metric.source === "recorded-quest-progress" ? "Recorded quest progress" : "Recorded"}${metric.observationScope === "previous-instance" ? " · Last observed before augment reset" : ""}${metric.lastObservedAt !== null && metric.lastObservedAt !== undefined ? ` · ${metric.aggregation === "max-observed" ? "Peak observed" : metric.observationScope === "previous-instance" ? "At" : "Last observed"} ${clock(metric.lastObservedAt)}` : ""} · ${scope}`,
    });
  }
  const effect =
    kind === "augments"
      ? data.augmentDamage?.players
          .find((player) => player.participantId === participantId)
          ?.augments.find((augment) => augment.augmentId === id)
      : undefined;
  if (
    !metrics.some(
      (metric) =>
        metric.kind === "damage-dealt" && metric.value !== null && Number.isFinite(metric.value),
    ) &&
    effect?.damage !== null &&
    effect?.damage !== undefined
  ) {
    statistics.push({
      label: effect.metric === "associated" ? "Associated effect damage" : "Direct effect damage",
      value: Math.floor(effect.damage).toLocaleString(),
      detail: `Reconstructed · ${effect.instances ?? 0} identified hits on enemy champions${effect.metric === "associated" ? " · Full damage of associated effects; extra damage added is not isolated." : ""}`,
    });
  }
  if (kind === "augments") {
    const bonus = data.augmentStatBonuses?.players.find(
      (player) => player.participantId === participantId && player.augmentId === id,
    );
    for (const metric of bonus?.metrics ?? [])
      statistics.push({
        label: metric.label,
        value:
          metric.value.toLocaleString(undefined, { maximumFractionDigits: 2 }) +
          (metric.unit === "percent" ? "%" : ""),
        detail: `Calculated peak observed at ${clock(metric.observedAt)} · ${metric.sampleCount} ${metric.source === "calculated-from-recorded-replay-attributes" ? "replay updates" : "recorded observations"} after acquisition`,
      });
  }
  return statistics;
}
export function AssetIcon({
  kind,
  id,
  catalog,
  data,
  participantId,
}: {
  kind: AssetKind;
  id: number;
  catalog?: Catalog;
  data: MatchData;
  participantId?: number;
}) {
  const entry = catalog?.[kind][String(id)],
    name = entry?.name ?? `${kind.slice(0, -1)} ${id}`;
  const anchor = useRef<HTMLButtonElement>(null),
    tooltip = useRef<HTMLDivElement>(null),
    tooltipId = useId();
  const [open, setOpen] = useState(false),
    [failed, setFailed] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0 });
  const statistics = assetStatistics(data, kind, id, participantId);
  const player = data.players.find((person) => person.id === participantId);
  const show = () => {
    const rect = anchor.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      left: Math.max(12, Math.min(rect.left, window.innerWidth - 372)),
      top: rect.bottom + 8,
    });
    setOpen(true);
  };
  useLayoutEffect(() => {
    if (!open) return;
    const anchorBounds = anchor.current?.getBoundingClientRect(),
      tooltipBounds = tooltip.current?.getBoundingClientRect();
    if (!anchorBounds || !tooltipBounds) return;
    const preferredTop =
      anchorBounds.bottom + tooltipBounds.height + 8 <= window.innerHeight
        ? anchorBounds.bottom + 8
        : anchorBounds.top - tooltipBounds.height - 8;
    setPosition({
      left: Math.max(12, Math.min(anchorBounds.left, window.innerWidth - tooltipBounds.width - 12)),
      top: Math.max(12, Math.min(preferredTop, window.innerHeight - tooltipBounds.height - 12)),
    });
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    window.addEventListener("keydown", onEscape);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
      window.removeEventListener("keydown", onEscape);
    };
  }, [open]);
  const icon =
    entry?.icon && (entry.icon.startsWith("/assets/") || entry.icon.startsWith("assets/"))
      ? entry.icon.startsWith("/")
        ? entry.icon
        : `/${entry.icon}`
      : null;
  return (
    <>
      <button
        type="button"
        ref={anchor}
        className={`mo-icon${kind === "augments" && entry?.rarity ? ` mo-augment-${entry.rarity}` : ""}`}
        aria-label={name}
        aria-describedby={open ? tooltipId : undefined}
        onMouseEnter={show}
        onMouseLeave={() => setOpen(false)}
        onFocus={show}
        onBlur={() => setOpen(false)}
        onClick={() => (open ? setOpen(false) : show())}
      >
        {icon && !failed ? <img src={icon} alt="" onError={() => setFailed(true)} /> : id}
      </button>
      {open &&
        createPortal(
          <div
            ref={tooltip}
            id={tooltipId}
            className="mo-asset-tooltip"
            role="tooltip"
            style={{
              left: position.left,
              top: position.top,
            }}
          >
            <div className="mo-tooltip-heading">
              {icon && !failed && <img src={icon} alt="" />}
              <strong>{name}</strong>
            </div>
            {entry?.description && <p>{entry.description}</p>}
            {statistics.length > 0 && (
              <section aria-label="Recorded effects">
                {player && (
                  <p className="mo-tooltip-owner">
                    {player.champion} · {player.summoner}
                  </p>
                )}
                {statistics.map((statistic) => (
                  <div key={statistic.label} className="mo-tooltip-stat">
                    <div>
                      <span>{statistic.label}</span>
                      <strong>{statistic.value}</strong>
                    </div>
                    <small>{statistic.detail}</small>
                  </div>
                ))}
              </section>
            )}
          </div>,
          document.body,
        )}
    </>
  );
}
