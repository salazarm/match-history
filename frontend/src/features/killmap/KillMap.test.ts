import { render, screen } from "@testing-library/react";
import { createElement } from "react";
import { describe, expect, it } from "vitest";
import { MatchDataSchema } from "../../domain/model";
import { KillMap, project } from "./KillMap";

describe("recorded map projection", () => {
  it("projects the shipped Howling Abyss bounds and rejects unknown maps", () => {
    expect(project({ x: -28.43, y: -19.028 }, 12)).toEqual({ x: 0, y: 100 });
    expect(project({ x: 6000, y: 6000 }, 11)).toBeNull();
    expect(project(null, 12)).toBeNull();
    expect(project({ x: 1e9, y: 100 }, 12)).toBeNull();
  });
  it("labels environmental eliminations on the map", () => {
    const data = MatchDataSchema.parse({
      matchId: "NA1_1",
      revision: "one",
      duration: 100,
      version: "test",
      file: "test.rofl",
      analysisReady: true,
      mapId: 12,
      positionSource: "recorded",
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
      eliminations: [{ time: 20, killer: null, victim: 1, position: { x: 6000, y: 6000 } }],
    });
    render(createElement(KillMap, { data }));
    expect(
      screen.getByRole("button", { name: "0:20 Environment eliminated Ashe · Player" }),
    ).toBeTruthy();
  });
});
