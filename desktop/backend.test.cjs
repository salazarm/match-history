"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { health, ensureBackend } = require("./backend.cjs");

test("attaches only to this replay library and never stops an existing service", async () => {
  const root = process.cwd();
  const server = http.createServer((_request, response) => {
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ service: "match-history", ready: true, root }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const port = server.address().port;
    const origin = `http://127.0.0.1:${port}`;
    assert.equal(await health(origin, `${root}/another-library`), false);
    const backend = await ensureBackend(root, { port });
    assert.equal(backend.owned, false);
    backend.stop();
    assert.equal(await health(origin, root), true);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test("cancelled startup does not launch a service", async () => {
  const signal = AbortSignal.abort(new Error("Window closed"));
  await assert.rejects(ensureBackend(process.cwd(), { signal }), /Window closed/);
});
