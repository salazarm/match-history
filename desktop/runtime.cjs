"use strict";
const fs = require("node:fs");
const path = require("node:path");
function profileDirectory(appData) {
  const profile = path.resolve(appData, "Match History");
  const legacy = path.resolve(appData, "Rift Review");
  if (!fs.existsSync(profile) && fs.existsSync(legacy)) {
    try {
      fs.renameSync(legacy, profile);
    } catch (error) {
      if (["EACCES", "EPERM", "EBUSY", "EEXIST", "ENOTEMPTY"].includes(error.code)) {
        return legacy;
      }
      if (error.code !== "ENOENT" || !fs.existsSync(profile)) throw error;
    }
  }
  if (
    fs.existsSync(path.join(legacy, "library")) &&
    !fs.existsSync(path.join(profile, "library"))
  ) {
    return legacy;
  }
  fs.mkdirSync(profile, { recursive: true });
  return profile;
}
function prepareRuntime(resources, userData, library = path.join(userData, "library")) {
  const source = path.join(resources, "backend");
  const root = library;
  const manifest = fs.readFileSync(path.join(source, "runtime-manifest.json"), "utf8");
  const marker = path.join(root, ".runtime-manifest.json");
  fs.mkdirSync(root, { recursive: true });
  if (!fs.existsSync(marker) || fs.readFileSync(marker, "utf8") !== manifest) {
    const next = JSON.parse(manifest);
    if (next.schema !== "match-history-runtime/v1" || !next.files || typeof next.files !== "object")
      throw new Error("Invalid bundled runtime manifest");
    let previous = null;
    if (fs.existsSync(marker)) {
      try {
        previous = JSON.parse(fs.readFileSync(marker, "utf8"));
      } catch {
        /* Older invalid markers cannot authorize cleanup. */
      }
    }
    fs.cpSync(source, root, { recursive: true });
    const personal = new Set(["cache", "matches", "replays", "state", "logs"]);
    for (const name of Object.keys(previous?.files ?? {})) {
      if (Object.hasOwn(next.files, name)) continue;
      const relative = path.relative(root, path.resolve(root, name));
      if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) continue;
      if (relative.split(path.sep).some((part) => personal.has(part))) continue;
      const target = path.join(root, relative);
      if (fs.existsSync(target) && fs.statSync(target).isFile()) fs.rmSync(target);
    }
    fs.writeFileSync(marker, manifest);
  }
  fs.mkdirSync(path.join(root, "cache", "matches"), { recursive: true });
  fs.mkdirSync(path.join(root, "matches"), { recursive: true });
  fs.mkdirSync(path.join(root, "state"), { recursive: true });
  const index = path.join(root, "cache", "index.json");
  if (!fs.existsSync(index))
    fs.writeFileSync(
      index,
      JSON.stringify({
        schema: "league-history/v1",
        updatedAt: new Date().toISOString(),
        matches: [],
        errorCount: 0,
      }),
    );
  return root;
}
module.exports = { prepareRuntime, profileDirectory };
