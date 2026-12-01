import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { clampWindow, TimeWindow } from "./TimeWindow";

describe("time window", () => {
  it("moves an interval against the boundary without changing its width", () => {
    expect(clampWindow({ from: 95, until: 115 }, 100)).toEqual({ from: 80, until: 100 });
    expect(clampWindow({ from: -8, until: 12 }, 100)).toEqual({ from: 0, until: 20 });
  });
  it("moves by keyboard and keeps handles from crossing", () => {
    const changed = vi.fn();
    render(<TimeWindow duration={100} value={{ from: 20, until: 40 }} onChange={changed} />);
    fireEvent.keyDown(screen.getByRole("slider", { name: "Time window: move interval" }), {
      key: "ArrowRight",
      shiftKey: true,
    });
    expect(changed).toHaveBeenLastCalledWith({ from: 50, until: 70 });
    fireEvent.keyDown(screen.getByRole("slider", { name: "Time window: start" }), { key: "End" });
    expect(changed).toHaveBeenLastCalledWith({ from: 39, until: 40 });
  });
  it("supports a match shorter than one second", () => {
    expect(clampWindow({ from: 0, until: 0 }, 0.5)).toEqual({ from: 0, until: 0.5 });
  });
  it("drags the selected body without changing its width", () => {
    vi.stubGlobal("PointerEvent", MouseEvent);
    const changed = vi.fn();
    const view = render(
      <TimeWindow duration={100} value={{ from: 20, until: 40 }} onChange={changed} />,
    );
    const body = screen.getByRole("slider", { name: "Time window: move interval" });
    Object.defineProperty(body, "setPointerCapture", { value: vi.fn() });
    const track = view.container.firstElementChild;
    if (!(track instanceof HTMLElement)) throw Error("Missing interval track");
    vi.spyOn(track, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 100, 30));
    fireEvent.pointerDown(body, { clientX: 20 });
    fireEvent.pointerMove(body, { clientX: 40 });
    fireEvent.pointerUp(body);
    expect(changed).toHaveBeenLastCalledWith({ from: 40, until: 60 });
  });
});
