import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useUiStore } from "../../app/store";
import { MatchDataSchema } from "../../domain/model";
import { Spikes } from "../spikes/Spikes";
import { Actions } from "./Actions";

const data = MatchDataSchema.parse({
  matchId: "NA1_1",
  revision: "one",
  duration: 100,
  version: "test",
  file: "test.rofl",
  analysisReady: true,
  players: [
    {
      id: 1,
      champion: "Ashe",
      summoner: "Player#NA",
      team: "100",
      kills: 0,
      deaths: 0,
      expected: 10,
      decoded: 10,
    },
  ],
  events: [
    [20, 1, 2, 10, null, "attack"],
    [25, 1, 2, 5, null, "spell"],
  ],
  eliminations: [],
});
beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});
it("shows replay-verified ability coverage only in Casts", () => {
  const replay = MatchDataSchema.parse({
    ...data,
    casts: {
      status: "available",
      coverage: "verified-abilities",
      events: [{ id: "cast", time: 20, participantId: 1, ability: "Volley" }],
    },
  });
  render(<Actions data={replay} />);
  expect(screen.getByText("Showing abilities verified against replay cast totals.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Hits" }));
  expect(screen.queryByText("Showing abilities verified against replay cast totals.")).toBeNull();
});

describe("damage instance timeline", () => {
  it("filters actual instances and hides a deselected player lane", () => {
    render(<Actions data={data} />);
    expect(screen.getByText(/2 instances/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Attacks" }));
    expect(screen.getByText(/1 instance ·/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Ashe · Player" }));
    expect(screen.getByText("Select a player to see their timeline.")).toBeTruthy();
  });

  it("discloses ability damage for the displayed time window", () => {
    const replay = MatchDataSchema.parse({
      ...data,
      events: [
        [15, 1, 2, 30, null, "spell", "AsheVolley"],
        [20, 1, 2, 40, null, "spell", "AsheVolley"],
        [21, 1, 2, 12, null, "spell"],
        [22, 1, 2, 50, null, "attack", "AsheBasicAttack"],
        [60, 1, 2, 100, null, "spell", "AsheVolley"],
      ],
    });
    render(<Actions data={replay} range={{ from: 10, until: 30 }} />);
    expect(screen.queryByRole("table")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ability damage" }));
    expect(screen.getByRole("row", { name: "Ashe Volley 70" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Unidentified spell effects 12" })).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Spell effects" }));
    expect(screen.getByText("No identified ability damage in the current selection.")).toBeTruthy();
  });

  it("groups the replay effects of one ability and leaves unidentified damage separate", () => {
    const replay = MatchDataSchema.parse({
      ...data,
      players: [{ ...data.players[0], champion: "Kaisa" }],
      events: [
        [15, 1, 2, 12, null, "spell", "KaisaQLeftMissile1"],
        [16, 1, 2, 26, null, "spell", "KaisaQRightMissile2"],
        [18, 1, 2, 7, null, "spell", "KaisaQ"],
        [19, 1, 2, 33, null, "spell", "KaisaPassive"],
        [20, 1, 2, 20, null, "unknown"],
        [21, 1, 2, 80, null, "unknown", "Luden's Echo"],
      ],
    });
    render(<Actions data={replay} />);
    fireEvent.click(screen.getByRole("button", { name: "Ability damage" }));
    expect(screen.getByRole("row", { name: "Kaisa Icathian Rain 45" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Kaisa Second Skin 33" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Damage with unidentified effect 20" })).toBeTruthy();
  });

  it("includes confirmed item and augment effects in the selected time window", () => {
    const replay = MatchDataSchema.parse({
      ...data,
      events: [
        [15, 1, 2, 30, null, "unknown"],
        [16, 1, 2, 60, null, "unknown", "Luden's Echo"],
        [17, 1, 2, 10, null, "unknown"],
        [60, 1, 2, 100, null, "unknown"],
      ],
      itemDamage: [{ eventIndex: 1, itemId: 6655, participantId: 1 }],
      augmentDamage: {
        eventAttributions: [
          { eventIndex: 0, augmentId: 3048 },
          { eventIndex: 3, augmentId: 3048 },
        ],
        effectNames: { "3048": "Bouncing Bees" },
      },
    });
    render(<Actions data={replay} range={{ from: 10, until: 30 }} />);
    fireEvent.click(screen.getByRole("button", { name: "Ability damage" }));
    expect(screen.getByRole("row", { name: "Ashe Bouncing Bees (augment) 30" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Ashe Luden's Echo (item) 60" })).toBeTruthy();
    expect(screen.getByRole("row", { name: "Damage with unidentified effect 10" })).toBeTruthy();
  });
});

describe("cast timeline", () => {
  const replay = MatchDataSchema.parse({
    ...data,
    casts: {
      status: "available",
      events: [
        {
          id: "arrow",
          time: 24.5,
          participantId: 1,
          ability: "Enchanted Crystal Arrow",
          hitEventIndices: [1, 999],
        },
        { id: "volley", time: 42, participantId: 1, ability: "Volley" },
        { id: "missed", time: 50, participantId: 1, ability: "Missed arrow", outcome: "missed" },
      ],
    },
  });

  it("uses the Spike Analyzer checkboxes on every spike independently", () => {
    useUiStore.setState({ spikeTimelines: { casts: false, hits: true } });
    try {
      render(
        <Spikes
          data={MatchDataSchema.parse({
            ...replay,
            spikes: [
              { participantId: 1, start: 20, end: 30, damage: 15, dps: 1.5 },
              { participantId: 1, start: 40, end: 55, damage: 10, dps: 1 },
            ],
          })}
        />,
      );
      const casts = screen.getByRole("checkbox", { name: "Casts" });
      const hits = screen.getByRole("checkbox", { name: "Hits" });
      expect(screen.getAllByLabelText(/recorded damage instances/)).toHaveLength(2);
      expect(screen.queryByLabelText(/recorded casts/)).toBeNull();
      fireEvent.click(casts);
      expect(screen.getAllByLabelText(/recorded casts/)).toHaveLength(2);
      expect(screen.getAllByLabelText(/recorded damage instances/)).toHaveLength(2);
      fireEvent.click(hits);
      expect(screen.getAllByLabelText(/recorded casts/)).toHaveLength(2);
      expect(screen.queryByLabelText(/recorded damage instances/)).toBeNull();
      fireEvent.click(casts);
      expect(screen.queryByLabelText(/recorded casts/)).toBeNull();
    } finally {
      useUiStore.setState({ spikeTimelines: { casts: false, hits: true } });
    }
  });

  it("opens recorded cast details and reveals only linked damage", () => {
    render(<Actions data={replay} />);
    expect(screen.getByRole("button", { name: "Casts", pressed: true })).toBeTruthy();
    const castCanvas = screen.getByLabelText(/3 recorded casts/);
    expect(
      castCanvas.closest(".actions-grid")?.querySelector(".actions-labels")?.textContent,
    ).toContain("Ashe");
    expect(screen.queryByRole("list", { name: "Recorded casts" })).toBeNull();
    fireEvent.keyDown(castCanvas, { key: "Enter" });
    expect(screen.getByRole("complementary", { name: "Cast details" })).toBeTruthy();
    expect(screen.getByText("+0.50s · 5 damage")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show linked hits" }));
    const hitCanvas = screen.getByLabelText(/1 recorded damage instances/);
    expect(hitCanvas.getAttribute("style")).toBe(castCanvas.getAttribute("style"));
    expect(
      hitCanvas.closest(".actions-grid")?.querySelector(".actions-labels")?.textContent,
    ).toContain("Ashe");
    expect(screen.getByText(/1 linked hit ·/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear linked hits" }));
    expect(screen.getByText(/2 instances/)).toBeTruthy();
  });

  it("shares player filters across views and shows a separate unavailable state", () => {
    const { rerender } = render(<Actions data={replay} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Ashe · Player" }));
    expect(screen.getByText("Select a player to see their timeline.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hits" }));
    expect(screen.getByText(/0 instances/)).toBeTruthy();
    rerender(<Actions data={data} />);
    fireEvent.click(screen.getByRole("button", { name: "Casts" }));
    expect(screen.getByText("Cast data is unavailable for this replay.")).toBeTruthy();
  });

  it("keeps compact spike drilldowns focused on recorded damage", () => {
    render(<Actions data={replay} compact />);
    expect(screen.queryByRole("button", { name: "Casts" })).toBeNull();
    expect(screen.getByText(/2 instances/)).toBeTruthy();
  });
});

it("offers replay analysis for a timeline and replaces it with real hits on refresh", () => {
  const { rerender } = render(<Actions data={{ ...data, events: [] }} />);
  expect(screen.getByRole("button", { name: "Download & analyze" })).toBeTruthy();
  expect(screen.queryByText("Hits")).toBeNull();
  rerender(<Actions data={data} />);
  expect(screen.getByText(/2 instances/)).toBeTruthy();
  expect(screen.queryByText("Download & analyze")).toBeNull();
});
