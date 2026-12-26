"use strict";
const { app } = require("electron");
const { activeProfile, readSettings } = require("../settings.cjs");
const { profileDirectory } = require("../runtime.cjs");
const { startCompanion } = require("./recorder.cjs");
if (!app.requestSingleInstanceLock()) app.quit();
else
  app.whenReady().then(() => {
    const root = activeProfile(readSettings(profileDirectory(app.getPath("appData")))).library;
    const stop = startCompanion(root, app.overwolf.packages);
    app.on("before-quit", stop);
  });
