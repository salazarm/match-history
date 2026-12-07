import type { MatchData } from "./model";

type Cast = NonNullable<MatchData["casts"]>["events"][number];

export function castEvidence(
  cast: Cast,
  events: MatchData["events"],
  control: NonNullable<MatchData["casts"]>["crowdControl"],
) {
  const hits = [...new Set(cast.hitEventIndices)].flatMap((index) => {
    const event = events[index];
    return event && event[1] === cast.participantId && event[0] >= cast.time
      ? [{ index, event }]
      : [];
  });
  const effects = [...new Set(cast.controlEventIndices)].flatMap((index) => {
    const effect = control?.[index];
    return effect &&
      effect.participantId === cast.participantId &&
      effect.ability === cast.ability &&
      effect.start >= cast.time &&
      effect.end > effect.start
      ? [{ index, effect }]
      : [];
  });
  const collision = cast.projectileCollision;
  const projectileCollision =
    collision && collision.time >= cast.time && collision.targetId !== cast.participantId
      ? collision
      : undefined;
  const reveal = cast.targetReveal;
  const targetReveal =
    reveal && reveal.time >= cast.time && reveal.targetId !== cast.participantId
      ? reveal
      : undefined;
  return {
    hits,
    effects,
    projectileCollision,
    targetReveal,
    landed: hits.length > 0 || effects.length > 0 || !!projectileCollision || !!targetReveal,
  };
}
