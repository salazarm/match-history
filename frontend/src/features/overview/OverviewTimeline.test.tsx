import { fireEvent, render, screen } from "@testing-library/react";
import { useMemo, useState } from "react";
import { expect, it, vi } from "vitest";
import type { AdvancedStats } from "../../domain/model";
import { Overview } from "./Overview";
import { OverviewTimeline } from "./OverviewTimeline";
import { overviewFixture } from "./overviewFixture";
import { createOverviewProjection } from "./overviewProjection";

vi.mock("../../api/resources", () => ({
  useMatchStats: (_id: string, initial?: AdvancedStats) => ({
    data: initial,
    isLoading: false,
    error: null,
    load: vi.fn(),
  }),
  useCatalog: () => ({
    data: {
      items: {
        "100": { name: "Early Item", description: "" },
        "200": { name: "Final Item", description: "" },
      },
      augments: {
        "300": { name: "Observed Augment", description: "" },
        "400": { name: "Future Augment", description: "" },
      },
      spells: {},
      runes: {},
    },
    error: null,
  }),
}));
function Harness() {
  const data = useMemo(() => overviewFixture(), []);
  const [range, setRange] = useState({ from: 0, until: data.duration });
  const projection = useMemo(() => createOverviewProjection(data), [data]);
  const moment = projection.at(range.until);
  return (
    <>
      <OverviewTimeline data={data} value={range} onChange={setRange} />
      <ol>
        {moment.data.players.map((p) => (
          <li key={p.id} data-testid="projected-player">
            {p.champion}: {p.expected}
          </li>
        ))}
      </ol>
    </>
  );
}
it("scrubs every champion and restores Final through the shared window controls", () => {
  render(<Harness />);
  expect(screen.getAllByTestId("projected-player")).toHaveLength(10);
  expect(screen.getByText("Champion1: 1000")).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("slider", { name: "Overview time window: end" }), {
    key: "ArrowLeft",
  });
  expect(screen.getByText("Champion1: 25")).toBeTruthy();
  expect(screen.getByText("Champion6: 5")).toBeTruthy();
  expect(screen.getAllByTestId("projected-player")).toHaveLength(10);
  expect(screen.getByText(/Items are reconstructed/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Final" }));
  expect(screen.getByText("Champion1: 1000")).toBeTruthy();
});
it("does not offer invented historical readings for a summary-only match", () => {
  const data = overviewFixture();
  data.analysisReady = false;
  render(<OverviewTimeline data={data} value={{ from: 0, until: 100 }} onChange={() => {}} />);
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.getByText(/Analyze the replay/)).toBeTruthy();
});

it("updates all ten overview rows and build icons together at the selected moment", () => {
  const data = overviewFixture();
  render(<Overview data={data} />);
  expect(screen.getAllByRole("button", { name: /^Inspect Champion/ })).toHaveLength(10);
  expect(screen.getByRole("button", { name: "Final Item" })).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("slider", { name: "Overview time window: end" }), {
    key: "Home",
  });
  expect(screen.queryByRole("button", { name: "Final Item" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Observed Augment" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "1 eliminations at 0:00" }));
  expect(screen.getByRole("button", { name: "Early Item" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Observed Augment" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Future Augment" })).toBeNull();
  expect(screen.getAllByRole("button", { name: /^Inspect Champion/ })).toHaveLength(10);
  const first = screen.getByRole("button", { name: "Inspect Champion1, Player1" }).closest("tr");
  expect(first?.textContent).toContain("1 / 0 / 0");
  expect(first?.textContent).toContain("25");
  fireEvent.click(screen.getByRole("tab", { name: "Champion stats" }));
  expect(screen.getByRole("table", { name: /Champion attributes/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Final" }));
  expect(screen.getByRole("tab", { name: "Final stats" })).toBeTruthy();
});
