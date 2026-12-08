const fs = require("node:fs");
const dec = require("../../assets/decoders-16.15.cjs");
const buyTable = require("../../assets/buy-item-table-16.15.json");
const raw = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const roster = new Map(raw.roster.map((id, i) => [id, i + 1]));
const primary = (id) => roster.get(id) || roster.get((0x40000000 | (id & 255)) >>> 0) || null;
const damage = [],
  eliminations = [],
  levels = [],
  purchases = [];
let damageFailures = 0,
  deathFailures = 0;
for (const [time, pid, param, hex] of raw.packets) {
  const payload = Buffer.from(hex, "hex");
  try {
    if (pid === 302) {
      const p = dec.decode(pid, payload),
        buf = Buffer.alloc(4);
      buf.writeUInt32LE(p[2] >>> 0);
      const amount = buf.readFloatLE(),
        source = roster.get(p[4] >>> 0),
        target = roster.get(p[0] >>> 0);
      if (!Number.isFinite(amount) || amount < 0) throw Error("invalid damage");
      if (source && target) damage.push({ time, source, target, amount, kind: p[3] });
    }
    if (pid === 428) {
      const p = dec.decode(pid, payload),
        victim = primary(param),
        killer = primary(p[3] >>> 0);
      if (!victim) throw Error("unknown victim");
      eliminations.push({ time, killer, victim });
    }
    if (pid === 493 || pid === 839) {
      const p = dec.decode(pid, payload),
        participantId = p[1] !== 0 ? primary(param) : null;
      if (participantId && p[0] >= 1 && p[0] <= 18)
        levels.push({ time, participantId, level: p[0] });
    }
    if (pid === 506 && roster.has(param) && payload.length >= 4) {
      const header = payload[1] | (payload[2] << 8) | (payload[3] << 16);
      let cursor = 4;
      if ([0, 1, 2, 7].includes((header >>> 8) & 7)) cursor += 4;
      const selector = (header >>> 14) & 7,
        constants = { 0: 2, 2: 0xffffffff, 5: 0, 6: 1 };
      let itemId = constants[selector];
      if (itemId === undefined) {
        itemId = 0;
        let shift = 0,
          complete = false;
        while (cursor < payload.length && shift <= 28) {
          const byte = buyTable[payload[cursor++]];
          itemId = (itemId | ((byte & 127) << shift)) >>> 0;
          if (!(byte & 128)) {
            complete = true;
            break;
          }
          shift += 7;
        }
        if (!complete) itemId = null;
      }
      if (itemId > 1000 && itemId < 100000)
        purchases.push({
          time,
          participantId: roster.get(param),
          itemId,
          action: "purchase-or-upgrade",
        });
    }
  } catch (_e) {
    if (pid === 302) damageFailures++;
    if (pid === 428) deathFailures++;
  }
}
fs.writeFileSync(
  process.argv[3],
  JSON.stringify({ damage, eliminations, levels, purchases, damageFailures, deathFailures }),
);
