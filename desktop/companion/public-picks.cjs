"use strict";
const fs = require("node:fs/promises");
const path = require("node:path");
const { key } = require("./choices.cjs");

// Data: https://arammayhem.com/data/ (CC BY 4.0). Keep popularity separate from outcomes.
const source = "https://arammayhem.com/data/v1/latest/augments.json";
const day = 86400000;
function parsePicks(data) {
  const patch = data?.meta?.patch;
  if (
    data?.schemaVersion !== 1 ||
    typeof patch !== "string" ||
    !/^\d{1,3}\.\d{1,3}$/.test(patch) ||
    !Array.isArray(data.rows)
  )
    throw new Error("Invalid Mayhem feed");
  const ranks = new Map();
  for (const row of data.rows) {
    const name = row?.name?.en,
      rank = row?.pickRateRank;
    if (
      typeof name !== "string" ||
      !key(name) ||
      !Number.isSafeInteger(rank) ||
      rank < 1 ||
      rank > 10000 ||
      row.retiredPatch
    )
      continue;
    ranks.set(key(name), rank);
  }
  if (!ranks.size) throw new Error("Empty Mayhem feed");
  return { patch, ranks };
}
async function publicPicks(root, request = fetch) {
  const file = path.join(root, "cache", "aram-mayhem-picks.json");
  let fallback;
  try {
    const { saved, data } = JSON.parse(await fs.readFile(file, "utf8"));
    const age = Date.now() - saved;
    if (age >= 0 && age < day * 14) {
      fallback = parsePicks(data);
      if (age < day) return fallback;
      fallback.stale = true;
    }
  } catch {}
  try {
    const response = await request(source, {
      signal: AbortSignal.timeout(5000),
      redirect: "error",
    });
    if (!response.ok) return fallback;
    const data = await response.json();
    const picks = parsePicks(data);
    try {
      await fs.mkdir(path.dirname(file), { recursive: true });
      const tmp = file + "." + process.pid + ".tmp";
      await fs.writeFile(tmp, JSON.stringify({ saved: Date.now(), data }));
      await fs.rename(tmp, file);
    } catch {}
    return picks;
  } catch {
    return fallback;
  }
}
module.exports = { publicPicks, parsePicks };
