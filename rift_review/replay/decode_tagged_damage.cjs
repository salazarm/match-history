const fs = require("node:fs"),
  path = require("node:path");
const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const decoder = require(path.join(__dirname, "../../assets", input.decoder));
const roster = new Map(input.roster.map((id, i) => [id, i + 1])),
  events = [];
for (const [time, hex] of input.packets) {
  const fields = decoder.decode(input.packetId, Buffer.from(hex, "hex"));
  const source = roster.get(fields[input.sourceField] >>> 0),
    target = roster.get(fields[input.targetField] >>> 0);
  const raw = Buffer.alloc(4);
  raw.writeUInt32LE(fields[input.amountField] >>> 0);
  const amount = raw.readFloatLE();
  if (!Number.isFinite(amount) || amount < 0) throw Error("Invalid decoded champion damage");
  if (source && target) events.push({ time, source, target, amount });
}
fs.writeFileSync(process.argv[3], JSON.stringify(events));
