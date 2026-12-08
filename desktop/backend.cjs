"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { spawn, spawnSync } = require("node:child_process");
const { setTimeout: delay } = require("node:timers/promises");

async function health(origin, root) {
  try {
    const response = await fetch(`${origin}/api/health`, { signal: AbortSignal.timeout(1000) });
    if (!response.ok) return false;
    const status = await response.json();
    return (
      status.service === "match-history" &&
      status.ready === true &&
      path.resolve(status.root).toLowerCase() === path.resolve(root).toLowerCase()
    );
  } catch {
    return false;
  }
}

async function ensureBackend(
  root,
  { port = 8766, timeoutMs = 180000, signal, leagueDirectory, requireAccountLink } = {},
) {
  signal?.throwIfAborted();
  const origin = `http://127.0.0.1:${port}`;
  if (await health(origin, root)) return { origin, owned: false, stop() {} };
  const localPython = path.join(
    root,
    ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
  );
  const embeddedPython = path.join(root, "python", "python.exe");
  const python = fs.existsSync(embeddedPython)
    ? embeddedPython
    : fs.existsSync(localPython)
      ? localPython
      : process.platform === "win32"
        ? "python"
        : "python3";
  const logDirectory = path.join(root, "desktop", "logs");
  fs.mkdirSync(logDirectory, { recursive: true });
  const logPath = path.join(logDirectory, "backend.log");
  const log = fs.openSync(logPath, "a");
  let child;
  try {
    child = spawn(python, ["-m", "match_history.server", "--port", String(port)], {
      cwd: root,
      windowsHide: true,
      stdio: ["ignore", log, log],
      env: {
        ...process.env,
        ...(requireAccountLink ? { MATCH_HISTORY_REQUIRE_ACCOUNT_LINK: "1" } : {}),
        ...(leagueDirectory ? { MATCH_HISTORY_LEAGUE_DIR: leagueDirectory } : {}),
        ...(fs.existsSync(embeddedPython)
          ? { MATCH_HISTORY_PACKAGED: "1", MATCH_HISTORY_STATE_DIR: path.join(root, "state") }
          : {}),
        ...(process.versions.electron
          ? { REPLAY_NODE: process.execPath, ELECTRON_RUN_AS_NODE: "1" }
          : {}),
      },
    });
  } finally {
    fs.closeSync(log);
  }
  let failure;
  child.once("error", (error) => {
    failure = error;
  });
  child.once("exit", (code, signal) => {
    failure ||= new Error(`Replay service exited (${signal || code}). See ${logPath}`);
  });
  const stop = () => {
    if (child.exitCode !== null || child.killed || !child.pid) return;
    if (process.platform === "win32")
      spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], {
        windowsHide: true,
        stdio: "ignore",
      });
    else child.kill();
  };
  signal?.addEventListener("abort", stop, { once: true });
  try {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      signal?.throwIfAborted();
      if (failure) throw failure;
      if (await health(origin, root)) return { origin, owned: true, stop };
      await delay(250);
    }
    throw new Error(`Replay service did not become ready. See ${logPath}`);
  } catch (error) {
    stop();
    throw error;
  } finally {
    signal?.removeEventListener("abort", stop);
  }
}

module.exports = { health, ensureBackend };
