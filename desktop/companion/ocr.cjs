const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { key } = require("./choices.cjs");

function cardsFromLines(lines, names) {
  const matches = lines.filter(
    (line) => typeof line.text === "string" && names.has(key(line.text)),
  );
  for (const match of matches) {
    const row = matches
      .filter((line) => Math.abs(line.y - match.y) < 0.045)
      .sort((a, b) => a.x - b.x);
    if (row.length !== 3 || row[1].x - row[0].x < 0.12 || row[2].x - row[1].x < 0.12) continue;
    const cards = row.map((line) => names.get(key(line.text)));
    if (new Set(cards).size === 3) return cards;
  }
  return null;
}

function startReader(catalog, onCards, onExit) {
  const names = new Map(Object.values(catalog).map((entry) => [key(entry.name), entry.name]));
  const script = fs.readFileSync(path.join(__dirname, "cards.ps1"), "utf8");
  const loop = `
    $ErrorActionPreference='Stop'
    while (Get-Process -Id ${process.pid} -ErrorAction SilentlyContinue) {
      $lines=@(Read-LeagueCards)
      ConvertTo-Json -InputObject $lines -Compress
      Start-Sleep -Milliseconds 600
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
