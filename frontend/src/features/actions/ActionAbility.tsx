import { useId, useState } from "react";
import catalog from "../../../../assets/champion-abilities.json";
import { recordedAbilityName } from "./AbilityDamage";

type Ability = (typeof catalog)[keyof typeof catalog][number];
const abilities = new Map<string, Ability[]>(Object.entries(catalog));
const spellAliases = new Map([
  [
    "SummonerSnowball",
    {
      name: "Mark",
      icon: "/assets/loadouts/spells-32.png",
      description: "Throw a snowball that marks the first enemy hit, allowing a follow-up dash.",
    },
  ],
  [
    "SummonerDot",
    {
      name: "Ignite",
      icon: "/assets/loadouts/spells-14.png",
      description: "Deal true damage over time to an enemy champion and reduce their healing.",
    },
  ],
]);

function normalize(name: string) {
  return name.toLowerCase().replace(/[^a-z0-9]/g, "");
}

export function ActionAbility({
  champion,
  name,
  effect,
  fallback,
}: {
  champion?: string;
  name?: string;
  effect?: string;
  fallback: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const descriptionId = useId();
  const spell = effect
    ? spellAliases.get(effect)
    : [...spellAliases.values()].find((row) => row.name === name);
  const identified = name ?? (effect && recordedAbilityName(effect));
  const list = champion ? abilities.get(champion) : undefined;
  const ability =
    spell ??
    list?.find(
      (row) =>
        (identified && normalize(row.name) === normalize(identified)) ||
        (effect && row.effect === effect),
    );
  if (!ability) return <span>{identified || fallback}</span>;
  return (
    <span className="action-ability">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={descriptionId}
        onClick={() => setExpanded(!expanded)}
      >
        <img src={ability.icon} alt="" width="20" height="20" />
        {ability.name}
      </button>
      <span className="action-ability-description" id={descriptionId}>
        {ability.description}
      </span>
    </span>
  );
}
