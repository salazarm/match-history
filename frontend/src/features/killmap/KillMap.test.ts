import { fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { describe, expect, it } from "vitest";
import { MatchDataSchema } from "../../domain/model";
import { KillMap, project } from "./KillMap";

describe("recorded map projection", () => {
  it("distinguishes blue/red killers, keeps victim portraits and exposes selected markers", () => {
    const data = MatchDataSchema.parse({
      matchId: "NA1_1",
      revision: "one",
      duration: 100,
      version: "test",
      file: "test.rofl",
      analysisReady: true,
      mapId: 12,
      positionSource: "recorded",
      events: [],
      players: [
        {
          id: 1,
          champion: "Ashe",
          summoner: "Blue#NA",
          team: "100",
          kills: 1,
          deaths: 1,
          expected: 0,
          decoded: 0,
        },
        {
          id: 2,
          champion: "Lux",
          summoner: "Red#NA",
          team: "200",
          kills: 1,
          deaths: 1,
          expected: 0,
          decoded: 0,
        },
      ],
      eliminations: [
        { time: 20, killer: 1, victim: 2, position: { x: 6000, y: 6000 } },
        { time: 30, killer: 2, victim: 1, position: { x: 7000, y: 7000 } },
      ],
    });
    const view = render(createElement(KillMap, { data }));
    const blue = screen.getByRole("button", { name: "0:20 Ashe · Blue eliminated Lux · Red" });
    const red = screen.getByRole("button", { name: "0:30 Lux · Red eliminated Ashe · Blue" });
    expect(blue.className).toContain("killmap-marker-blue");
    expect(red.className).toContain("killmap-marker-red");
    expect(view.container.querySelectorAll(".killmap-events .portrait")).toHaveLength(2);
    fireEvent.click(red);
    expect(red.getAttribute("aria-pressed")).toBe("true");
    expect(blue.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByText(/Teal: blue-team killer/)).toBeTruthy();
  });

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
