"use strict";
const { BrowserWindow, screen } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { key, observe, rankings, recordOffer } = require("./choices.cjs");
const { startReader } = require("./ocr.cjs");
function show(panel, session, cards) {
  const { x, y, width } = screen.getPrimaryDisplay().workArea;
  const escapeHtml = (value) =>
    value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const columns = cards.map((name) => {
    const score = session.ranks.get(key(name));
    const label = score?.rank ? "#" + score.rank + " · " + score.games + " picks" : "Unranked";
    return "<div>" + escapeHtml(name) + "<br><strong>" + label + "</strong></div>";
  });
  const html =
    "<style>body{background:#02131f;color:#f0e6d2;font:14px Segoe UI;text-align:center;margin:8px}section{display:flex}div{flex:1}strong{color:#61deeb}footer{font-size:12px;color:#b7b1a4;margin-top:6px}</style><section>" +
    columns.join("") +
    "</section><footer>Mayhem · All players in up to 100 recent local games · Minimum 10 picks</footer>";
  panel.setBounds({ x: x + Math.floor((width - 660) / 2), y: y + 16, width: 660, height: 96 });

  panel
    .loadURL("data:text/html;charset=utf-8," + encodeURIComponent(html))
    .then(() => {
      if (!panel.isDestroyed() && session.cards === cards && session.visible) panel.showInactive();
    })
    .catch(() => {});
}

function startCompanion(root, packages) {
  const catalog = JSON.parse(
    fs.readFileSync(path.join(root, "assets/match-catalog.json"), "utf8"),
  ).augments;
  let retryAt = 0;
  let session, reader, panel, providerId;
  function reset() {
    if (session) session.visible = false;
    session = null;
    reader?.kill();
    reader = null;
    panel?.destroy();
    panel = null;
  }
  function save() {
    const file = session.file;
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file + ".tmp", JSON.stringify(session.rows));
      fs.renameSync(file + ".tmp", file);
    } catch (error) {
      console.error("Augment capture failed", error.code);
    }
  }
  function receive(cards) {
    if (!session) return;
    if (!cards) {
      if (++session.absent >= 2) {
        session.visible = false;
        panel?.hide();
      }
      return;
    }

    session.absent = 0;
    const changed = recordOffer(session, cards, Date.now());
    if (changed) save();
    else if (session.visible || !session.cards) return;
    session.visible = true;
    if (!panel) {
      panel = new BrowserWindow({
        show: false,
        frame: false,
        alwaysOnTop: true,
        focusable: false,
        skipTaskbar: true,
        webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
      });
      panel.setIgnoreMouseEvents(true);
    }
    show(panel, session, session.cards);
  }
  function tick() {
    let live;
    try {
      live = JSON.parse(fs.readFileSync(path.join(root, "state/live-mayhem.json"), "utf8"));
    } catch {
      reset();
      return;
    }
    if (
      !/^[A-Z0-9]{2,12}_\d+$/.test(live?.matchId) ||
      !Number.isFinite(live.observedAt) ||
      Math.abs(Date.now() / 1000 - live.observedAt) > 15
    ) {
      reset();
      return;
    }
    if (Date.now() < retryAt || session?.id === live.matchId) return;
    reset();
    const file = path.join(root, "cache", "offers", live.matchId + ".json");
    let rows = [];
    try {
      if (fs.existsSync(file)) rows = JSON.parse(fs.readFileSync(file, "utf8"));
    } catch {
      return;
    }
    if (!Array.isArray(rows)) return;
    session = { id: live.matchId, file, rows, ranks: new Map(), absent: 0, rerolled: [] };
    const last = rows.at(-1);
    if (
      last &&
      !last.picked &&
      Array.isArray(last.cards) &&
      last.cards.length === 3 &&
      last.cards.every((n) => typeof n === "string") &&
      Array.isArray(last.rerolled)
    ) {
      session.cards = last.cards;
      session.rerolled = [...last.rerolled];
    }
    const target = session;
    rankings(root, catalog, live.matchId.split("_")[1])
      .then((ranks) => {
        if (session !== target) return;
        target.ranks = ranks;
        if (target.visible && target.cards && panel) show(panel, target, target.cards);
      })
      .catch(() => console.warn("Local rankings unavailable"));
    if (!packages) {
      const current = session;
      reader = startReader(
        catalog,
        (cards) => {
          if (session === current) receive(cards);
        },
        () => {
          if (session === current) {
            retryAt = Date.now() + 60000;
            reset();
          }
        },
      );
    }
  }
  if (packages)
    packages.on("ready", (_, name) => {
      if (name !== "gep") return;
      const gep = packages.gep;
      gep.on("error", (_, game, error) => console.error("Provider error", game, error));
      gep.on("game-detected", (event, game) => {
        if (game !== 5426) return;
        providerId = null;
        event.enable();
        gep.setRequiredFeatures(game, ["matchState", "augments"]).catch(console.error);
      });
      gep.on("game-exit", (_, game) => {
        if (game === 5426) {
          providerId = null;
          reset();
        }
      });
      gep.on("new-info-update", (_, game, data) => {
        if (game !== 5426) return;
        if (data.category === "game_info" && data.key === "matchId")
          providerId = String(data.value);
        if (
          !session ||
          session.id.split("_")[1] !== providerId ||
          data.category !== "me" ||
          data.feature !== "augments"
        )
          return;
        if (data.key === "augments") {
          const offer = { rerolled: [] };
          observe(offer, data.key, data.value);
          if (offer.cards) receive(offer.cards);
        } else if (data.key === "picked_augment") {
          const choice = observe(session, data.key, data.value);
          if (choice) {
            session.rows.at(-1).picked = choice.picked;
            save();
            panel?.hide();
          }
        }
      });
    });
  const timer = setInterval(tick, 2000);
  return () => {
    clearInterval(timer);
    reset();
  };
}
module.exports = { startCompanion };
