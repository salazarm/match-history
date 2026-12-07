import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MatchDataSchema } from "../../domain/model";
import { CrowdControlStats } from "./CrowdControlStats";
import { Stats } from "./Stats";

const load = vi.hoisted(() => vi.fn());
vi.mock("../../api/resources", () => ({
  useMatchStats: () => ({ data: undefined, error: null, isLoading: false, load }),
}));
it("clips observed control to the chosen window and counts overlapping time once per target", () => {
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: [],
    eliminations: [],
    events: [],
    casts: {
      status: "available",
      events: [],
      crowdControl: [
        { participantId: 1, targetId: 2, ability: "Dark Binding", kind: "root", start: 4, end: 7 },
        { participantId: 1, targetId: 2, ability: "Dark Binding", kind: "root", start: 6, end: 9 },
        { participantId: 1, targetId: 3, ability: "Dark Binding", kind: "root", start: 6, end: 9 },
      ],
    },
  });
  render(<CrowdControlStats data={data} range={{ from: 5, until: 8 }} />);
  expect(
    screen.getByRole("row", { name: "Unknown champion Dark Binding Root 3 2 5.00s" }),
  ).toBeTruthy();
});
it("separates landed skillshots, explicit misses, and unresolved casts", () => {
  const data = MatchDataSchema.parse({
    matchId: "NA1_123",
    revision: "one",
    duration: 120,
    version: "16.23",
    file: "NA1-123.rofl",
    analysisReady: true,
    players: [],
    eliminations: [],
    events: [[15, 1, 2, 20, null, "spell"]],
    casts: {
      status: "available",
      events: [
        {
          id: "hit",
          time: 14,
          participantId: 1,
          ability: "Arrow",
          skillshot: true,
          hitEventIndices: [0, 0],
        },
        {
          id: "miss",
          time: 30,
          participantId: 1,
          ability: "Arrow",
          skillshot: true,
          outcome: "missed",
        },
        {
          id: "unknown",
          time: 50,
          participantId: 1,
          ability: "Arrow",
          skillshot: true,
          hitEventIndices: [1],
        },
        {
          id: "hit-only",
          time: 14,
          participantId: 1,
          ability: "Needle",
          skillshot: true,
          hitEventIndices: [0],
        },
        {
          id: "root-only",
          time: 60,
          participantId: 1,
          ability: "Binding",
          skillshot: true,
          controlEventIndices: [0, 0],
        },
      ],
      crowdControl: [
        { participantId: 1, targetId: 2, ability: "Binding", kind: "root", start: 61, end: 63 },
      ],
    },
  });
  render(<Stats data={data} />);
  fireEvent.change(screen.getByRole("combobox", { name: "Statistics view" }), {
    target: { value: "skillshots" },
  });
  expect(screen.getByRole("row", { name: "Unknown champion Arrow 1 1 1" })).toBeTruthy();
  expect(screen.getByRole("row", { name: "Unknown champion Needle 1 — 0" })).toBeTruthy();
  expect(screen.getByRole("row", { name: "Unknown champion Binding 1 — 0" })).toBeTruthy();
});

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
