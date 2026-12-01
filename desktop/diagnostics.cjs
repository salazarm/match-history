"use strict";
const fs = require("node:fs");
const path = require("node:path");
function createLogger(root) {
  const folder = path.join(root, "logs");
  return function record(kind, details = {}) {
    try {
      fs.mkdirSync(folder, { recursive: true });
      const target = path.join(folder, "desktop.jsonl");
      const line = `${JSON.stringify(
        { at: new Date().toISOString(), kind, ...details },
        (_key, value) => (typeof value === "string" ? value.slice(0, 8000) : value),
      )}\n`;
      if (
        fs.existsSync(target) &&
        fs.statSync(target).size + Buffer.byteLength(line) > 1024 * 1024
      ) {
        const oldest = path.join(folder, "desktop.2.jsonl");
        if (fs.existsSync(oldest)) fs.unlinkSync(oldest);
        const previous = path.join(folder, "desktop.1.jsonl");
        if (fs.existsSync(previous)) fs.renameSync(previous, oldest);
        fs.renameSync(target, previous);
      }
      fs.appendFileSync(target, line, "utf8");
    } catch (error) {
      console.error("Could not write local diagnostics:", error.message);
    }
  };
}
module.exports = { createLogger };
