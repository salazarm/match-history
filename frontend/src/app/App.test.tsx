import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Effect } from "effect";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getAdvancedStats,
  getCatalog,
  getHistory,
  getMatch,
  requestAnalysis,
  requestPositions,
  streamEvents,
} from "../api/client";
import { matchKey } from "../api/queries";
import {
  AdvancedStatsSchema,
  CatalogSchema,
  HistorySchema,
  MatchDataSchema,
} from "../domain/model";
import { App } from "./App";
import { useUiStore } from "./store";

vi.mock("../api/client", () => ({
  getAdvancedStats: vi.fn(),
  getCatalog: vi.fn(),
  getHistory: vi.fn(),
  getSummoner: vi.fn(async () => ({ name: null })),
  getMatch: vi.fn(),
  requestPositions: vi.fn(),
  requestAnalysis: vi.fn(),
  syncHistory: vi.fn(),
  streamEvents: vi.fn(),
  reportError: vi.fn(),
}));
const stats = AdvancedStatsSchema.parse({
  schema: "league-advanced-stats/v1",
  matchId: "NA1_1",
  final: [],
  snapshots: [],
});
const data = MatchDataSchema.parse({
  matchId: "NA1_1",
  revision: "one",
  duration: 120,
  version: "16.23",
  file: "anonymous.rofl",
  analysisReady: true,
  result: "victory",
  mapId: 12,
  positionSource: "recorded",
  players: [
    {
      id: 1,
      champion: "Ashe",
      summoner: "Player#NA",
      team: "100",
      isSelf: true,
      kills: 1,
      deaths: 0,
      assists: 0,
      expected: 100,
      decoded: 100,
    },
    {
      id: 2,
      champion: "Lux",
      summoner: "Opponent#NA",
      team: "200",
      kills: 0,
      deaths: 1,
      assists: 0,
      expected: 0,
      decoded: 0,
    },
  ],
  events: [[10, 1, 2, 100, null, "spell"]],
  eliminations: [{ time: 20, killer: 1, victim: 2, assists: [], position: { x: 6000, y: 6000 } }],
  advancedStats: stats,
  matchDetails: {
    players: [
      { id: 1, values: {}, items: [], spells: [], augments: [] },
      { id: 2, values: {}, items: [], spells: [], augments: [] },
    ],
    teams: [],
    events: [],
  },
});
const history = HistorySchema.parse({
  schema: "league-history/v1",
  updatedAt: "one",
  matches: [
    {
      matchId: data.matchId,
      build: "16.23",
      graphReady: true,
      summary: {
        durationSeconds: 120,
        queueId: 2400,
        selfParticipantId: 1,
        participants: data.players.map((player) => ({
          id: player.id,
          champion: player.champion,
          summonerName: player.summoner,
          team: Number(player.team),
          kills: player.kills,
          deaths: player.deaths,
          assists: player.assists,
          championDamage: player.expected,
          win: player.team === "100",
        })),
      },
    },
  ],
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/");
  useUiStore.setState({
    sessions: {},
    history: {
      search: "",
      availability: "all",
      outcome: "all",
      mode: "all",
      page: 0,
      scroll: 0,
      filtersOpen: false,
    },
    progress: {},
    toasts: [],
  });
  vi.mocked(getMatch).mockResolvedValue(data);
  vi.mocked(getHistory).mockResolvedValue(history);
  vi.mocked(getCatalog).mockResolvedValue(
    CatalogSchema.parse({ items: {}, spells: {}, augments: {}, runes: {} }),
  );
  vi.mocked(getAdvancedStats).mockResolvedValue(stats);
  vi.mocked(requestPositions).mockReturnValue(Effect.succeed({ events: data.eliminations }));
  vi.mocked(streamEvents).mockImplementation(
    (_path, _schema, _receive, signal) =>
      new Promise<void>((resolve) => {
        if (signal.aborted) resolve();
        else signal.addEventListener("abort", () => resolve(), { once: true });
      }),
  );
});
function mount({
  entry = "/matches/NA1_1.html",
  cached = true,
}: {
  entry?: string;
  cached?: boolean;
} = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  if (cached) client.setQueryData(matchKey(data.matchId), data);
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, client };
}
describe("React application lifecycle", () => {
  it("opens a warm report immediately without a loading frame", () => {
    mount();
    expect(screen.getByRole("heading", { name: "Scoreboard" })).toBeTruthy();
    expect(screen.queryByRole("status", { name: "Opening match details" })).toBeNull();
    expect(getMatch).not.toHaveBeenCalled();
  });
  it("retries a failed first read in the same shell", async () => {
    vi.mocked(getMatch).mockRejectedValueOnce(new Error("Report unavailable"));
    mount({ cached: false });
    const header = screen.getByTestId("app-header");
    const overview = screen.getByRole("tab", { name: "OVERVIEW" });
    expect(overview.hasAttribute("disabled")).toBe(true);
    await screen.findByText("Report unavailable");
    expect(screen.getByText("Match unavailable")).toBeTruthy();
    expect(
      screen.getByRole("region", { name: "Match information" }).getAttribute("aria-busy"),
    ).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("button", { name: "Inspect Ashe, Player#NA, you" });
    expect(screen.getByRole("tab", { name: "OVERVIEW" })).toBe(overview);
    expect(overview.hasAttribute("disabled")).toBe(false);
    expect(screen.getByTestId("app-header")).toBe(header);
  });
  it("ignores a late first response after opening another match", async () => {
    let finish: (value: typeof data) => void = () => {
      throw Error("First request missing");
    };
    vi.mocked(getMatch).mockImplementationOnce(
      () =>
        new Promise<typeof data>((resolve) => {
          finish = resolve;
        }),
    );
    vi.mocked(getHistory).mockResolvedValueOnce(
      HistorySchema.parse({ ...history, matches: [{ ...history.matches[0], matchId: "NA1_2" }] }),
    );
    vi.mocked(getMatch).mockResolvedValue({ ...data, matchId: "NA1_2", result: "defeat" });
    mount({ cached: false });
    fireEvent.click(screen.getByRole("link", { name: "Back to match history" }));
    fireEvent.click(await screen.findByRole("link", { name: "Match details" }));
    await screen.findByText(/DEFEAT ·/);
    await act(async () => finish(data));
    expect(screen.getByText(/DEFEAT ·/)).toBeTruthy();
    expect(screen.queryByText(/VICTORY ·/)).toBeNull();
  });
  it("keeps Actions selected as a summary becomes a full report", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    vi.mocked(getMatch).mockResolvedValueOnce({ ...data, analysisReady: false, events: [] });
    const { client } = mount({ cached: false });
    await screen.findByRole("button", { name: "Download & analyze" });
    expect(screen.getByRole("tab", { name: "GRAPHS" }).hasAttribute("disabled")).toBe(true);
    const actions = screen.getByRole("tab", { name: "ACTIONS" });
    fireEvent.click(actions);
    const panel = screen.getByRole("tabpanel", { name: "ACTIONS" });
    vi.mocked(requestAnalysis).mockReturnValue(Effect.succeed({}));
    fireEvent.click(screen.getByRole("button", { name: "Download & analyze" }));
    await screen.findByText("Queued for analysis");
    expect(screen.getByRole("button", { name: /Processing/ }).hasAttribute("disabled")).toBe(true);
    act(() =>
      useUiStore
        .getState()
        .setProgress(data.matchId, { status: "analyzing", message: "Analyzing replay" }),
    );
    expect(screen.getAllByText("Analyzing replay")).toHaveLength(1);
    act(() =>
      useUiStore
        .getState()
        .setProgress(data.matchId, { status: "failed", message: "Replay unavailable" }),
    );
    expect(screen.getByText("Replay unavailable")).toBeTruthy();
    expect(screen.queryByText("Analyzing replay")).toBeNull();
    await act(async () => {
      useUiStore.getState().setProgress(data.matchId, null);
      client.setQueryData(matchKey(data.matchId), { ...data, revision: "full" });
    });
    await screen.findByRole("group", { name: "Action timeline view" });
    expect(actions.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tabpanel", { name: "ACTIONS" })).toBe(panel);
    expect(screen.getByRole("tab", { name: "GRAPHS" }).hasAttribute("disabled")).toBe(false);
  });
  it("navigates history to match and back without replacing the header", async () => {
    mount({ entry: "/history.html" });
    const header = screen.getByTestId("app-header"),
      icon = header.querySelector("img");
    fireEvent.click(await screen.findByRole("link", { name: "Match details" }));
    await screen.findByRole("heading", { name: "Scoreboard" });
    expect(screen.getByTestId("app-header")).toBe(header);
    expect(header.querySelector("img")).toBe(icon);
    fireEvent.click(screen.getByRole("link", { name: "Back to match history" }));
    await screen.findByRole("textbox", { name: "Search match history" });
    expect(screen.getByTestId("app-header")).toBe(header);
    expect(header.querySelector("img")).toBe(icon);
  });
  it("resets the detail route when leaving for history and reopens at Overview and the top", async () => {
    mount();
    await screen.findByRole("heading", { name: "Scoreboard" });
    fireEvent.click(screen.getByRole("tab", { name: "GRAPHS" }));
    const content = document.querySelector(".match-content");
    if (!(content instanceof HTMLElement)) throw Error("Missing detail content");
    content.scrollTop = 220;
    act(() =>
      useUiStore.getState().updateSession(data.matchId, { metric: "interval", interval: 30 }),
    );
    fireEvent.click(screen.getByRole("link", { name: "Back to match history" }));
    await screen.findByRole("textbox", { name: "Search match history" });
    expect(useUiStore.getState().sessions[data.matchId]).toBeUndefined();
    fireEvent.click(await screen.findByRole("link", { name: "Match details" }));
    await screen.findByRole("heading", { name: "Scoreboard" });
    expect(screen.getByRole("tab", { name: "OVERVIEW" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    const restored = document.querySelector(".match-content");
    if (!(restored instanceof HTMLElement)) throw Error("Missing detail content");
    expect(restored.scrollTop).toBe(0);
    expect(useUiStore.getState().sessions[data.matchId]?.metric).toBe("cumulative");
  });
  it("updates progress without remounting the overview or refetching the match", async () => {
    mount();
    const heading = await screen.findByRole("heading", { name: "Scoreboard" }),
      header = screen.getByTestId("app-header");
    fireEvent.click(screen.getByRole("button", { name: "Inspect Ashe, Player#NA, you" }));
    const drawer = screen.getByRole("complementary", { name: "Ashe player details" }),
      requests = vi.mocked(getMatch).mock.calls.length;
    act(() =>
      useUiStore
        .getState()
        .setProgress(data.matchId, { status: "analyzing", message: "Analyzing recorded events" }),
    );
    expect(screen.getByText("Analyzing recorded events")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Scoreboard" })).toBe(heading);
    expect(screen.getByRole("complementary", { name: "Ashe player details" })).toBe(drawer);
    expect(screen.getByTestId("app-header")).toBe(header);
    expect(getMatch).toHaveBeenCalledTimes(requests);
  });
  it("preserves a local killmap window and tab scroll across Activity switches", async () => {
    const view = mount();
    await screen.findByRole("heading", { name: "Scoreboard" });
    fireEvent.click(screen.getByRole("tab", { name: "KILL MAP" }));
    const handle = await screen.findByRole("slider", { name: "Kill map interval: start" });
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(handle.getAttribute("aria-valuenow")).toBe("5");
    const content = view.container.querySelector(".match-content");
    if (!(content instanceof HTMLElement)) throw Error("Missing scroll container");
    content.scrollTop = 125;
    fireEvent.click(screen.getByRole("tab", { name: "OVERVIEW" }));
    content.scrollTop = 40;
    fireEvent.click(screen.getByRole("tab", { name: "KILL MAP" }));
    expect(
      screen
        .getByRole("slider", { name: "Kill map interval: start" })
        .getAttribute("aria-valuenow"),
    ).toBe("5");
    expect(content.scrollTop).toBe(125);
  });
  it("retains graph settings, selected tab and header when a completed snapshot arrives", async () => {
    const { client } = mount();
    await screen.findByRole("heading", { name: "Scoreboard" });
    const header = screen.getByTestId("app-header");
    fireEvent.click(screen.getByRole("tab", { name: "GRAPHS" }));
    fireEvent.click(screen.getByRole("radio", { name: "Damage per interval" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Damage interval" }), {
      target: { value: "30" },
    });
    fireEvent.keyDown(screen.getByRole("slider", { name: "Graph time window: start" }), {
      key: "ArrowRight",
    });
    await act(async () => {
      client.setQueryData(matchKey(data.matchId), { ...data, revision: "two", result: "defeat" });
    });
    expect(await screen.findByText(/DEFEAT ·/)).toBeTruthy();
    expect(screen.getByRole("tab", { name: "GRAPHS" }).getAttribute("aria-selected")).toBe("true");
    const metric = screen.getByRole("radio", { name: "Damage per interval" });
    if (!(metric instanceof HTMLInputElement)) throw Error("Missing metric input");
    expect(metric.checked).toBe(true);
    expect(useUiStore.getState().sessions[data.matchId]?.interval).toBe(30);
    expect(
      screen
        .getByRole("slider", { name: "Graph time window: start" })
        .getAttribute("aria-valuenow"),
    ).toBe("5");
    expect(screen.getByTestId("app-header")).toBe(header);
  });
  it("keeps the last usable match visible when refresh fails", async () => {
    const { client } = mount();
    const heading = await screen.findByRole("heading", { name: "Scoreboard" });
    fireEvent.click(screen.getByRole("button", { name: "Inspect Ashe, Player#NA, you" }));
    const drawer = screen.getByRole("complementary", { name: "Ashe player details" });
    const panel = screen.getByRole("tabpanel", { name: "OVERVIEW" });
    panel.scrollTop = 76;
    vi.mocked(getMatch).mockRejectedValueOnce(new Error("Temporary read failure"));
    await act(async () => {
      await client.refetchQueries({ queryKey: matchKey(data.matchId) });
    });
    await screen.findByText("Could not refresh analysis. Showing your last loaded results.");
    expect(screen.getByRole("heading", { name: "Scoreboard" })).toBe(heading);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /Retry/ })).toBeNull());
    expect(screen.getByRole("complementary", { name: "Ashe player details" })).toBe(drawer);
    expect(panel.scrollTop).toBe(76);
  });
  it("restores saved scroll after an initially pending match resolves", async () => {
    useUiStore.getState().ensureSession(data.matchId, data.duration, [1, 2]);
    useUiStore.getState().updateSession(data.matchId, { scroll: { overview: 140 } });
    let resolveMatch: (value: typeof data) => void = () => {
      throw Error("Deferred request not initialized");
    };
    vi.mocked(getMatch).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveMatch = resolve;
        }),
    );
    const view = mount({ cached: false });
    expect(screen.getByRole("status", { name: "Opening match details" })).toBeTruthy();
    await act(async () => resolveMatch(data));
    await screen.findByRole("heading", { name: "Scoreboard" });
    await waitFor(() => {
      const content = view.container.querySelector(".match-content");
      if (!(content instanceof HTMLElement)) throw Error("Missing scroll container");
      expect(content.scrollTop).toBe(140);
    });
  });
});
