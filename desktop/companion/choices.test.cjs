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
