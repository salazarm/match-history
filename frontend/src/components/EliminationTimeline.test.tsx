import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MatchDataSchema } from "../domain/model";
import { EliminationTimeline } from "./EliminationTimeline";

describe("elimination inspection", () => {
  it("retains an environmental killer without assigning a player", () => {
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
          deaths: 1,
          expected: 0,
          decoded: 0,
        },
      ],
      events: [],
      eliminations: [{ time: 20, killer: null, victim: 1 }],
    });
    render(<EliminationTimeline data={data} />);
    fireEvent.focus(screen.getByRole("button", { name: "1 eliminations at 0:00" }));
    expect(screen.getByText("Environment")).toBeTruthy();
    expect(data.eliminations[0]?.killer).toBeNull();
  });
});
