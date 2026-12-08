const fs = require("node:fs"),
  decoder = require("../../assets/decoders-16.16.cjs");
const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8")),
  roster = new Map(input.roster.map((id, i) => [id, i + 1])),
  _teams = new Map(input.teams.map((team, i) => [i + 1, team]));
const events = [];
for (const [time, _param, hex] of input.packets) {
  const fields = decoder.decode(642, Buffer.from(hex, "hex")),
    source = roster.get(fields[3] >>> 0),
    target = roster.get(fields[2] >>> 0);
  const raw = Buffer.alloc(4);
  raw.writeUInt32LE(fields[9] >>> 0);
  const amount = raw.readFloatLE();
  if (!Number.isFinite(amount) || amount < 0) throw Error("Invalid decoded damage");
  if (source && target) events.push({ time, source, target, amount });
}
fs.writeFileSync(process.argv[3], JSON.stringify(events));
