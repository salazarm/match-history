import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MatchDataSchema } from "../../domain/model";
import { Stats } from "./Stats";

const load = vi.hoisted(() => vi.fn());
vi.mock("../../api/resources", () => ({
  useMatchStats: () => ({ data: undefined, error: null, isLoading: false, load }),
}));
it("exposes provenance in a visible readout and keeps it available on keyboard focus", () => {
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: [
      {
        id: 1,
        champion: "Ashe",
        summoner: "One",
        team: "100",
        kills: 0,
        deaths: 0,
        assists: 0,
        expected: 100,
        decoded: 100,
      },
    ],
    events: [],
    eliminations: [],
  });
  render(<Stats data={data} />);
  const value = screen.getByRole("button", {
    name: "Ashe · Damage to champions: 100 — Final match summary",
  });
  fireEvent.focus(value);
  expect(screen.getByRole("note", { name: "Selected statistic source" }).textContent).toContain(
    "Damage to champions: 100 — Final match summary",
  );
  fireEvent.change(screen.getByRole("searchbox", { name: "Find a stat" }), {
    target: { value: "does not exist" },
  });
  expect(
    screen.getByText("No matching statistics. Try a different category or search."),
  ).toBeTruthy();
});

it("requests missing recorded counters again when the same match publishes a new revision", async () => {
  load.mockClear();
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: [],
    events: [],
    eliminations: [],
  });
  const view = render(<Stats data={data} />);
  await waitFor(() => expect(load).toHaveBeenCalledTimes(1));
  view.rerender(<Stats data={{ ...data, revision: "two" }} />);
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
});
