const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

function readSettings(userData) {
  try {
    return JSON.parse(fs.readFileSync(path.join(userData, "settings.json"), "utf8"));
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    return {
      active: "default",
      profiles: [
        { id: "default", name: "Default", library: path.join(userData, "library"), league: "" },
      ],
    };
  }
}

function writeSettings(userData, settings) {
  const file = path.join(userData, "settings.json");
  const temporary = file + ".tmp";
  fs.writeFileSync(temporary, JSON.stringify(settings), "utf8");
  fs.renameSync(temporary, file);
}

function activeProfile(settings) {
  return settings.profiles.find((profile) => profile.id === settings.active);
}

function defaultLibrary(userData, profile) {
  return profile.id === "default"
    ? path.join(userData, "library")
    : path.join(userData, "profiles", profile.id);
}

function acceptsSettingsRequest(event, window) {
  return Boolean(
    event.sender === window.webContents &&
      event.senderFrame === window.webContents.mainFrame &&
      event.senderFrame?.url.startsWith("match-history://app/"),
  );
}

function configureSettings({
  ipcMain,
  app,
  window,
  dialog,
  userData,
  origin,
  overlayAvailable,
  setOverlay,
}) {
  const snapshot = () => {
    const settings = readSettings(userData);
    const profile = activeProfile(settings);
    const file = path.join(profile.library, "state", "client-import-state.json");
    let connected = false;
    try {
      connected = Boolean(JSON.parse(fs.readFileSync(file, "utf8")).puuid);
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    return {
      ...settings,
      overlayAvailable,
      mayhemOverlay: overlayAvailable && settings.mayhemOverlay !== false,
      connected,
      customLibrary: profile.library !== defaultLibrary(userData, profile),
    };
  };
  const restartWith = (next) => {
    writeSettings(userData, next);
    const portable = process.env.PORTABLE_EXECUTABLE_FILE;
    app.relaunch(portable ? { execPath: portable } : undefined);
    app.quit();
  };
  ipcMain.handle("settings:read", (event) =>
    acceptsSettingsRequest(event, window) ? snapshot() : null,
  );
  ipcMain.handle("settings:change", async (event, request) => {
    if (!acceptsSettingsRequest(event, window)) return null;
    const settings = readSettings(userData);
    const profile = activeProfile(settings);
    switch (request?.kind) {
      case "mayhem-overlay": {
        if (!overlayAvailable || typeof request.enabled !== "boolean")
          throw new Error("Overlay setting unavailable.");
        writeSettings(userData, { ...settings, mayhemOverlay: request.enabled });
        try {
          setOverlay(request.enabled);
        } catch (error) {
          writeSettings(userData, settings);
          throw error;
        }
        break;
      }
      case "connect": {
        const response = await fetch(origin + "/api/profile/connect", {
          method: "POST",
          signal: AbortSignal.timeout(35000),
        });
        if (!response.ok) throw new Error((await response.json()).error);
        break;
      }
      case "default-library": {
        const library = defaultLibrary(userData, profile);
        if (profile.library !== library) {
          profile.library = library;
          restartWith(settings);
        }
        break;
      }
      case "create": {
        if (typeof request.name !== "string") break;
        const name = request.name.trim().slice(0, 60);
        if (
          !name ||
          settings.profiles.some((entry) => entry.name.toLowerCase() === name.toLowerCase())
        )
          break;
        const id = randomUUID();
        settings.profiles.push({
          id,
          name,
          library: path.join(userData, "profiles", id),
          league: "",
        });
        writeSettings(userData, settings);
        break;
      }
      case "switch":
        if (
          settings.active !== request.id &&
          settings.profiles.some((entry) => entry.id === request.id)
        ) {
          restartWith({ ...settings, active: request.id });
        }
        break;
      case "league":
      case "library": {
        const league = request.kind === "league";
        const selection = await dialog.showOpenDialog(window, {
          title: league
            ? "Choose the League of Legends installation"
            : "Choose a parent folder for this library",
          properties: ["openDirectory"],
        });
        if (selection.canceled || !selection.filePaths[0]) break;
        const target = path.resolve(selection.filePaths[0]);
        if (league) {
          if (!fs.existsSync(path.join(target, "LeagueClient.exe")))
            throw new Error("Choose the folder containing LeagueClient.exe.");
          profile.league = target;
        } else {
          const folder = path.join(target, "Match History Library - " + profile.id);
          if (
            path.relative(profile.library, folder).split(path.sep)[0] !== ".." &&
            path.parse(folder).root.toLowerCase() === path.parse(profile.library).root.toLowerCase()
          ) {
            throw new Error("Choose a parent folder outside the active library.");
          }
          profile.library = folder;
        }
        restartWith(settings);
        break;
      }
      case "default-league":
        if (profile.league) {
          profile.league = "";
          restartWith(settings);
        }
        break;
    }
    return snapshot();
  });
}

module.exports = { acceptsSettingsRequest, activeProfile, configureSettings, readSettings };
