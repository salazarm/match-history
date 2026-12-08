const fs = require("node:fs");
const path = require("node:path");
const { acceptsSettingsRequest } = require("./settings.cjs");

function readAutomaticPreference(profile) {
  const file = path.join(profile, "update-preferences.json");
  if (!fs.existsSync(file)) return null;
  const saved = JSON.parse(fs.readFileSync(file, "utf8"));
  return typeof saved.automatic === "boolean" ? saved.automatic : null;
}

function configureUpdates({ updater, window, ipcMain, profile, record }) {
  let state = null;
  let installRequested = false;
  const publish = (next) => {
    state = next;
    if (!window.isDestroyed()) window.webContents.send("updates:state", state);
  };
  const permitted = (event) => acceptsSettingsRequest(event, window);

  const install = () => {
    publish({ ...state, status: "installing" });
    updater.quitAndInstall(true, true);
  };
  const failed = (error) => {
    record("update-error", { message: error.message });
    if (state && state.status !== "setup") publish({ ...state, status: "failed" });
    installRequested = false;
  };

  updater.allowPrerelease = false;
  updater.allowDowngrade = false;
  updater.on("error", failed);
  updater.on("update-available", ({ version }) => {
    publish({
      version,
      status: updater.autoDownload || installRequested ? "downloading" : "available",
    });
  });
  updater.on("update-downloaded", ({ version }) => {
    if (!updater.isVerifiedInstaller()) {
      failed(new Error("The downloaded update failed Windows signature verification."));
      return;
    }
    publish({ version, status: "ready" });
    if (installRequested) install();
  });

  ipcMain.handle("updates:current", (event) => (permitted(event) ? state : null));
  ipcMain.handle("updates:install", async (event) => {
    if (!permitted(event) || !state) return;
    if (state.status === "ready") {
      install();
    } else if (state.status === "available" || state.status === "failed") {
      installRequested = true;
      publish({ ...state, status: "downloading" });
      await updater.downloadUpdate().catch(() => {});
    }
  });

  const check = () => {
    if (state && state.status !== "available" && state.status !== "failed") return;
    updater.checkForUpdates().then(
      (result) => result?.downloadPromise?.catch(() => {}),
      () => {},
    );
  };
  const automatic = (value) => {
    updater.autoDownload = value;
    updater.autoInstallOnAppQuit = value;
  };
  return {
    automatic: () => updater.autoDownload,
    skipInstallOnRestart() {
      updater.autoInstallOnAppQuit = false;
    },
    setAutomatic(value) {
      const file = path.join(profile, "update-preferences.json");
      const temporary = file + ".tmp";
      fs.writeFileSync(temporary, JSON.stringify({ automatic: value }), "utf8");
      fs.renameSync(temporary, file);
      automatic(value);
      if (state?.status === "setup") {
        publish(null);
        check();
      } else if (value && state?.status === "available") {
        publish({ ...state, status: "downloading" });
        void updater.downloadUpdate().catch(() => {});
      }
    },
    start() {
      let value = null;
      try {
        value = readAutomaticPreference(profile);
      } catch (error) {
        record("update-preferences-error", { message: error.message });
      }
      if (value === null) {
        automatic(false);
        publish({ status: "setup" });
      } else {
        automatic(value);
        check();
      }
      setInterval(check, 6 * 60 * 60 * 1000).unref();
    },
  };
}

module.exports = { configureUpdates };
