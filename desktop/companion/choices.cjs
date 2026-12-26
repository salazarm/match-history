"use strict";
const fs = require("node:fs");
const path = require("node:path");

function key(name) {
  return name.toLowerCase().replace(/[^a-z0-9]/g, "");
}

async function rankings(root, catalog, currentGame) {
  const totals = new Map();
  const index = JSON.parse(await fs.promises.readFile(path.join(root, "cache/index.json"), "utf8"));
  const games = index.matches
    .filter(
      (row) =>
        row.summary.queueId === 2400 &&
        !row.matchId.endsWith("_" + currentGame) &&
        /^[A-Z0-9]+_\d+$/.test(row.matchId),
    )
    .sort((a, b) => b.summary.playedAt.localeCompare(a.summary.playedAt))
    .slice(0, 100);
  for (const game of games) {
    let doc;
    try {
      doc = JSON.parse(
        await fs.promises.readFile(
          path.join(root, "cache/matches", game.matchId + ".json"),
          "utf8",
        ),
      );
    } catch {
      continue;
    }
    for (const player of doc.summary.details?.players ?? []) {
      const result = doc.summary.participants.find((p) => p.id === player.id)?.win;
      if (typeof result !== "boolean") continue;
      const names = new Set(player.augments?.map((id) => catalog[id]?.name).filter(Boolean));
      for (const name of names) {
        const id = key(name);
        const row = totals.get(id) ?? { games: 0, wins: 0 };
        row.games++;
        if (result) row.wins++;
        totals.set(id, row);
      }
    }
  }
  const eligible = [...totals.values()].filter((row) => row.games >= 10);
  for (const row of eligible) {
    row.rank =
      1 + eligible.filter((other) => other.wins * row.games > row.wins * other.games).length;
  }
  return totals;
}

function observe(state, field, value) {
  if (field === "augments") {
    let offer;
    try {
      offer = typeof value === "string" ? JSON.parse(value) : value;
    } catch {
      return;
    }
    const cards = [1, 2, 3].map((i) => offer?.["augment_" + i]?.name);
    if (
      !cards.every((name) => typeof name === "string" && name.length <= 100 && key(name)) ||
      new Set(cards.map(key)).size !== 3
    )
      return;
    if (state.cards) {
      const changed = cards.filter((name, i) => key(name) !== key(state.cards[i]));
      if (!changed.length) return;
      if (changed.length === 1) {
        const removed = state.cards.find((name) => !cards.some((card) => key(card) === key(name)));
        if (removed) state.rerolled.push(removed);
      } else state.rerolled = [];
    }
    state.cards = cards;
    return;
  }
  if (field !== "picked_augment" || !state.cards || typeof value !== "string") return;
  const picked = state.cards.find((card) => key(card) === key(value));
  if (!picked) return;
  const decision = {
    picked,
    passed: state.cards.filter((card) => card !== picked),
    rerolled: state.rerolled,
  };
  state.cards = null;
  state.rerolled = [];
  return decision;
}
function recordOffer(session, cards, now) {
  const prior = session.rows.at(-1);
  if (prior && now - prior.observedAt > 60000) {
    session.cards = null;
    session.rerolled = [];
  }
  const previous = session.cards;
  const offer = Object.fromEntries(cards.map((name, i) => ["augment_" + (i + 1), { name }]));
  observe(session, "augments", offer);
  if (previous === session.cards || !session.cards) return false;
  const last = session.rows.at(-1);
  const row = { cards: session.cards, rerolled: [...session.rerolled], observedAt: now };
  if (
    last &&
    !last.picked &&
    previous === last.cards &&
    row.rerolled.length > last.rerolled.length
  ) {
    session.rows[session.rows.length - 1] = row;
  } else session.rows.push(row);
  return true;
}
module.exports = { key, rankings, observe, recordOffer };
