import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MatchDataSchema } from "../../domain/model";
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
describe("damage instance timeline", () => {
  it("filters actual instances and hides a deselected player lane", () => {
    render(<Actions data={data} />);
    expect(screen.getByText(/2 instances/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Attacks" }));
    expect(screen.getByText(/1 instances/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Ashe · Player" }));
    expect(screen.getByText("Select a player to see their timeline.")).toBeTruthy();
  });
});
