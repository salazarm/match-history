import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useUiStore } from "../../app/store";
import { MatchDataSchema } from "../../domain/model";
import { Graphs, graphCurves } from "./Graphs";

const data = MatchDataSchema.parse({
  matchId: "NA1_1",
  revision: "one",
  duration: 120,
  version: "test",
  file: "test.rofl",
  analysisReady: true,
  players: [
    {
      id: 1,
      champion: "Ashe",
      summoner: "Player#NA",
      team: "100",
      kills: 1,
      deaths: 0,
      expected: 400,
      decoded: 400,
    },
    {
      id: 2,
      champion: "Lux",
      summoner: "Opponent#NA",
      team: "200",
      kills: 0,
      deaths: 1,
      expected: 0,
      decoded: 0,
    },
  ],
  events: [
    [10, 1, 2, 100, null, "attack"],
    [70, 1, 2, 300, null, "spell"],
  ],
  eliminations: [{ time: 80, killer: 1, victim: 2, assists: [] }],
});
beforeEach(() => {
  useUiStore.setState({ sessions: {}, progress: {} });
  useUiStore.getState().ensureSession(
    data.matchId,
    data.duration,
    data.players.map((p) => p.id),
  );
});
describe("graph observations", () => {
  it("connects sampled damage totals and estimates the value under the cursor", () => {
    const sampled = {
      ...data,
      events: [],
      damageSamples: [
        { participantId: 1, time: 0, cumulativeDamage: 0 },
        { participantId: 1, time: 120, cumulativeDamage: 400 },
      ],
    };
    const { container } = render(<Graphs data={sampled} />);
    expect(container.querySelector(".damage-plot path")?.getAttribute("d")).toContain(
      "L982.00,24.00",
    );
    const slider = screen.getByRole("slider", { name: "Match statistics over time" });
    fireEvent.keyDown(slider, { key: "Home" });
    fireEvent.keyDown(slider, { key: "ArrowRight", shiftKey: true });
    expect(document.querySelector(".readout-player strong")?.textContent).toBe("100");
    expect(screen.getByText(/Estimated between recorded samples/)).toBeTruthy();
  });
  it("retains every cumulative event regardless of interval", () => {
    expect(graphCurves(data, "cumulative", 5, "all")).toEqual(
      graphCurves(data, "cumulative", 60, "all"),
    );
    expect(graphCurves(data, "cumulative", 60, "all")[0]?.points).toEqual([
      { time: 0, value: 0 },
      { time: 10, value: 100 },
      { time: 70, value: 400 },
    ]);
    expect(graphCurves(data, "interval", 60, "all")[0]?.points).toEqual([
      { time: 0, value: 100 },
      { time: 60, value: 100 },
      { time: 60, value: 300 },
      { time: 120, value: 300 },
    ]);
  });
  it("distinguishes unavailable measured counters from a recorded zero", () => {
    expect(graphCurves(data, "gold", 60, "all")[0]?.points).toEqual([]);
    const withCounters = MatchDataSchema.parse({
      ...data,
      advancedStats: {
        schema: "league-advanced-stats/v1",
        matchId: data.matchId,
        final: [],
        snapshots: [{ time: 30, players: [{ id: 1, values: { totalGold: 0 } }] }],
      },
    });
    expect(graphCurves(withCounters, "gold", 60, "all")[0]?.points).toEqual([
      { time: 30, value: 0 },
    ]);
  });
  it("filters auto attack versus spell instances", () => {
    expect(graphCurves(data, "instances", 60, "attack")[0]?.points.at(-1)?.value).toBe(1);
    expect(graphCurves(data, "instances", 60, "all")[0]?.points.at(-1)?.value).toBe(2);
  });
});
describe("graph interactions", () => {
  it("defaults to one minute and toggles whole teams while retaining plain player lines", () => {
    const view = render(<Graphs data={data} />);
    expect(screen.queryByRole("combobox", { name: "Damage interval" })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Damage per interval" }));
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Damage interval" }).value).toBe(
      "60",
    );
    fireEvent.click(screen.getByRole("radio", { name: "Cumulative damage" }));
    expect(screen.queryByRole("combobox", { name: "Damage interval" })).toBeNull();
    const paths = () => view.container.querySelectorAll(".damage-plot path");
    expect(paths()).toHaveLength(2);
    for (const path of paths()) {
      expect(path.getAttribute("stroke-width")).toBe("1.7");
      expect(path.getAttribute("stroke-dasharray")).toBeNull();
    }
    const blue = screen.getByRole("checkbox", { name: "Blue team" });
    expect(blue.closest("h3")).toBe(screen.getByRole("heading", { name: "Blue team" }));
    fireEvent.click(blue);
    expect(paths()).toHaveLength(1);
    expect(useUiStore.getState().sessions[data.matchId]?.enabled).toEqual([2]);
    fireEvent.click(blue);
    expect(paths()).toHaveLength(2);
  });
  it("inspects and pins from the keyboard and dismisses with Escape", () => {
    const { container } = render(<Graphs data={data} />);
    const plot = screen.getByRole("slider", { name: "Match statistics over time" });
    fireEvent.focus(plot);
    fireEvent.keyDown(plot, { key: "ArrowRight", shiftKey: true });
    expect(plot.getAttribute("aria-valuenow")).toBe("30");
    fireEvent.keyDown(plot, { key: "Enter" });
    fireEvent.pointerLeave(plot);
    expect(screen.getByRole("complementary", { name: "Graph inspection" })).toBeTruthy();
    expect(container.querySelector(".graph-guide")?.getAttribute("x1")).toBe("289");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Graph inspection" })).toBeNull();
    expect(container.querySelector(".graph-guide")).toBeNull();
  });
  it("pins the guide with left-click and resumes hovering with right-click", async () => {
    const { container } = render(<Graphs data={data} />);
    const plot = screen.getByRole("slider", { name: "Match statistics over time" });
    vi.spyOn(plot, "getBoundingClientRect").mockReturnValue(new DOMRect(20, 0, 1200, 530));

    fireEvent.click(plot, { clientX: 409 });
    expect(container.querySelector(".graph-guide")?.getAttribute("x1")).toBe("289");
    fireEvent.pointerLeave(plot);
    expect(container.querySelector(".graph-guide")?.getAttribute("x1")).toBe("289");
    expect(container.querySelector(".graph-guide")?.getAttribute("stroke-dasharray")).toBeNull();
    expect(screen.getByRole("button", { name: "Unpin graph inspection" })).toBeTruthy();
    expect(screen.getByText(/Right-click the graph or press Esc to unpin/)).toBeTruthy();

    fireEvent.contextMenu(plot, { clientX: 409, button: 2 });
    expect(screen.queryByText(/Right-click the graph or press Esc to unpin/)).toBeNull();
    fireEvent.pointerMove(plot, { clientX: 640 });
    await waitFor(() => {
      const readout = screen.getByRole("complementary", { name: "Graph inspection" });
      expect(readout.textContent).toContain("1:00");
      expect(within(readout).queryByRole("button")).toBeNull();
      const guide = container.querySelector(".graph-guide");
      expect(guide?.getAttribute("x1")).toBe("520");
      expect(guide?.getAttribute("x2")).toBe("520");
      expect(guide?.getAttribute("stroke-dasharray")).toBe("4 3");
    });

    fireEvent.pointerLeave(plot);
    expect(container.querySelector(".graph-guide")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Graph inspection" })).toBeNull();
  });
  it("accepts mouse clicks and cancels pending pointer work when unmounted", () => {
    const request = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(321),
      cancel = vi.spyOn(window, "cancelAnimationFrame");
    const view = render(<Graphs data={data} />),
      plot = screen.getByRole("slider", { name: "Match statistics over time" });
    vi.spyOn(plot, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 1000, 530));
    fireEvent.click(plot, { clientX: 520 });
    expect(plot.getAttribute("aria-valuenow")).toBe("60");
    fireEvent.pointerMove(plot, { clientX: 700 });
    expect(request).toHaveBeenCalled();
    view.unmount();
    expect(cancel).toHaveBeenCalledWith(321);
    request.mockRestore();
    cancel.mockRestore();
  });
});
