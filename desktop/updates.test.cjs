const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { configureUpdates } = require("./updates.cjs");
const { authenticatedUpdater, signedPublisher } = require("./authenticode.cjs");

test("first launch requests a preference, persists opt-out, and supports Update now", async (t) => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "match-history-update-"));
  t.after(() => fs.rmSync(profile, { recursive: true, force: true }));
  const updater = new EventEmitter();
  const states = [];
  const handlers = new Map();
  const frame = { url: "match-history://app/settings.html" };
  const sender = {
    mainFrame: frame,
    send: (_channel, state) => states.push(state?.status ?? null),
  };
  let installs = 0;
  let verified = false;
  updater.checkForUpdates = async () => updater.emit("update-available", { version: "0.6.4" });
  updater.downloadUpdate = async () => updater.emit("update-downloaded", { version: "0.6.4" });
  updater.quitAndInstall = () => installs++;
  updater.isVerifiedInstaller = () => verified;
  const updates = configureUpdates({
    updater,
    profile,
    window: { webContents: sender, isDestroyed: () => false },
    ipcMain: { handle: (channel, handler) => handlers.set(channel, handler) },
    record: () => {},
  });
  updates.start();
  assert.deepEqual(states, ["setup"]);
  assert.equal(updater.autoInstallOnAppQuit, false);
  states.length = 0;
  updates.setAutomatic(false);
  assert.deepEqual(states, [null, "available"]);
  assert.equal(updater.autoInstallOnAppQuit, false);
  assert.equal(
    JSON.parse(fs.readFileSync(path.join(profile, "update-preferences.json"))).automatic,
    false,
  );
  await handlers.get("updates:install")({ sender, senderFrame: { url: frame.url } });
  assert.equal(installs, 0);
  await handlers.get("updates:install")({ sender, senderFrame: frame });
  assert.deepEqual(states, [null, "available", "downloading", "failed"]);
  assert.equal(installs, 0);
  verified = true;
  await handlers.get("updates:install")({ sender, senderFrame: frame });
  assert.deepEqual(states.slice(-3), ["downloading", "ready", "installing"]);
  assert.equal(installs, 1);
  updates.setAutomatic(true);
  assert.equal(updater.autoInstallOnAppQuit, true);
  assert.equal(
    JSON.parse(fs.readFileSync(path.join(profile, "update-preferences.json"))).automatic,
    true,
  );
});

test("Windows authorization rejects unsigned or foreign publishers, even from the cache", async () => {
  class TestUpdater {
    doInstall() {
      return "installed";
    }
  }
  const publisher = "CN=Match History, O=Match History";
  const signatures = new Map([
    ["trusted.exe", publisher],
    ["different.exe", "CN=Match History"],
  ]);
  const identify = (file) => signatures.get(file) ?? null;
  assert.equal(authenticatedUpdater(TestUpdater, null, identify), null);
  const updater = authenticatedUpdater(TestUpdater, publisher, identify);
  assert.equal(await updater.verifyUpdateCodeSignature([], "trusted.exe"), null);
  assert.match(await updater.verifyUpdateCodeSignature([publisher], "different.exe"), /signature/);
  assert.match(await updater.verifyUpdateCodeSignature([publisher], "unsigned.exe"), /signature/);
  updater.installerPath = "trusted.exe";
  assert.equal(updater.doInstall({}), "installed");
  signatures.delete("trusted.exe");
  assert.throws(() => updater.doInstall({}), /signature/);
  assert.equal(signedPublisher(`${process.execPath}.missing`), null);
});
