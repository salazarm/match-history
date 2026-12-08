"use strict";
const fs = require("node:fs/promises");
const path = require("node:path");
const mime = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".map": "application/json",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
};
function createResourceHandler(root, getOrigin, fetchBackend, record = () => {}) {
  const assets = new Map();
  let assetBytes = 0;
  const assetBudget = 32 * 1024 * 1024;
  return async function handle(request) {
    try {
      const url = new URL(request.url);
      const pathname = decodeURIComponent(url.pathname);
      if (
        url.hostname !== "app" ||
        pathname.includes("\\") ||
        pathname.includes("\0") ||
        pathname.split("/").includes("..")
      )
        return new Response("Not found", { status: 404 });
      const shell =
        pathname === "/" ||
        pathname === "/history.html" ||
        pathname === "/settings.html" ||
        /^\/matches\/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html$/.test(pathname);
      const name = shell ? "renderer/index.html" : pathname.slice(1);
      if (
        request.method === "GET" &&
        (shell ||
          ((name.startsWith("assets/") || name.startsWith("renderer/")) &&
            mime[path.extname(name)]))
      ) {
        let body = assets.get(name);
        if (body) {
          assets.delete(name);
          assets.set(name, body);
        } else {
          body = await fs.readFile(path.join(root, name));
          if (name.startsWith("assets/") && body.length <= assetBudget) {
            const previous = assets.get(name);
            if (previous) assetBytes -= previous.length;
            assets.set(name, body);
            assetBytes += body.length;
            while (assetBytes > assetBudget) {
              const oldest = assets.keys().next().value;
              assetBytes -= assets.get(oldest).length;
              assets.delete(oldest);
            }
          }
        }
        return new Response(body, {
          headers: {
            "Content-Type": mime[path.extname(name)],
            "Cache-Control": name.startsWith("assets/") ? "private, max-age=86400" : "no-store",
          },
        });
      }
      const artwork = /^\/api\/artwork\/([A-Za-z0-9]{1,40})\/([0-9]{1,9})\.jpg$/.exec(pathname);
      if (request.method === "GET" && artwork) {
        try {
          const body = await fs.readFile(
            path.join(root, "cache", "artwork", `${artwork[1]}_${Number(artwork[2])}.jpg`),
          );
          return new Response(body, {
            headers: { "Content-Type": "image/jpeg", "Cache-Control": "no-store" },
          });
        } catch (error) {
          if (error.code !== "ENOENT") throw error;
        }
      }
      const dynamic =
        pathname === "/cache/index.json" ||
        /^\/matches\/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html$/.test(pathname) ||
        pathname.startsWith("/api/");
      if (!dynamic || !["GET", "POST"].includes(request.method))
        return new Response("Not found", { status: 404 });
      const origin = getOrigin();
      if (!origin) return new Response("Analysis service is starting", { status: 503 });
      const options = { method: request.method, headers: {}, signal: request.signal };
      const contentType = request.headers.get("content-type");
      if (contentType) options.headers["Content-Type"] = contentType;
      if (request.method === "POST") options.body = Buffer.from(await request.arrayBuffer());
      return await fetchBackend(origin + pathname + url.search, options);
    } catch (error) {
      if (error.name === "AbortError") return new Response("Request cancelled", { status: 499 });
      record("protocol-error", { page: request.url, message: error.message, stack: error.stack });
      return new Response("This resource could not be opened. See local diagnostics.", {
        status: 503,
        headers: { "Content-Type": "text/plain" },
      });
    }
  };
}
module.exports = { createResourceHandler };
