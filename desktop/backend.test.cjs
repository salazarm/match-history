"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { health, ensureBackend } = require("./backend.cjs");

test("attaches only to this replay library and never stops an existing service", async () => {
  const root = process.cwd();
  const server = http.createServer((_request, response) => {
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ service: "match-history", ready: true, root }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const port = server.address().port;
    const origin = `http://127.0.0.1:${port}`;
    assert.equal(await health(origin, `${root}/another-library`), false);
    const backend = await ensureBackend(root, { port });
    assert.equal(backend.owned, false);
    backend.stop();
    assert.equal(await health(origin, root), true);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test("cancelled startup does not launch a service", async () => {
  const signal = AbortSignal.abort(new Error("Window closed"));
  await assert.rejects(ensureBackend(process.cwd(), { signal }), /Window closed/);
});

test("Mayhem overlay applies immediately, persists, and respects a launch override", async (t) => {
  const fs = require("node:fs");
  const path = require("node:path");
  const { configureSettings, readSettings } = require("./settings.cjs");
  const userData = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "mh-toggle-"));
  t.after(() => fs.rmSync(userData, { recursive: true, force: true }));
  const handlers = {};
  const changes = [];
  const senderFrame = { url: "match-history://app/settings.html" };
  const sender = { mainFrame: senderFrame };
  const event = { sender, senderFrame };
  const init = (overlayAvailable) =>
    configureSettings({
      userData,
      window: { webContents: sender },
      ipcMain: {
        handle: (k, v) => {
          handlers[k] = v;
        },
      },
      overlayAvailable,
      setOverlay: (v) => changes.push(v),
    });
  const read = () => handlers["settings:read"](event);
  const toggle = (enabled) =>
    handlers["settings:change"](event, { kind: "mayhem-overlay", enabled });
  init(true);
  assert.equal(read().mayhemOverlay, true);
  assert.equal((await toggle(false)).mayhemOverlay, false);
  init(true);
  assert.equal(read().mayhemOverlay, false);
  await assert.rejects(toggle("true"));
  await toggle(true);
  init(false);
  assert.equal(read().mayhemOverlay, false);
  await assert.rejects(toggle(true));
  assert.equal(readSettings(userData).mayhemOverlay, true);
  assert.deepEqual(changes, [false, true]);
});
