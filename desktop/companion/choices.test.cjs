const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { rankings, recordOffer, observe } = require("./choices.cjs");
test("rank by win fraction, tie equally, exclude sparse picks and live game", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "mh-ranks-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  fs.mkdirSync(path.join(root, "cache/matches"), { recursive: true });
  const matches = [];
  for (let i = 0; i < 13; i++) {
    const matchId = "NA1_" + i;
    const summary = {
      playedAt: String(i),
      queueId: 2400,
      participants: [{ id: 1, win: i < 6 }],
      details: {
        players: [
          { id: 1, augments: [1, 2, ...(i < 10 ? [3] : []), ...(i < 9 || i === 12 ? [4] : [])] },
        ],
      },
    };
    matches.push({ matchId, summary });
    fs.writeFileSync(
      path.join(root, "cache/matches", matchId + ".json"),
      JSON.stringify({ summary }),
    );
  }
  fs.writeFileSync(path.join(root, "cache/index.json"), JSON.stringify({ matches }));
  const scores = await rankings(
    root,
    { 1: { name: "A" }, 2: { name: "B" }, 3: { name: "C" }, 4: { name: "D" } },
    12,
  );
  assert.deepEqual(
    ["a", "b", "c", "d"].map((k) => scores.get(k).rank),
    [2, 2, 1, undefined],
  );
});
test("record rerolls once and separate later rounds", () => {
  const s = { rows: [], rerolled: [] };
  recordOffer(s, ["A", "B", "C"], 1);
  recordOffer(s, ["A", "D", "C"], 2);
  recordOffer(s, ["A", "D", "C"], 3);
  assert.equal(s.rows.length, 1);
  assert.deepEqual(s.rows[0].rerolled, ["B"]);
  recordOffer(s, ["E", "D", "C"], 90000);
  assert.equal(s.rows.length, 2);
  assert.deepEqual(observe(s, "picked_augment", "D"), {
    picked: "D",
    passed: ["E", "C"],
    rerolled: [],
  });
});
const { describe, buildContext, renderOffers } = require("./overlay.cjs");
test("offer accents compare ranked peers, tiers compare the full field, ties share place", () => {
  const ranks = new Map(
    Array.from({ length: 100 }, (_, i) => ["card" + i, { rank: i + 1, games: 10 }]),
  );
  const state = { ranks, rows: [], catalog: {} };
  const badges = (cards) => describe(cards, state).map((r) => [r.place, r.tier]);
  assert.deepEqual(badges(["card60", "card10", "card30"]), [
    [3, "C"],
    [1, "A"],
    [2, "B"],
  ]);
  ranks.set("tie", { rank: 1, games: 14 });
  assert.deepEqual(badges(["tie", "card0", "unknown"]), [
    [1, "S"],
    [1, "S"],
    [0, ""],
  ]);
  const html = renderOffers(["card0", "<img>", "card10"], state);
  assert.match(html, /&lt;img&gt;/);
  assert.doesNotMatch(html, /<img>|win rate|\d+% picks/i);
});
test("synergy follows the active player's build and only confirmed choices", () => {
  const build = buildContext({
    gameData: { gameMode: "KIWI" },
    activePlayer: { riotId: "me" },
    allPlayers: [
      { riotId: "other", items: [{ itemID: 6653 }] },
      { riotId: "me", championName: "Ahri", items: [{ itemID: 3084 }] },
    ],
  });
  const hints = (cards, rows = []) =>
    describe(cards, { ranks: new Map(), rows, build }).map((r) => r.hint);
  assert.deepEqual(hints(["Heavy Hitter", "Dashing", "Vulnerability"]), [
    "Pairs with Heartsteel",
    "Ahri · Mobility",
    "",
  ]);
  assert.deepEqual(hints(["Vulnerability"], [{ cards: ["It's Critical"] }]), [""]);
  assert.match(hints(["Vulnerability"], [{ picked: "It's Critical" }])[0], /Critical/);
});
