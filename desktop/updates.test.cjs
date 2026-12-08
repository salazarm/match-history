const assert = require("node:assert/strict");
const { test } = require("node:test");
const { availableVersion, configureUpdates } = require("./updates.cjs");

const release = { tag_name: "v0.6.10", draft: false, prerelease: false };

test("announces only a newer stable version", () => {
  assert.equal(availableVersion(release, "0.6.4"), "0.6.10");
  assert.equal(availableVersion(release, "0.6.10"), null);
  assert.equal(availableVersion(release, "0.7.0"), null);
  assert.equal(availableVersion({ ...release, draft: true }, "0.6.4"), null);
  assert.equal(availableVersion({ ...release, prerelease: true }, "0.6.4"), null);
  assert.equal(availableVersion({ ...release, tag_name: "v0.7.0-beta" }, "0.6.4"), null);
});

test("checks release metadata and opens only the fixed GitHub releases page", async () => {
  const frame = { url: "match-history://app/history.html" };
  const notices = [];
  const sender = { mainFrame: frame, send: (_channel, state) => notices.push(state) };
  const handlers = new Map();
  const opened = [];
  let nonce = 0;
  const updates = configureUpdates({
    version: "0.6.4",
    window: { webContents: sender, isDestroyed: () => false },
    ipcMain: { handle: (channel, handler) => handlers.set(channel, handler) },
    record: () => {},
    openExternal: (url) => opened.push(url),
    request: async (url, options) => {
      assert.equal(url, "https://api.github.com/repos/salazarm/match-history/releases/latest");
      assert.equal(options.redirect, "error");
      if (nonce++ === 0) throw new Error("offline");
      return { ok: true, json: async () => ({ ...release, html_url: "https://example.org/" }) };
    },
  });
  await updates.check();
  assert.deepEqual(notices, []);
  await updates.check();
  assert.deepEqual(notices, [{ version: "0.6.10" }]);
  handlers.get("updates:open-releases")({ sender, senderFrame: { url: frame.url } });
  assert.deepEqual(opened, []);
  handlers.get("updates:open-releases")({ sender, senderFrame: frame }, "https://example.org/");
  assert.deepEqual(opened, ["https://github.com/salazarm/match-history/releases/latest"]);
  assert.equal(handlers.has("updates:install"), false);
});
