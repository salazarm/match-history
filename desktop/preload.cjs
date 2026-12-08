const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("matchHistoryUpdates", {
  current: () => ipcRenderer.invoke("updates:current"),
  openReleases: () => ipcRenderer.invoke("updates:open-releases"),
  subscribe: (notify) => {
    const listener = (_event, state) => notify(state);
    ipcRenderer.on("updates:state", listener);
    return () => ipcRenderer.removeListener("updates:state", listener);
  },
});

contextBridge.exposeInMainWorld("matchHistorySettings", {
  read: () => ipcRenderer.invoke("settings:read"),
  change: (request) => ipcRenderer.invoke("settings:change", request),
});

if (process.argv.includes("--match-history-title-bar")) {
  contextBridge.exposeInMainWorld("matchHistoryTitleBar", true);
}
