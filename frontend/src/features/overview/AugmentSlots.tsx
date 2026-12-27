import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Catalog, MatchData } from "../../domain/model";
import { AssetIcon, AugmentList, observedAugmentGrants } from "./AssetIcon";

const visibleSlots = 4;
const pentakillEmpowerments = new Set([3170, 3171, 3172, 3173]);
const pentakillDisplayMarker = 3176;

export function splitLoadoutAugments(ordered: number[]) {
  return {
    augments: ordered.filter(
      (id) => id !== pentakillDisplayMarker && !pentakillEmpowerments.has(id),
    ),
    empowerments: ordered.filter((id) => pentakillEmpowerments.has(id)),
  };
}

export function orderedAugmentIds(
  ids: (number | null)[] | undefined,
  data: MatchData,
  participantId: number,
  time: number,
  heldOnly = false,
) {
  const recorded = ids?.flatMap((id) => (id ? [id] : [])) ?? [];
  const grants = observedAugmentGrants(data, participantId, time);
  const grantors = new Set(recorded);
  const nested = new Set(
    grants.filter((grant) => grantors.has(grant.grantingAugmentId)).map((grant) => grant.augmentId),
  );
  const replaced = new Set(
    heldOnly
      ? data.augmentTrackers?.provenance?.augmentReplacements
          ?.filter((row) => row.participantId === participantId && row.time <= time)
          .map((row) => row.augmentId)
      : [],
  );
  const observedAt = new Map<number, number>();
  for (const entry of [
    ...(data.augmentTrackers?.provenance?.augmentAcquisitions ?? []),
    ...grants,
  ]) {
    if (entry.participantId === participantId && entry.firstObservedAt <= time) {
      observedAt.set(
        entry.augmentId,
        Math.min(observedAt.get(entry.augmentId) ?? Infinity, entry.firstObservedAt),
      );
    }
  }
  return [...new Set([...recorded, ...grants.map((grant) => grant.augmentId)])]
    .filter((id) => !nested.has(id) && !replaced.has(id))
    .sort(
      (left, right) => (observedAt.get(left) ?? Infinity) - (observedAt.get(right) ?? Infinity),
    );
}

export function AugmentSlots({
  ids,
  catalog,
  data,
  participantId,
  time,
  from,
}: {
  ids?: (number | null)[];
  catalog?: Catalog;
  data: MatchData;
  participantId: number;
  time: number;
  from?: number;
}) {
  const { augments, empowerments } = splitLoadoutAugments(
    orderedAugmentIds(ids, data, participantId, time, from !== undefined),
  );
  const pandoraGrants = data.augmentTrackers?.provenance?.pandoraGrants ?? [];
  const slots: (number | { replacedBy: number })[] = augments.flatMap<
    number | { replacedBy: number }
  >((id, index) => {
    const grants = new Set(
      pandoraGrants
        .filter(
          (grant) =>
            grant.participantId === participantId &&
            grant.pandoraId === id &&
            grant.firstObservedAt <= time,
        )
        .map((grant) => grant.augmentId),
    );
    return from === undefined && grants.size > index + 1 ? [{ replacedBy: id }, id] : [id];
  });
  const overflow = slots.length > visibleSlots ? slots.slice(visibleSlots - 1) : [];
  const visible = overflow.length ? slots.slice(0, visibleSlots - 1) : slots;
  const replaced = (
    <span
      className="mo-icon mo-augment-more"
      role="img"
      aria-label="Earlier augment replaced by Pandora’s Box"
      title="Earlier augment replaced by Pandora’s Box. Its identity is unavailable."
    >
      ↻
    </span>
  );
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<number>(0);
  const panelId = useId();
  const [position, setPosition] = useState<{
    left: number;
    top?: number;
    bottom?: number;
    maxHeight: number;
  } | null>(null);

  useEffect(() => () => window.clearTimeout(closeTimer.current), []);
  useEffect(() => {
    if (!position) return;
    function closeOnScroll(event: Event) {
      if (!(event.target instanceof Node && panel.current?.contains(event.target))) {
        setPosition(null);
      }
    }
    const close = () => setPosition(null);
    window.addEventListener("scroll", closeOnScroll, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("scroll", closeOnScroll, true);
      window.removeEventListener("resize", close);
    };
  }, [position]);

  function show() {
    window.clearTimeout(closeTimer.current);
    const bounds = trigger.current?.getBoundingClientRect();
    if (!bounds) return;
    const below = window.innerHeight - bounds.bottom;
    const above = below < 220 && bounds.top > below;
    setPosition({
      left: Math.max(12, Math.min(bounds.left, window.innerWidth - 372)),
      ...(above ? { bottom: window.innerHeight - bounds.top + 4 } : { top: bounds.bottom + 4 }),
      maxHeight: Math.max(0, (above ? bounds.top : below) - 16),
    });
  }

  function scheduleClose() {
    window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => {
      if (!panel.current?.contains(document.activeElement)) setPosition(null);
    }, 220);
  }

  function dismiss() {
    trigger.current?.focus();
    window.clearTimeout(closeTimer.current);
    setPosition(null);
  }

  return (
    <>
      <section className="mo-augments" aria-label="Recorded augments">
        {visible.map((id) =>
          typeof id !== "number" ? (
            <span key={`replaced-${id.replacedBy}`}>{replaced}</span>
          ) : (
            <AssetIcon
              key={id}
              kind="augments"
              id={id}
              participantId={participantId}
              catalog={catalog}
              data={data}
              time={time}
              from={from}
            />
          ),
        )}
        {overflow.length > 0 && (
          <button
            type="button"
            className="mo-icon mo-augment-more"
            ref={trigger}
            aria-label={`Show ${overflow.length} more augments`}
            aria-haspopup="dialog"
            aria-expanded={position !== null}
            aria-controls={position ? panelId : undefined}
            onMouseEnter={show}
            onMouseLeave={scheduleClose}
            onFocus={show}
            onBlur={(event) => {
              if (!panel.current?.contains(event.relatedTarget)) scheduleClose();
            }}
            onClick={show}
            onKeyDown={(event) => {
              if (event.key === "Escape") dismiss();
              if ((event.key === "Tab" && !event.shiftKey) || event.key === "ArrowDown") {
                const first = panel.current?.querySelector("button");
                if (!first) return;
                event.preventDefault();
                first.focus();
              }
            }}
          >
            +
          </button>
        )}
        {position &&
          overflow.length > 0 &&
          createPortal(
            <div
              id={panelId}
              ref={panel}
              role="dialog"
              aria-label="More augments"
              className="mo-asset-tooltip mo-interactive-asset-panel"
              style={position}
              onMouseEnter={() => window.clearTimeout(closeTimer.current)}
              onMouseLeave={scheduleClose}
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget)) scheduleClose();
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") dismiss();
              }}
            >
              <strong>More augments</strong>
              {overflow.some((id) => typeof id !== "number") && replaced}
              <AugmentList
                ids={overflow.filter((id) => typeof id === "number")}
                participantId={participantId}
                catalog={catalog}
                data={data}
                time={time}
                from={from}
              />
            </div>,
            document.body,
          )}
      </section>
      {empowerments.length > 0 && (
        <section
          className="mo-augments mo-map-empowerments"
          aria-label="Pentakill map empowerments"
        >
          {empowerments.map((id) => (
            <AssetIcon
              key={id}
              kind="augments"
              id={id}
              participantId={participantId}
              catalog={catalog}
              data={data}
              time={time}
              from={from}
            />
          ))}
        </section>
      )}
    </>
  );
}
