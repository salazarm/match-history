"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { prepareRuntime, profileDirectory } = require("./runtime.cjs");
test("clean first run and an update preserve personal cache and sync state", () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "match-history-runtime-"));
  try {
    const resources = path.join(temp, "resources"),
      source = path.join(resources, "backend");
    fs.mkdirSync(source, { recursive: true });
    fs.writeFileSync(
      path.join(source, "runtime-manifest.json"),
      JSON.stringify({
        schema: "match-history-runtime/v1",
        files: { "server.py": "v1", "old-ui.js": "old" },
      }),
    );
    fs.writeFileSync(path.join(source, "server.py"), "version1");
    fs.writeFileSync(path.join(source, "old-ui.js"), "retired");
    const root = prepareRuntime(resources, path.join(temp, "profile"));
    const marker = path.join(root, ".runtime-manifest.json");
    fs.writeFileSync(
      marker,
      fs.readFileSync(marker, "utf8").replace("match-history-runtime/v1", "rift-runtime/v1"),
    );
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(root, "cache/index.json"))).matches, []);
    fs.writeFileSync(path.join(root, "cache/matches/personal.json"), "saved match");
    fs.writeFileSync(path.join(root, "state/sync.json"), "saved timestamp");
    fs.writeFileSync(
      path.join(source, "runtime-manifest.json"),
      JSON.stringify({
        schema: "match-history-runtime/v1",
        files: { "match_history/server.py": "v2" },
      }),
    );
    fs.rmSync(path.join(source, "old-ui.js"));
    fs.rmSync(path.join(source, "server.py"));
    fs.mkdirSync(path.join(source, "match_history"));
    fs.writeFileSync(path.join(source, "match_history/server.py"), "version2");
    prepareRuntime(resources, path.join(temp, "profile"));
    assert.equal(fs.readFileSync(path.join(root, "match_history/server.py"), "utf8"), "version2");
    assert.equal(
      fs.readFileSync(path.join(root, "cache/matches/personal.json"), "utf8"),
      "saved match",
    );
    assert.equal(fs.readFileSync(path.join(root, "state/sync.json"), "utf8"), "saved timestamp");
    assert.equal(fs.existsSync(path.join(root, "old-ui.js")), false);
    assert.equal(fs.existsSync(path.join(root, "server.py")), false);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});

test("moves the old profile once and preserves both libraries if they coexist", () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "match-history-profile-"));
  try {
    const old = path.join(temp, "Rift Review");
    const next = path.join(temp, "Match History");
    fs.mkdirSync(path.join(old, "library"), { recursive: true });
    fs.writeFileSync(path.join(old, "library", "saved"), "original");
    assert.equal(profileDirectory(temp), next);
    assert.equal(fs.readFileSync(path.join(next, "library", "saved"), "utf8"), "original");
    assert.equal(fs.existsSync(old), false);
    assert.equal(profileDirectory(temp), next);
    fs.mkdirSync(path.join(old, "library"), { recursive: true });
    fs.writeFileSync(path.join(old, "library", "saved"), "other");
    assert.equal(profileDirectory(temp), next);
    assert.equal(fs.readFileSync(path.join(old, "library", "saved"), "utf8"), "other");
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
