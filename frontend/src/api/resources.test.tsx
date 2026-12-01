import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useUiStore } from "../app/store";
import {
  type AdvancedStats,
  AdvancedStatsSchema,
  type MatchData,
  MatchDataSchema,
} from "../domain/model";
import { useMatch, useMatchStats } from "./resources";

const mocked = vi.hoisted(() => {
  let resolveInitial: (data: MatchData) => void = () => {
    throw Error("Deferred request is not initialized");
  };
  const initial = new Promise<MatchData>((resolve) => {
    resolveInitial = resolve;
  });
  const events: Array<(value: { revision: string; progress: null }) => void> = [];
  return {
    initial,
    resolveInitial: (data: MatchData) => resolveInitial(data),
    events,
    getMatch: vi.fn<() => Promise<MatchData>>(),
    getAdvancedStats: vi.fn<() => Promise<AdvancedStats>>(),
  };
});
vi.mock("./client", () => ({
  getMatch: mocked.getMatch,
  getCatalog: vi.fn(),
  getHistory: vi.fn(),
  getAdvancedStats: mocked.getAdvancedStats,
  streamEvents: (
    _path: string,
    _schema: unknown,
    receive: (value: { revision: string; progress: null }) => void,
  ) => {
    mocked.events.push(receive);
    return new Promise<void>(() => {});
  },
}));
function Probe() {
  const query = useMatch("NA1_123");
  return <output>{query.data?.revision ?? "pending"}</output>;
}
const fixture = (revision: string) =>
  MatchDataSchema.parse({
    matchId: "NA1_123",
    revision,
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: revision === "complete",
    players: [],
    events: [],
    eliminations: [],
  });
beforeEach(() => {
  mocked.getMatch.mockReset();
  mocked.getAdvancedStats.mockReset();
  mocked.events.length = 0;
  useUiStore.setState({ progress: {}, toasts: [] });
});
it("applies a completion event received while the initial match request is still pending", async () => {
  const old = fixture("summary"),
    ready = fixture("complete");
  mocked.getMatch.mockReturnValueOnce(mocked.initial).mockResolvedValue(ready);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  render(
    <QueryClientProvider client={client}>
      <Probe />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(mocked.getMatch).toHaveBeenCalledTimes(1));
  expect(screen.getByText("pending")).toBeTruthy();
  await act(async () => {
    mocked.events[0]?.({ revision: "complete", progress: null });
    mocked.resolveInitial(old);
  });
  await waitFor(() => expect(screen.getByText("complete")).toBeTruthy());
  expect(mocked.getMatch).toHaveBeenCalledTimes(2);
  expect(client.getQueryData<MatchData>(["match", "NA1_123"])?.analysisReady).toBe(true);
  await waitFor(() => expect(useUiStore.getState().toasts).toHaveLength(1));
});

function StatsProbe({ initial, revision }: { initial?: AdvancedStats; revision: string }) {
  const stats = useMatchStats("NA1_123", initial, revision);
  return (
    <>
      <output>{String(stats.data?.final[0]?.values.totalHeal ?? "missing")}</output>
      <button type="button" onClick={stats.load}>
        Load counters
      </button>
    </>
  );
}
const statsFixture = (healing: number) =>
  AdvancedStatsSchema.parse({
    schema: "league-advanced-stats/v1",
    matchId: "NA1_123",
    final: [{ id: 1, values: { totalHeal: healing } }],
    snapshots: [],
  });
it("uses newer normalized statistics after publication instead of retaining the earlier query initialData", () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const old = statsFixture(10),
    latest = statsFixture(100);
  const view = render(
    <QueryClientProvider client={client}>
      <StatsProbe initial={old} revision="summary" />
    </QueryClientProvider>,
  );
  expect(screen.getByText("10")).toBeTruthy();
  view.rerender(
    <QueryClientProvider client={client}>
      <StatsProbe initial={latest} revision="complete" />
    </QueryClientProvider>,
  );
  expect(screen.getByText("100")).toBeTruthy();
});
it("does not mask a new publication with counters fetched for the earlier revision", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  mocked.getAdvancedStats
    .mockResolvedValueOnce(statsFixture(75))
    .mockResolvedValue(statsFixture(100));
  const view = render(
    <QueryClientProvider client={client}>
      <StatsProbe revision="summary" />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Load counters" }));
  await waitFor(() => expect(screen.getByText("75")).toBeTruthy());
  view.rerender(
    <QueryClientProvider client={client}>
      <StatsProbe revision="complete" />
    </QueryClientProvider>,
  );
  expect(screen.getByText("missing")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Load counters" }));
  await waitFor(() => expect(screen.getByText("100")).toBeTruthy());
  expect(mocked.getAdvancedStats).toHaveBeenCalledTimes(2);
});
