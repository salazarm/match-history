import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { useMemo, useState } from "react";
import { expect, it, vi } from "vitest";
import type { AdvancedStats } from "../../domain/model";
import { AugmentSlots, orderedAugmentIds } from "./AugmentSlots";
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
  const [time, setTime] = useState(data.duration);
  const projection = useMemo(() => createOverviewProjection(data), [data]);
  const moment = projection.at(time);
  return (
    <>
      <OverviewTimeline data={data} value={time} onChange={setTime} />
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
it("scrubs every champion with one endpoint slider and restores Final", () => {
  render(<Harness />);
  expect(screen.getAllByTestId("projected-player")).toHaveLength(10);
  expect(screen.getByText("Champion1: 1000")).toBeTruthy();
  expect(screen.getAllByRole("slider")).toHaveLength(1);
  fireEvent.change(screen.getByRole("slider", { name: "Overview time" }), {
    target: { value: "99" },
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
  render(<OverviewTimeline data={data} value={100} onChange={() => {}} />);
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.getByText(/Analyze the replay/)).toBeTruthy();
});

it("uses the killer's team color and places a tall dialog below a high marker", () => {
  const data = overviewFixture();
  render(<OverviewTimeline data={data} value={100} onChange={() => {}} />);
  const blue = screen.getByRole("button", { name: "1 eliminations at 0:00" });
  const red = screen.getByRole("button", { name: "1 eliminations at 1:30" });
  expect(blue.style.background).toBe("rgb(77, 163, 255)");
  expect(red.style.background).toBe("rgb(240, 32, 74)");
  const height = vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(400);
  vi.spyOn(blue, "getBoundingClientRect").mockReturnValue(new DOMRect(20, 10, 16, 16));
  try {
    fireEvent.mouseEnter(blue);
    const dialog = screen.getByRole("tooltip");
    expect(dialog.style.top).toBe("26px");
    expect(within(dialog).getByText("Player1").style.color).toBe("rgb(77, 163, 255)");
    expect(within(dialog).getByText("Player6").style.color).toBe("rgb(240, 32, 74)");
    expect(within(dialog).getByRole("img", { name: "Champion1" }).getAttribute("src")).toBe(
      "/assets/champions/Champion1.png",
    );
    expect(within(dialog).getByRole("img", { name: "Champion6" }).getAttribute("src")).toBe(
      "/assets/champions/Champion6.png",
    );
  } finally {
    height.mockRestore();
  }
});

it("keeps each team's eliminations in its own lane and tooltip during the same interval", () => {
  const data = overviewFixture();
  data.eliminations.push({ time: 21, killer: 6, victim: 1 });
  render(<OverviewTimeline data={data} value={100} onChange={() => {}} />);
  const blue = within(screen.getByRole("group", { name: "Blue team" }));
  const red = within(screen.getByRole("group", { name: "Red team" }));
  const label = "1 eliminations at 0:00";
  fireEvent.focus(blue.getByRole("button", { name: label }));
  expect(
    within(screen.getByRole("tooltip")).getByText("Blue team · 1 eliminations · 0:00–0:30"),
  ).toBeTruthy();
  fireEvent.focus(red.getByRole("button", { name: label }));
  expect(
    within(screen.getByRole("tooltip")).getByText("Red team · 1 eliminations · 0:00–0:30"),
  ).toBeTruthy();
});

it("reserves the last augment slot for overflow and keeps the dialog open over its icons", () => {
  vi.useFakeTimers();
  try {
    const data = overviewFixture();
    render(<AugmentSlots ids={[1, 2, 3, 4, 5]} data={data} participantId={1} time={100} />);
    const slots = screen.getByRole("region", { name: "Recorded augments" });
    expect(within(slots).getAllByRole("button")).toHaveLength(4);
    const more = within(slots).getByRole("button", { name: "Show 2 more augments" });
    fireEvent.mouseEnter(more);
    const dialog = screen.getByRole("dialog", { name: "More augments" });
    fireEvent.mouseLeave(more);
    fireEvent.mouseEnter(dialog);
    act(() => vi.advanceTimersByTime(250));
    expect(within(dialog).getByRole("button", { name: "augment 4" })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "augment 5" })).toBeTruthy();
    fireEvent.mouseLeave(dialog);
    act(() => vi.advanceTimersByTime(250));
    expect(screen.queryByRole("dialog", { name: "More augments" })).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it("sorts acquired augments and only shows recorded grants under their parent", () => {
  const data = overviewFixture();
  const provenance = data.augmentTrackers?.provenance;
  if (!provenance) throw Error("Expected augment provenance");
  provenance.augmentAcquisitions.push(
    { participantId: 1, augmentId: 12317, firstObservedAt: 20 },
    { participantId: 1, augmentId: 555, firstObservedAt: 10 },
  );
  provenance.pandoraGrants.push({
    participantId: 1,
    pandoraId: 12317,
    augmentId: 2141,
    firstObservedAt: 20,
  });
  expect(orderedAugmentIds([12317, 2141, 444, 555, 222], data, 1, 100)).toEqual([
    555, 12317, 444, 222,
  ]);
});

it("shows a replaced pick before Pandora when two grants survive and the original pick is missing", () => {
  const data = overviewFixture();
  const provenance = data.augmentTrackers?.provenance;
  if (!provenance) throw Error("Expected augment provenance");
  provenance.augmentAcquisitions.push({ participantId: 1, augmentId: 12317, firstObservedAt: 20 });
  provenance.pandoraGrants.push(
    { participantId: 1, pandoraId: 12317, augmentId: 2141, firstObservedAt: 21 },
    { participantId: 1, pandoraId: 12317, augmentId: 2099, firstObservedAt: 21 },
  );
  render(<AugmentSlots ids={[12317, 444, 555, 222]} data={data} participantId={1} time={100} />);
  const slots = screen.getByRole("region", { name: "Recorded augments" });
  expect(slots.firstElementChild?.textContent).toBe("↻");
  expect(
    within(slots).getByRole("img", { name: "Earlier augment replaced by Pandora’s Box" }),
  ).toBeTruthy();
  expect(within(slots).getByRole("button", { name: "Show 2 more augments" })).toBeTruthy();
});

it("uses the end of the range for held augments and keeps earlier picks until replaced", () => {
  const data = overviewFixture();
  const provenance = data.augmentTrackers?.provenance;
  if (!provenance) throw Error("Missing provenance");
  provenance.augmentReplacements = [{ participantId: 1, augmentId: 300, time: 70 }];
  provenance.pandoraGrants.push(
    { participantId: 1, pandoraId: 12317, augmentId: 2141, firstObservedAt: 70 },
    { participantId: 1, pandoraId: 12317, augmentId: 2099, firstObservedAt: 70 },
  );
  render(<Overview data={data} />);
  fireEvent.click(screen.getByRole("button", { name: "Range" }));
  const end = screen.getByRole("slider", { name: "Overview range: end" });
  const start = screen.getByRole("slider", { name: "Overview range: start" });
  fireEvent.keyDown(end, { key: "ArrowLeft", shiftKey: true });
  fireEvent.keyDown(start, { key: "ArrowRight", shiftKey: true });
  const first = screen.getByRole("button", { name: "Inspect Champion1, Player1" }).closest("tr");
  if (!first) throw Error("Missing player row");
  const slots = within(first);
  expect(slots.queryByRole("button", { name: /Observed Augment/ })).toBeNull();
  expect(slots.queryByRole("img", { name: /Earlier augment/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Future Augment" })).toBeNull();
  const box = slots.getByRole("button", { name: "augment 12317" });
  expect(slots.queryByRole("button", { name: "augment 2141" })).toBeNull();
  fireEvent.mouseEnter(box);
  expect(
    within(screen.getByRole("dialog", { name: "augment 12317" })).getByRole("button", {
      name: "augment 2141",
    }),
  ).toBeTruthy();
  fireEvent.keyDown(end, { key: "ArrowLeft" });
  expect(slots.getByRole("button", { name: "Observed Augment" })).toBeTruthy();
  expect(slots.queryByRole("button", { name: "augment 12317" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Inspect Champion1, Player1" }));
  expect(
    within(screen.getByRole("complementary", { name: "Champion1 player details" })).getByRole(
      "button",
      { name: "Observed Augment" },
    ),
  ).toBeTruthy();
});

it("updates all ten overview rows and build icons together at the selected moment", () => {
  const data = overviewFixture();
  render(<Overview data={data} />);
  expect(screen.getAllByRole("button", { name: /^Inspect Champion/ })).toHaveLength(10);
  expect(screen.getAllByText("K / D / A 45 / 40 / 35")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Final Item" })).toBeTruthy();
  fireEvent.change(screen.getByRole("slider", { name: "Overview time" }), {
    target: { value: "0" },
  });
  expect(screen.getAllByRole("button", { name: "spell 4" })).toHaveLength(10);
  expect(screen.getAllByRole("button", { name: "spell 32" })).toHaveLength(10);
  expect(screen.queryByRole("button", { name: "Final Item" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Observed Augment" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "1 eliminations at 0:00" }));
  expect(screen.getByText("K / D / A 1 / 0 / 1")).toBeTruthy();
  expect(screen.getByText("K / D / A 0 / 1 / 0")).toBeTruthy();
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
