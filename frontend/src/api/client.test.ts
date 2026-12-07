import { QueryClient } from "@tanstack/react-query";
import { Effect } from "effect";
import { afterEach, expect, it, vi } from "vitest";
import { z } from "zod";
import { getMatch, playSavedReplay, streamEvents } from "./client";
import { historyQuery, matchQuery, statsQuery } from "./queries";
import { ApiTransport } from "./transport";
import { refreshHistory } from "./workflows";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("delivers split events, then cancels and unlocks the reader on abort", async () => {
  const encoder = new TextEncoder();
  const cancel = vi.fn();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode('data: "rea'));
      controller.enqueue(encoder.encode('dy"\n\n'));
    },
    cancel,
  });
  const fetch = vi.fn().mockResolvedValue(new Response(body));
  vi.stubGlobal("fetch", fetch);
  const controller = new AbortController();
  const receive = vi.fn();
  const listening = streamEvents("/updates", z.string(), receive, controller.signal);

  await vi.waitFor(() => expect(receive).toHaveBeenCalledWith("ready"));
  controller.abort();
  await listening;

  expect(cancel).toHaveBeenCalledOnce();
  expect(body.locked).toBe(false);
  expect(fetch).toHaveBeenCalledOnce();
});

it("reconnects after a closed stream and stops reconnecting after abort", async () => {
  vi.useFakeTimers();
  const fetch = vi.fn(() => Promise.resolve(new Response("")));
  vi.stubGlobal("fetch", fetch);
  const controller = new AbortController();
  const listening = streamEvents("/updates", z.string(), vi.fn(), controller.signal);

  await vi.advanceTimersByTimeAsync(2999);
  expect(fetch).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(fetch).toHaveBeenCalledTimes(2);

  controller.abort();
  await listening;
  await vi.advanceTimersByTimeAsync(6000);
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("runs replay launch only when executed and preserves the server error", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValue(Response.json({ error: "Close the current game." }, { status: 409 }));
  vi.stubGlobal("fetch", fetch);

  const launch = playSavedReplay("NA1_123");
  expect(fetch).not.toHaveBeenCalled();
  await expect(Effect.runPromise(launch)).rejects.toThrow("Close the current game.");
  expect(fetch).toHaveBeenCalledWith(
    "/api/matches/NA1_123/play",
    expect.objectContaining({
      method: "POST",
      cache: "no-store",
    }),
  );
});

it("propagates query cancellation to the in-flight request", async () => {
  const abort = vi.fn();
  const fetch = vi.fn(
    (_path: string, options: RequestInit) =>
      new Promise<Response>((_, reject) => {
        options.signal?.addEventListener("abort", () => {
          abort();
          reject(new DOMException("Request aborted", "AbortError"));
        });
      }),
  );
  vi.stubGlobal("fetch", fetch);
  const controller = new AbortController();
  const result = getMatch("NA1_123", controller.signal);
  const rejected = expect(result).rejects.toBeDefined();
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledOnce());
  controller.abort();
  await rejected;
  expect(abort).toHaveBeenCalledOnce();
});

it.each([
  ["BackendUnavailable", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["MalformedJson", () => Promise.resolve(new Response("<html>"))],
  ["InvalidResponse", () => Promise.resolve(Response.json({ status: "unknown" }))],
  ["HttpRejection", () => Promise.resolve(new Response("<html>", { status: 503 }))],
])("distinguishes %s using an injected transport", async (tag, transport) => {
  const launch = playSavedReplay("NA1_123").pipe(Effect.provideService(ApiTransport, transport));
  await expect(Effect.runPromise(launch)).rejects.toMatchObject({ _tag: tag });
});

it("marks history and the changed match's cached data stale after a successful sync", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: Infinity } } });
  const history = historyQuery.queryKey;
  const changed = matchQuery("NA1_1").queryKey;
  const stats = statsQuery("NA1_1", "old").queryKey;
  const unchanged = matchQuery("NA1_2").queryKey;
  for (const key of [history, changed, stats, unchanged]) {
    client.setQueryData<unknown>(key, { cached: true });
  }

  const summary = await Effect.runPromise(
    refreshHistory(client).pipe(
      Effect.provideService(ApiTransport, async () =>
        Response.json({
          addedIds: ["NA1_3"],
          changedIds: ["NA1_1"],
        }),
      ),
    ),
  );

  expect(summary).toEqual({ added: 1, changed: 1 });
  for (const key of [history, changed, stats]) {
    expect(client.getQueryState(key)?.isInvalidated).toBe(true);
  }
  expect(client.getQueryState(unchanged)?.isInvalidated).toBe(false);
});
