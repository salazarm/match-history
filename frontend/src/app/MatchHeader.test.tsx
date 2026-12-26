import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Effect } from "effect";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import { playSavedReplay } from "../api/client";
import { HttpRejection } from "../api/transport";
import { MatchDataSchema } from "../domain/model";
import { MatchHeader } from "./MatchHeader";
import { useUiStore } from "./store";

vi.mock("../api/client", () => ({
  getMatch: vi.fn(),
  getSummoner: vi.fn(async () => ({ name: "DetectedPlayer#NA1" })),
  playSavedReplay: vi.fn(),
}));
beforeEach(() => {
  vi.mocked(playSavedReplay).mockReset();
  useUiStore.setState({ toasts: [] });
});
it("shows the detected summoner, date and mode without replay identifiers", async () => {
  const client = new QueryClient();
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "private-replay.rofl",
    analysisReady: true,
    result: "victory",
    playedAt: "2026-11-30T15:00:00Z",
    queueId: 2400,
    mapId: 12,
    players: [
      {
        id: 1,
        champion: "Lux",
        summoner: "Public",
        team: "100",
        kills: 0,
        deaths: 0,
        expected: 100,
        decoded: 100,
      },
    ],
    events: [[20, 1, 1, 100, null, "spell"]],
    eliminations: [],
  });
  client.setQueryData(["match", "NA1_123"], data);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/matches/NA1_123.html"]}>
        <MatchHeader />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const header = screen.getByTestId("app-header");
  expect(await within(header).findByText("DetectedPlayer#NA1")).toBeTruthy();
  expect(within(header).getByText("ARAM: Mayhem · Howling Abyss")).toBeTruthy();
  expect(header.textContent).not.toContain("damage totals matched");
  expect(header.querySelector("time")?.getAttribute("datetime")).toBe(data.playedAt);
  expect(header.textContent).not.toContain("LOCAL REPLAY");
  expect(header.textContent).not.toContain("private-replay.rofl");
});
it("reserves metadata while loading", () => {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/matches/NA1_123.html"]}>
        <MatchHeader />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("region", { name: "Match information" }).getAttribute("aria-busy")).toBe(
    "true",
  );
  expect(screen.getByText("Opening match details…")).toBeTruthy();
});

it("does not call coincidentally equal zero totals verified when damage evidence is absent", () => {
  const client = new QueryClient();
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "private.rofl",
    analysisReady: true,
    players: [
      {
        id: 1,
        champion: "Lux",
        summoner: "Public",
        team: "100",
        kills: 0,
        deaths: 0,
        expected: 0,
        decoded: 0,
      },
    ],
    events: [],
    eliminations: [],
  });
  client.setQueryData(["match", "NA1_123"], data);
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/matches/NA1_123.html"]}>
        <MatchHeader />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("note", { name: "Data quality" }).textContent).toBe(
    "No damage observations",
  );
});

function renderPlaybackHeader() {
  const client = new QueryClient();
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "private.rofl",
    analysisReady: true,
    players: [],
    events: [],
    eliminations: [],
  });
  client.setQueryData(["match", "NA1_123"], data);
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/matches/NA1_123.html"]}>
        <MatchHeader />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
it("plays only on explicit click, shows a pending state, and reports the accepted launch", async () => {
  let finish: (value: { status: "launch_requested"; message: string }) => void = () => {
    throw Error("Request not initialized");
  };
  vi.mocked(playSavedReplay).mockReturnValue(
    Effect.callback((resume) => {
      finish = (value) => resume(Effect.succeed(value));
    }),
  );
  renderPlaybackHeader();
  expect(playSavedReplay).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Play replay" }));
  expect(playSavedReplay).toHaveBeenCalledWith("NA1_123");
  expect(screen.getByRole("button", { name: "Opening…" }).getAttribute("disabled")).not.toBeNull();
  await act(async () => {
    finish({ status: "launch_requested", message: "Opening replay in League of Legends." });
  });
  await waitFor(() =>
    expect(useUiStore.getState().toasts[0]?.message).toBe("Opening replay in League of Legends."),
  );
  expect(screen.getByRole("button", { name: "Play replay" }).getAttribute("disabled")).toBeNull();
});
it("shows League playback failures without navigating or losing match metadata", async () => {
  vi.mocked(playSavedReplay).mockReturnValue(
    Effect.fail(
      new HttpRejection({
        path: "/play",
        status: 409,
        message: "Close the current game before opening a replay.",
      }),
    ),
  );
  renderPlaybackHeader();
  fireEvent.click(screen.getByRole("button", { name: "Play replay" }));
  await waitFor(() =>
    expect(useUiStore.getState().toasts[0]?.message).toContain("Close the current game"),
  );
  expect(screen.getByRole("heading", { name: "MATCH ANALYSIS" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Play replay" }).getAttribute("disabled")).toBeNull();
});
