"use strict";
const fs = require("node:fs");
const path = require("node:path");
const https = require("node:https");
const { key } = require("./choices.cjs");

function buildContext(data) {
  const player = data?.activePlayer;
  if (!player || data.gameData?.gameMode !== "KIWI") return;
  const me = data.allPlayers?.find((p) =>
    player.riotId
      ? p.riotId === player.riotId
      : player.summonerName && p.summonerName === player.summonerName,
  );
  return {
    champion: me?.championName,
    items: me?.items?.map((item) => item.itemID) ?? [],
    stats: player.championStats ?? {},
  };
}

function readBuild() {
  return new Promise((resolve) => {
    // League's local game client serves a self-signed certificate on loopback.
    const req = https.get(
      "https://127.0.0.1:2999/liveclientdata/allgamedata",
      { rejectUnauthorized: false, agent: false, timeout: 1200 },
      (response) => {
        let body = "";
        response.setEncoding("utf8");
        response.on("error", () => resolve());
        response.on("data", (chunk) => {
          body += chunk;
          if (body.length > 2097152) response.destroy(new Error("Oversized game state"));
        });
        response.on("end", () => {
          try {
            resolve(buildContext(JSON.parse(body)));
          } catch {
            resolve();
          }
        });
      },
    );
    req.on("timeout", () => req.destroy(new Error("Game state unavailable")));
    req.on("error", () => resolve());
  });
}
function synergy(name, build, rows) {
  const id = key(name);
  const picked = new Set(
    rows.filter((r) => typeof r.picked === "string").map((r) => key(r.picked)),
  );
  const { champion, items = [], stats = {} } = build ?? {};
  const burns = items.includes(6653)
    ? "Liandryâ€™s"
    : items.includes(2503)
      ? "Blackfire Torch"
      : null;
  if (["heavyhitter", "goliath", "tankengine"].includes(id)) {
    if (id !== "heavyhitter" && picked.has("heavyhitter")) return "Boosts Heavy Hitter";
    if (id === "heavyhitter" && picked.has("goliath")) return "Scales with Goliath";
    if (items.includes(3084)) return "Pairs with Heartsteel";
    if (champion === "Dr. Mundo" || champion === "Sion" || champion === "Cho'Gath")
      return champion + " Â· Health scaling";
    if (stats.maxHealth >= 2000)
      return Math.round(stats.maxHealth).toLocaleString("en-US") + " max health";
  }
  if (["marksmage", "bigbrain"].includes(id) && stats.abilityPower >= 50)
    return Math.round(stats.abilityPower) + " ability power";
  if (["infernalconduit", "vulnerability"].includes(id) && burns) return burns + " Â· Burn";
  if (id === "dashing" && ["Ahri", "Riven", "Lucian", "Ezreal", "Vayne"].includes(champion))
    return champion + " Â· Mobility";
  if (
    ["jeweledgauntlet", "criticalhealing", "vulnerability"].includes(id) &&
    picked.has("itscritical")
  )
    return "Pairs with Itâ€™s Critical";
  if (id === "itscritical" && picked.has("jeweledgauntlet")) return "Jeweled Gauntlet";
  if (["mysticpunch", "lightningstrikes", "sapmagic"].includes(id) && items.includes(3124))
    return "Guinsooâ€™s Rageblade";
  if (["mysticpunch", "masterofduality", "sapmagic"].includes(id) && stats.attackSpeed >= 1.4)
    return stats.attackSpeed.toFixed(2) + " attacks / sec";
  return "";
}
function describe(cards, { ranks, build, rows }) {
  const count = [...ranks.values()].filter((r) => r.rank).length;
  const scores = cards.map((name) => ranks.get(key(name)));
  return cards.map((name, i) => {
    const score = scores[i],
      rank = score?.rank;
    const place =
      rank && cards.every(Boolean) ? 1 + scores.filter((s) => s?.rank < rank).length : 0;
    const percentile = (rank - 1) / count;
    const tier = rank
      ? percentile < 0.1
        ? "S"
        : percentile < 0.3
          ? "A"
          : percentile < 0.6
            ? "B"
            : "C"
      : "";
    return { name, place, tier, rank, games: score?.games ?? 0, hint: synergy(name, build, rows) };
  });
}
function icon(name, { catalog, root }) {
  const entry = Object.entries(catalog).find(
    ([id, a]) => Number(id) >= 1000 && key(a.name) === key(name),
  );
  if (!entry || !/^\d+$/.test(entry[0])) return "";
  try {
    const bytes = fs.readFileSync(path.join(root, "assets/loadouts", `augments-${entry[0]}.png`));
    return `<img alt="" src="data:image/png;base64,${bytes.toString("base64")}">`;
  } catch {
    return "";
  }
}
function escapeHtml(s) {
  return s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}
function renderOffers(cards, session) {
  const offers = describe(cards, session);
  const picks = session.publicPicks;
  const source = picks ? `Patch ${picks.patch}${picks.stale ? " Â· Cached" : ""}` : "Offline";
  const popularity = (name) => {
    const rank = picks?.ranks.get(key(name));
    return rank ? `#${rank}` : picks ? "N/A" : "Offline";
  };
  const hasHint = offers.some((offer) => offer.hint);
  const columns = offers
    .map(({ name, place, tier, rank, games, hint }) =>
      !name
        ? '<article class="p0"><span>Reading card…</span></article>'
        : `
 <article class="p${place}">
 <header>${icon(name, session)}<b>${escapeHtml(name)}</b></header>
 <div><span>Local</span>${tier ? `<em>${tier}</em><strong>#${rank}</strong>` : "Unranked"}<span>Â· ${games} ${games === 1 ? "pick" : "picks"}</span></div>
 <div class="popular">ARAMMayhem.com <strong>${popularity(name)}</strong></div>
 ${hint ? `<small>âœ¦ ${escapeHtml(hint)}</small>` : hasHint ? "<small>&nbsp;</small>" : ""}
 </article>`,
    )
    .join("");
  return `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
 <style>
 *{box-sizing:border-box}body{margin:0;background:#010a13;color:#f0e6d2;font:14px "Segoe UI",sans-serif;text-align:center;border:1px solid #594629;padding:6px;height:100vh;display:grid;grid-template-rows:1fr 18px;gap:4px}
 main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
 article{--accent:#97a7ac;border:1px solid #253840;border-top:2px solid var(--accent);background:#081924;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;padding:4px}
 .p1{--accent:#f1cd80;background:radial-gradient(ellipse at top,#403422,#111c22 85%);border-color:#ba9752;box-shadow:inset 0 0 15px #ffcf661f,0 0 6px #ffc14c33}
 .p2{--accent:#c6d6ea}.p3{--accent:#df9d76}
 header,div{display:flex;align-items:center;justify-content:center;gap:7px;line-height:1.1}
 img{width:26px;height:26px;border:1px solid var(--accent);border-radius:50%;background:#031019}
 b{font:600 16px/1.1 Georgia,serif;overflow-wrap:anywhere}
 strong{font-size:17px;color:var(--accent)}em{color:#06131d;background:var(--accent);font:bold 15px/20px Georgia;width:21px;border-radius:3px}
 span,footer{color:#b4bfc1;font-size:12px}small{color:#71dbce;font-size:13px}footer{line-height:18px}
 .popular{color:#91dcd6;font-weight:600}.popular strong{color:#91dcd6;font-size:17px}
 @media(max-width:700px){b{font-size:14px}header{flex-direction:column;gap:3px}footer{font-size:10px}div{gap:4px;font-size:12px}.popular{font-size:11px}.popular strong{font-size:14px}span{font-size:11px}}
 </style><main>${columns}</main><footer>Local performance Â· 10+ picks in 100 games &nbsp; | &nbsp; ARAMMayhem.com pick rank Â· ${source}</footer>`;
}
module.exports = { renderOffers, readBuild, describe, buildContext };
