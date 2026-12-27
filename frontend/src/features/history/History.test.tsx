import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Effect } from "effect";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getMatch, request, syncHistory } from "../../api/client";
import { useUiStore } from "../../app/store";
import { HistorySchema } from "../../domain/model";
import { filterHistory, History, IndividualRow } from "./History";

const fixture = HistorySchema.parse({
  schema: "league-history/v1",
  updatedAt: "revision-one",
  matches: Array.from({ length: 17 }, (_, i) => ({
    matchId: `NA1_${i + 1}`,
    build: "16.23.841.8428",
    graphReady: i % 2 === 0,
    damageInstancesReady: i % 3 === 0,
    summary: {
      durationSeconds: 600,
      queueId: 2400,
      selfParticipantId: 1,
      participants: [
        {
          id: 1,
          champion: "Ashe",
          summonerName: "Player#NA",
          team: 100,
          kills: 3,
          deaths: 1,
          assists: 5,
          championDamage: 5000,
          win: i % 2 === 0,
        },
        {
          id: 2,
          champion: "Lux",
          summonerName: "Opponent#NA",
          team: 200,
          kills: 1,
          deaths: 3,
          assists: 0,
          championDamage: 4000,
          win: i % 2 !== 0,
        },
      ],
    },
  })),
});
vi.mock("../../api/resources", () => ({
  useHistory: () => ({
    data: fixture,
    isPending: false,
    error: null,
    refetch: vi.fn(async () => ({ data: fixture })),
  }),
  useCatalog: () => ({ data: undefined }),
}));
vi.mock("../../api/assets", () => ({ warmMatch: vi.fn() }));
vi.mock("../../api/client", () => ({
  getMatch: vi.fn(async () => {
    throw new Error("Match prefetch is unavailable in this fixture");
  }),
  request: vi.fn(() => Effect.succeed({ saved: true })),
  requestAnalysis: vi.fn(),
  syncHistory: vi.fn(),
}));

beforeEach(() =>
  useUiStore.setState({
    history: {
      search: "",
      availability: "all",
      outcome: "all",
      mode: "all",
      page: 0,
      scroll: 0,
      filtersOpen: false,
    },
    queue: undefined,
    progress: {},
    toasts: [],
  }),
);
function mount() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <History />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
describe("history", () => {
  it("manages queued matches across pages and separates active downloads", async () => {
    const queue = {
      ids: ["NA1_17", "NA1_2"],
      held: ["NA1_17"],
      paused: true,
      active: "NA1_1",
      retryAt: null,
      deferred: {},
    };
    useUiStore.setState({ queue });
    mount();
    const dialog = document.querySelector("dialog");
    if (!dialog) throw Error("Missing dialog");
    dialog.showModal = vi.fn();
    fireEvent.click(screen.getByText(/2 downloads queued/));
    expect(screen.getByText("Resume queue")).toBeTruthy();
    expect(screen.getAllByLabelText("Move up")[0]?.textContent).toBe("\u2191");
    expect(screen.getAllByLabelText("Move down")[0]?.textContent).toBe("\u2193");
    expect(screen.getByText(/2 downloads queued/).textContent).toBe(
      "2 downloads queued \u00b7 Paused",
    );
    expect(screen.getByText("Downloading")).toBeTruthy();
    expect(screen.getAllByText("Cancel")).toHaveLength(2);
    fireEvent.click(screen.getByText("Resume"));
    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        "/api/download-queue",
        expect.anything(),
        expect.objectContaining({ body: JSON.stringify({ action: "resume", matchId: "NA1_17" }) }),
      ),
    );
  });
  it("updates the download count as the queue drains", () => {
    const queue = {
      ids: Array.from({ length: 38 }, (_, i) => String(i)),
      held: [],
      paused: false,
      active: null,
      retryAt: null,
      deferred: {},
    };
    useUiStore.setState({ queue });
    mount();
    expect(screen.getByText("38 downloads queued")).toBeTruthy();
    act(() => useUiStore.setState({ queue: { ...queue, ids: ["1"] } }));
    expect(screen.getByText("1 download queued")).toBeTruthy();
    act(() => useUiStore.setState({ queue: { ...queue, ids: [] } }));
    expect(screen.getByText("0 downloads queued")).toBeTruthy();
    act(() => useUiStore.setState({ queue: undefined }));
  });
  it("distinguishes estimated downloads from a confirmed limit", () => {
    useUiStore.setState({ replayAllowance: { remaining: 1, limited: false } });
    mount();
    expect(screen.getByText("Est. 1 replay download left today")).toBeTruthy();
    act(() => useUiStore.setState({ replayAllowance: { remaining: 0, limited: true } }));
    expect(screen.getByText("0 replay downloads left today")).toBeTruthy();
    act(() => useUiStore.setState({ replayAllowance: undefined }));
  });
  it("shows portraits without loading every match report", async () => {
    vi.mocked(getMatch).mockClear();
    mount();
    const row = screen.getAllByTestId("history-row")[0];
    if (!row) throw new Error("Missing history row");
    expect(screen.getAllByRole("img", { name: "Ashe" })[0]?.getAttribute("src")).toBe(
      "/assets/champions/Ashe.png",
    );
    fireEvent.pointerEnter(row);
    await act(() => new Promise((resolve) => setTimeout(resolve, 175)));
    expect(getMatch).not.toHaveBeenCalled();
    fireEvent.focus(within(row).getByRole("link", { name: "Match details" }));
    await waitFor(() => expect(getMatch).toHaveBeenCalledTimes(1));
    expect(vi.mocked(getMatch).mock.calls[0]?.[0]).toBe("NA1_1");
  });
  it("reports exactly what an explicit sync refreshed", async () => {
    vi.mocked(syncHistory).mockReturnValue(
      Effect.succeed({ addedIds: ["NA1_18"], changedIds: ["NA1_1"] }),
    );
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe(
        "History updated · 1 new game · 1 refreshed",
      ),
    );
    expect(useUiStore.getState().toasts.some((toast) => toast.message.includes("1 new game"))).toBe(
      true,
    );
  });
  it("combines readiness, result, mode and search filters", () => {
    expect(
      filterHistory(fixture.matches, {
        search: "ashe",
        availability: "instances",
        outcome: "victory",
        mode: "2400",
      }).map((row) => row.matchId),
    ).toEqual(["NA1_1", "NA1_7", "NA1_13"]);
    expect(
      filterHistory(fixture.matches, {
        search: "absent",
        availability: "all",
        outcome: "all",
        mode: "all",
      }),
    ).toEqual([]);
  });
  it("uses fifteen rows per page and resets pagination on search", () => {
    mount();
    expect(screen.getAllByTestId("history-row")).toHaveLength(15);
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getAllByTestId("history-row")).toHaveLength(2);
    fireEvent.change(screen.getByRole("textbox", { name: "Search match history" }), {
      target: { value: "NA1_17" },
    });
    expect(screen.getAllByTestId("history-row")).toHaveLength(1);
    expect(screen.getByText("1 / 1")).toBeTruthy();
  });
  it("shows inline damage/KDA and highlights the self portrait", () => {
    const row = fixture.matches[0];
    if (!row) throw Error("Missing fixture");
    render(
      <MemoryRouter>
        <IndividualRow row={row} onWarm={vi.fn()} />
      </MemoryRouter>,
    );
    expect(screen.getByText("5,000")).toBeTruthy();
    expect(screen.getByText("3/1/5")).toBeTruthy();
    expect(screen.getByTitle("Player#NA, you").className).toContain("history-self");
    expect(screen.getByRole("link", { name: "Match details" }).getAttribute("href")).toBe(
      "/matches/NA1_1.html",
    );
  });
  it("does not restore stale scroll during a toolbar update before the scroll frame persists", () => {
    const view = mount(),
      list = view.container.querySelector(".history-list");
    if (!(list instanceof HTMLElement)) throw Error("Missing list");
    list.scrollTop = 120;
    fireEvent.scroll(list);
    fireEvent.click(screen.getByRole("button", { name: "Filters" }));
    expect(list.scrollTop).toBe(120);
  });
  it("keeps the list DOM and scroll position when progress changes", () => {
    const view = mount(),
      list = view.container.querySelector(".history-list");
    if (!(list instanceof HTMLElement)) throw Error("Missing list");
    list.scrollTop = 120;
    act(() => {
      useUiStore.getState().setProgress("NA1_1", { status: "analyzing", message: "Analyzing" });
    });
    expect(view.container.querySelector(".history-list")).toBe(list);
    expect(list.scrollTop).toBe(120);
  });
});

it("keeps analysis available for a graph without individual hits", () => {
  const row = fixture.matches[2];
  if (!row) throw Error("Missing fixture");
  render(
    <MemoryRouter>
      <IndividualRow row={row} onWarm={vi.fn()} />
    </MemoryRouter>,
  );
  expect(screen.getByText("Timeline available")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Download & analyze" })).toBeTruthy();
});

it("shows one automatic download status, then a retry for a failed analysis", () => {
  const row = fixture.matches[2];
  if (!row) throw Error("Missing fixture");
  useUiStore.getState().setProgress(row.matchId, {
    status: "downloading",
    message: "Downloading replay",
    downloadProgress: 42,
  });
  render(
    <MemoryRouter>
      <IndividualRow row={row} onWarm={vi.fn()} />
    </MemoryRouter>,
  );
  expect(screen.getByText("Downloading replay 42%")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.queryByText("Timeline available")).toBeNull();
  act(() =>
    useUiStore.getState().setProgress(row.matchId, {
      status: "failed",
      message: "Analysis failed: Current damage attribution does not reconcile",
    }),
  );
  expect(screen.getByText(/Replay saved/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Retry analysis" })).toBeTruthy();
});
