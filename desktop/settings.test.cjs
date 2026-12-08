const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { configureSettings, readSettings } = require("./settings.cjs");
const { prepareRuntime } = require("./runtime.cjs");

test("a second profile opens a separate library and keeps the original saves", async (t) => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "match-history-profiles-"));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const profile = path.join(temp, "profile");
  const resources = path.join(temp, "resources");
  const bundled = path.join(resources, "backend");
  fs.mkdirSync(bundled, { recursive: true });
  fs.writeFileSync(
    path.join(bundled, "runtime-manifest.json"),
    '{"schema":"match-history-runtime/v1","files":{}}',
  );
  const first = prepareRuntime(resources, profile);
  const save = path.join(first, "cache", "matches", "saved.json");
  fs.writeFileSync(save, "saved");
  const frame = { url: "match-history://app/settings.html" };
  const sender = { mainFrame: frame };
  const handlers = new Map();
  let restarts = 0;
  configureSettings({
    ipcMain: { handle: (channel, handler) => handlers.set(channel, handler) },
    app: { relaunch: () => restarts++, quit() {} },
    window: { webContents: sender },
    userData: profile,
  });
  const event = { sender, senderFrame: frame };
  const settings = await handlers.get("settings:change")(event, {
    kind: "create",
    name: "Second account",
  });
  assert.equal(settings.active, "default");
  assert.equal(settings.profiles.length, 2);
  const second = settings.profiles.find(({ name }) => name === "Second account");
  await handlers.get("settings:change")(event, { kind: "switch", id: second.id });
  assert.equal(restarts, 1);
  assert.equal(readSettings(profile).active, second.id);
  assert.equal(prepareRuntime(resources, profile, second.library), second.library);
  assert.deepEqual(fs.readdirSync(path.join(second.library, "cache", "matches")), []);
  assert.equal(fs.readFileSync(save, "utf8"), "saved");
});
