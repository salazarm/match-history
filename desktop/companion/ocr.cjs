const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { key } = require("./choices.cjs");

function cardsFromLines(lines, names) {
  const valid = lines.filter(
    (l) => typeof l?.text === "string" && Number.isFinite(l.x) && Number.isFinite(l.y),
  );
  const matches = [];
  for (const line of valid) {
    const title = key(line.text);
    if (!title) continue;
    const next = valid.find(
      (l) => Math.abs(l.x - line.x) < 0.055 && l.y > line.y + 0.015 && l.y - line.y < 0.105,
    );
    const wrapped = next && names.get(title + key(next.text));
    const name = wrapped || names.get(title);
    if (name) matches.push({ ...line, name });
  }
  let partial = null;
  for (const match of matches) {
    const row = matches.filter((l) => Math.abs(l.y - match.y) < 0.055).sort((a, b) => a.x - b.x);
    if (new Set(row.map((l) => l.name)).size !== row.length) continue;
    if (row.length === 3 && row[1].x - row[0].x >= 0.12 && row[2].x - row[1].x >= 0.12)
      return row.map((l) => l.name);
    if (row.length !== 2) continue;
    // Card centers are symmetric around the middle of the League window.
    const slots = ["", "", ""];
    for (const l of row) {
      if (Math.abs(l.x - 0.5) < 0.065) slots[1] = l.name;
      else if (Math.abs(l.x - 0.5) >= 0.15 && Math.abs(l.x - 0.5) < 0.42)
        slots[l.x < 0.5 ? 0 : 2] = l.name;
    }
    if (slots.filter(Boolean).length === 2) partial = slots;
  }
  return partial;
}

function startReader(catalog, onCards, onExit) {
  const names = new Map(Object.values(catalog).map((entry) => [key(entry.name), entry.name]));
  const script = fs.readFileSync(path.join(__dirname, "cards.ps1"), "utf8");
  const loop = `
    $ErrorActionPreference='Stop'
    while (Get-Process -Id ${process.pid} -ErrorAction SilentlyContinue) {
      $lines=@(Read-LeagueCards)
      ConvertTo-Json -InputObject $lines -Compress
      Start-Sleep -Milliseconds 350
    }`;
  const reader = spawn(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", script + loop],
    { windowsHide: true, stdio: ["ignore", "pipe", "pipe"] },
  );
  reader.stderr.resume();
  reader.once("error", onExit);
  reader.once("exit", onExit);
  createInterface({ input: reader.stdout }).on("line", (line) => {
    let lines;
    try {
      lines = JSON.parse(line);
    } catch {
      return;
    }
    if (Array.isArray(lines)) onCards(cardsFromLines(lines, names));
  });
  return reader;
}
module.exports = { cardsFromLines, startReader };
