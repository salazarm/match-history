const { acceptsSettingsRequest } = require("./settings.cjs");

const releasePage = "https://github.com/salazarm/match-history/releases/latest";
const releaseApi = "https://api.github.com/repos/salazarm/match-history/releases/latest";

function stableVersion(value) {
  if (
    typeof value !== "string" ||
    !/^(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})$/.test(value)
  )
    return null;
  return value.split(".").map(Number);
}

function availableVersion(release, installed) {
  if (release?.draft !== false || release.prerelease !== false) return null;
  const tag = release.tag_name;
  if (typeof tag !== "string" || !tag.startsWith("v")) return null;
  const version = tag.slice(1);
  const latest = stableVersion(version);
  const current = stableVersion(installed);
  if (!latest || !current) return null;
  const difference = latest.map((part, index) => part - current[index]).find((part) => part !== 0);
  return difference > 0 ? version : null;
}

function configureUpdates({ window, ipcMain, version, openExternal, record, request = fetch }) {
  let notice = null;
  const permitted = (event) => acceptsSettingsRequest(event, window);
  ipcMain.handle("updates:current", (event) => (permitted(event) ? notice : null));
  ipcMain.handle("updates:open-releases", (event) => {
    if (permitted(event)) return openExternal(releasePage);
  });

  async function check() {
    try {
      const response = await request(releaseApi, {
        headers: { Accept: "application/vnd.github+json" },
        redirect: "error",
        signal: AbortSignal.timeout(8000),
      });
      if (!response.ok) return;
      const latest = availableVersion(await response.json(), version);
      notice = latest ? { version: latest } : null;
      if (!window.isDestroyed()) window.webContents.send("updates:state", notice);
    } catch (error) {
      record("release-check-error", { message: error.message });
    }
  }

  return {
    check,
    start() {
      void check();
      setInterval(check, 6 * 60 * 60 * 1000).unref();
    },
  };
}

module.exports = { availableVersion, configureUpdates };
