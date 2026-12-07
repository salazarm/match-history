import { Effect } from "effect";
import { afterEach, expect, it, vi } from "vitest";
import { z } from "zod";
import { getMatch, playSavedReplay, streamEvents } from "./client";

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
