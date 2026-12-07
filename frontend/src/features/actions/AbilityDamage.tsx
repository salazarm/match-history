import { number, playerColor } from "../../domain/format";
import type { MatchData } from "../../domain/model";

const effectsByAbility = {
  "Death from Below": ["PykeR"],
  "Bone Skewer": ["PykeQ", "PykeQRange", "PykeQMelee"],
  "Ground Slam": ["Landslide"],
  Terrify: [
    "FiddleSticksQ",
    "FiddleSticksQMissile",
    "FiddleSticksQMissileFear",
    "FiddleSticksQMissileNoFear",
  ],
  Reap: ["FiddleSticksE"],
  Volley: ["AsheVolley", "VolleyAttack"],
  "Bountiful Harvest": ["FiddleSticksW"],
  Crowstorm: ["FiddleSticksR"],
  "Heroic Swing": ["AkshanEAttack"],
  "Flap, Flap, Flap": ["SmolderEAttack"],
  "Mark (summoner spell)": ["SummonerSnowball"],
  "Ignite (summoner spell)": ["SummonerDot"],
  "Icathian Rain": [
    "KaisaQ",
    ...Array.from({ length: 6 }, (_, i) => [
      `KaisaQLeftMissile${i + 1}`,
      `KaisaQRightMissile${i + 1}`,
    ]).flat(),
  ],
  "Void Seeker": ["KaisaW"],
  "Second Skin": ["KaisaPassive"],
  "Mystic Shot": ["EzrealQ"],
  "Essence Flux": ["EzrealW"],
  "Arcane Shift": ["EzrealE", "EzrealEMissile"],
  "Trueshot Barrage": ["EzrealR"],
  "Piercing Arrow": ["VarusQ", "VarusQMissile"],
  Arcanopulse: ["XerathArcanopulse2"],
  "Eye of Destruction": ["XerathArcaneBarrage2"],
  "Shocking Orb": ["XerathMageSpearMissile"],
  "Javelin Toss": ["JavelinToss"],
  "Death Sentence": ["ThreshQMissile"],
  "Infected Bonesaw": ["DrMundoQ"],
  "Rite of the Arcane": ["XerathLocusPulse"],
  "Wild Cards": ["SealFateMissile"],
  "Ring of Frost": ["LissandraW"],
  Rampage: ["HecarimRapidSlash"],
  Judgment: ["GarenE"],
  "Blighted Quiver": ["VarusW"],
  "Hail of Arrows": ["VarusE"],
  "Chain of Corruption": ["VarusR", "VarusRMissile"],
  "Dark Binding": ["MorganaQ"],
  "Tormented Shadow": ["MorganaW"],
  "Soul Shackles": ["MorganaR"],
  "Light Binding": ["LuxLightBinding", "LuxLightBindingMis"],
  "Lucent Singularity": ["LuxLightStrikeKugel"],
  "Final Spark": ["LuxR", "LuxRMis"],
  Illumination: ["LuxIlluminationPassive"],
  "Orb of Deception": ["AhriQ"],
  "Fox-Fire": ["AhriW", "AhriWDamageMissile"],
  Charm: ["AhriE", "AhriEMissile"],
  "Spirit Rush": ["AhriR", "AhriRMissile"],
  Decimate: ["DariusCleave"],
  "Crippling Strike": ["DariusNoxianTacticsONH"],
  "Noxian Guillotine": ["DariusExecute"],
  Hemorrhage: ["DariusHemoMarker"],
  "Siphon Power": ["ViktorQ", "ViktorQBuff"],
  "Hextech Ray": ["ViktorE", "ViktorEMissile", "ViktorEMissile2", "ViktorEAugMissile"],
  "Arcane Storm": ["ViktorR"],
  Sear: ["BrandQ", "BrandQMissile"],
  "Pillar of Flame": ["BrandW"],
  Conflagration: ["BrandE", "BrandEMissile"],
  Pyroclasm: ["BrandR", "BrandRMissile"],
  Blaze: ["BrandPassive"],
};
const abilityByEffect = new Map(
  Object.entries(effectsByAbility).flatMap(([ability, effects]) =>
    effects.map((effect): [string, string] => [effect, ability]),
  ),
);

const effectsByEmpoweredAttack = {
  "Blade of the Ruined King": ["ViegoQDoubleAttack"],
  "Bio-Arcane Barrage": ["KogMawBioArcaneBarrageAttack"],
  Bravado: ["TaricPassiveAttack", "TaricPassiveAttack2"],
  "Crippling Strike": ["DariusNoxianTacticsONHAttack"],
  "Deathbringer Stance": ["AatroxPassiveAttack"],
  "Decisive Strike": ["GarenQAttack"],
  "Dirty Fighting": ["AkshanPassiveAttack"],
  "Double Strike": ["MasterYiDoubleStrike"],
  Lightslinger: ["LucianPassiveAttack"],
  "Crushing Blow": ["MonkeyKingQAttack"],
  "Martial Cadence": ["JarvanIVMartialCadenceAttack"],
  "Phase Dive": ["EkkoEAttack"],
  "Pick a Card": ["BlueCardAttack", "GoldCardAttack", "RedCardAttack"],
  "Power Chord": ["SonaQPassiveAttack", "SonaWPassiveAttack", "SonaEPassiveAttack"],
  "Power Fist": ["PowerFistAttack"],
  "Ranger's Focus": ["AsheQAttack", "AsheQAttackNoOnHit"],
  Ricochet: ["SivirWAttack", "SivirWAttackBounce"],
  "Shattered Earth": ["SkarnerQClawAttack"],
  "Shield of Daybreak": ["LeonaShieldOfDaybreakAttack"],
  "Shield Vault": ["PantheonWEmpoweredAttack"],
  "Stage Presence": ["SeraphinePassiveAttack"],
  "Staggering Blow": ["NautilusRavageStrikeAttack"],
  "Starfire Spellblade": ["KayleEAttack"],
  Thunderclap: ["ObduracyAttack"],
  Tumble: ["VayneTumbleAttack", "VayneTumbleUltAttack"],
  "Twilight Assault": ["ShenQAttack"],
  "Vorpal Spikes": ["ChogathEAttack"],
  "Short Fuse": ["ZiggsPassiveAttack"],
  "Spinning Axe": ["DravenSpinningAttackCrit"],
  "Spray and Pray": ["TwitchSprayAndPrayAttack"],
  "Switcheroo!": ["JinxQAttack", "JinxQAttack2"],
  "Umbra Blades": ["NocturneUmbraBladesAttack"],
  Whisper: ["JhinPassiveAttack"],
};
const empoweredAttackNames = new Map(
  Object.entries(effectsByEmpoweredAttack).flatMap(([ability, effects]) =>
    effects.map((effect): [string, string] => [effect, `${ability} (empowered attack)`]),
  ),
);

export function recordedAbilityName(effect: string) {
  return (
    abilityByEffect.get(effect) ??
    empoweredAttackNames.get(effect)?.replace(" (empowered attack)", "")
  );
}

function effectLabel(name: string) {
  return (
    abilityByEffect.get(name) ?? name.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replaceAll("_", " ")
  );
}

export function AbilityDamage({
  events,
  augmentDamage,
  itemDamage,
  indices,
  players,
}: {
  events: MatchData["events"];
  augmentDamage: MatchData["augmentDamage"];
  itemDamage: MatchData["itemDamage"];
  indices: number[];
  players: MatchData["players"];
}) {
  const totals = new Map<
    string,
    { source: number; ability: string; effects: Set<string>; amount: number }
  >();
  const augments = new Map(
    augmentDamage?.eventAttributions?.map(({ eventIndex, augmentId }) => [eventIndex, augmentId]),
  );
  const items = new Map(itemDamage?.map(({ eventIndex, itemId }) => [eventIndex, itemId]));
  let unnamed = 0;
  let unknown = 0;
  for (const index of indices) {
    const hit = events[index];
    if (!hit) continue;
    const [, source, , amount, , classification, effect] = hit;
    const augmentId = augments.get(index);
    const itemId = items.get(index);
    const empoweredAttack = effect ? empoweredAttackNames.get(effect) : undefined;
    let ability: string;
    let key: string;
    if (augmentId !== undefined && itemId !== undefined) {
      unknown += amount;
      continue;
    } else if (augmentId !== undefined) {
      const name = augmentDamage?.effectNames?.[String(augmentId)] ?? `Augment ${augmentId}`;
      ability = `${name} (augment)`;
      key = `${source}:augment:${augmentId}`;
    } else if (itemId !== undefined) {
      ability = `${effect ?? `Item ${itemId}`} (item)`;
      key = `${source}:item:${itemId}`;
    } else if (classification === "attack" && empoweredAttack) {
      ability = empoweredAttack;
      key = `${source}:attack:${ability}`;
    } else if (classification !== "spell") {
      if ((!classification || classification === "unknown") && !effect) unknown += amount;
      continue;
    } else if (!effect) {
      unnamed += amount;
      continue;
    } else {
      ability = effectLabel(effect);
      key = `${source}:spell:${abilityByEffect.has(effect) ? ability : effect}`;
    }
    const previous = totals.get(key);
    if (previous) {
      if (effect) previous.effects.add(effect);
      previous.amount += amount;
    } else {
      totals.set(key, { source, ability, effects: new Set(effect ? [effect] : []), amount });
    }
  }
  if (!totals.size && !unnamed && !unknown)
    return <p>No identified ability damage in the current selection.</p>;
  const ranked = Array.from(totals.entries()).sort((a, b) => b[1].amount - a[1].amount);
  const roster = new Map(players.map((player) => [player.id, player]));
  return (
    <section className="ability-damage" aria-label="Ability damage">
      <div className="ability-damage-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Champion</th>
              <th scope="col">Damage source</th>
              <th scope="col">Damage</th>
            </tr>
          </thead>
          <tbody>
            {ranked.map(([key, { source, ability, effects, amount }]) => {
              const player = roster.get(source);
              return (
                <tr key={key}>
                  <td style={{ color: player ? playerColor(player) : undefined }}>
                    {player?.champion ?? "Unknown"}
                  </td>
                  <td title={[...effects].join(", ")}>{ability}</td>
                  <td>{number(amount)}</td>
                </tr>
              );
            })}
            {unnamed > 0 && (
              <tr>
                <td colSpan={2}>Unidentified spell effects</td>
                <td>{number(unnamed)}</td>
              </tr>
            )}
            {unknown > 0 && (
              <tr>
                <td colSpan={2}>Damage with unidentified effect</td>
                <td>{number(unknown)}</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
