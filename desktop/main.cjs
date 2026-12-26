"use strict";
const { app, BrowserWindow, dialog, Menu, protocol, net, ipcMain, shell } = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const { activeProfile, configureSettings, readSettings } = require("./settings.cjs");
const { configureUpdates } = require("./updates.cjs");
const { ensureBackend } = require("./backend.cjs");
const { prepareRuntime, profileDirectory } = require("./runtime.cjs");
const { createResourceHandler } = require("./protocol.cjs");
protocol.registerSchemesAsPrivileged([
  {
    scheme: "match-history",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
      stream: true,
    },
  },
]);
const { createLogger } = require("./diagnostics.cjs");
let record = (...args) => createLogger(root)(...args);
let root = path.resolve(__dirname, "..");
let window;
let backend;
let closing = false;
const startup = new AbortController();
app.setName("Match History");
const customFrame = app.isPackaged && process.platform === "win32";

if (app.isPackaged) {
  app.setPath("userData", profileDirectory(app.getPath("appData")));
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    if (!window) return;
    if (window.isMinimized()) window.restore();
    window.show();
    window.focus();
  });
  app
    .whenReady()
    .then(async () => {
      const userData = app.getPath("userData");
      const profile = app.isPackaged ? activeProfile(readSettings(userData)) : null;
      if (profile) root = prepareRuntime(process.resourcesPath, userData, profile.library);
      protocol.handle(
        "match-history",
        createResourceHandler(
          root,
          () => backend?.origin,
          (url, options) => net.fetch(url, options),
          (...args) => record(...args),
        ),
      );
      Menu.setApplicationMenu(null);
      window = new BrowserWindow({
        title: "Match History",
        width: 1440,
        height: 1000,
        ...(customFrame
          ? {
              titleBarStyle: "hidden",
              titleBarOverlay: { color: "#010d16", symbolColor: "#c8aa6e", height: 36 },
            }
          : {}),
        minWidth: 1000,
        minHeight: 700,
        icon: path.join(root, "assets", "app-icon-256.png"),
        backgroundColor: "#010a13",
        autoHideMenuBar: true,
        show: false,
        webPreferences: {
          nodeIntegration: false,
          contextIsolation: true,
          sandbox: true,
          ...(customFrame ? { additionalArguments: ["--match-history-title-bar"] } : {}),
          ...(app.isPackaged ? { preload: path.join(__dirname, "preload.cjs") } : {}),
        },
      });
      if (app.isPackaged) {
        const cacheVersion = path.join(app.getPath("userData"), ".asset-cache-version");
        if (
          !fs.existsSync(cacheVersion) ||
          fs.readFileSync(cacheVersion, "utf8") !== app.getVersion()
        ) {
          await window.webContents.session.clearCache();
          fs.writeFileSync(cacheVersion, app.getVersion());
        }
      }
      record = createLogger(root);
      record("app-start", { version: app.getVersion() });
      window.webContents.on("console-message", (details) => {
        if (details.level === "error" || details.level === "warning")
          record("renderer-console", {
            level: details.level,
            message: details.message,
            line: details.lineNumber,
            source: details.sourceId,
            page: window?.webContents.getURL(),
          });
      });
      window.webContents.on("did-fail-load", (_event, code, description, url, mainFrame) => {
        if (code !== -3)
          record("load-failed", { code, message: description, page: url, mainFrame });
      });
      window.webContents.on("render-process-gone", (_event, details) =>
        record("renderer-gone", details),
      );
      window.on("unresponsive", () =>
        record("window-unresponsive", { page: window?.webContents.getURL() }),
      );
      window.webContents.session.webRequest.onErrorOccurred(
        { urls: ["http://127.0.0.1/*", "http://localhost/*"] },
        (details) =>
          record("network-failed", {
            page: details.url,
            message: details.error,
            resourceType: details.resourceType,
            method: details.method,
          }),
      );
      window.webContents.session.webRequest.onCompleted(
        { urls: ["http://127.0.0.1/*", "http://localhost/*"] },
        (details) => {
          if (details.statusCode >= 400)
            record("http-failed", {
              page: details.url,
              status: details.statusCode,
              resourceType: details.resourceType,
            });
        },
      );
      window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
      window.webContents.on("will-navigate", (event, destination) => {
        if (!destination.startsWith("match-history://app/")) event.preventDefault();
      });
      window.webContents.on("page-title-updated", (event) => event.preventDefault());
      window.on("closed", () => {
        window = null;
      });
      window.once("ready-to-show", () => window?.show());
      await window.loadURL(
        "data:text/html;charset=utf-8," +
          encodeURIComponent(
            '<!doctype html><title>Match History</title><body style="margin:0;background:#010a13;color:#c8aa6e;font:18px Georgia;display:grid;place-items:center;height:100vh">Opening your match historyâ€¦</body>',
          ),
      );
      try {
        backend = await ensureBackend(root, {
          signal: startup.signal,
          port: app.isPackaged ? 8767 : 8766,
          leagueDirectory: profile?.league,
          requireAccountLink: Boolean(profile && profile.id !== "default"),
        });
        if (closing) {
          backend.stop();
          return;
        }
        const updates = app.isPackaged
          ? configureUpdates({
              window,
              ipcMain,
              version: app.getVersion(),
              openExternal: (url) => shell.openExternal(url),
              record,
            })
          : null;
        const overlayAvailable =
          process.platform === "win32" && !process.argv.includes("--disable-augment-companion");
        let stopOverlay;
        const setOverlay = (enabled) => {
          if (enabled && overlayAvailable) {
            stopOverlay ??= require("./companion/recorder.cjs").startCompanion(root);
          } else {
            stopOverlay?.();
            stopOverlay = undefined;
          }
        };
        window.once("closed", () => setOverlay(false));
        if (app.isPackaged)
          configureSettings({
            overlayAvailable,
            setOverlay,
            ipcMain,
            app,
            window,
            dialog,
            userData,
            origin: backend.origin,
          });
        await window.loadURL("match-history://app/history.html");
        if (updates) updates.start();
        setOverlay(!app.isPackaged || readSettings(userData).mayhemOverlay !== false);
      } catch (error) {
        record("startup-error", { message: error.message, stack: error.stack });
        if (!closing) dialog.showErrorBox("Match History could not start", error.message);
        app.quit();
      }
    })
    .catch((error) => {
      record("startup-error", { message: error.message, stack: error.stack });
      dialog.showErrorBox("Match History could not start", error.message);
      app.quit();
    });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", () => {
    closing = true;
    startup.abort();
    backend?.stop();
  });
}
