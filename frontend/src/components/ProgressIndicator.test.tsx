import { act, render, screen } from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useUiStore } from "../app/store";
import { ProgressIndicator } from "./ProgressIndicator";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(100_000);
  useUiStore.setState({ progress: {} });
});
afterEach(() => {
  vi.useRealTimers();
});
describe("isolated match progress", () => {
  it("does not commit when another match receives progress", () => {
    useUiStore.getState().setProgress("NA1_1", {
      status: "analyzing",
      message: "Analyzing",
      requestedAt: 90,
      estimatedRemainingSeconds: 5,
    });
    const committed = vi.fn();
    const view = render(
      <Profiler id="first-match" onRender={committed}>
        <ProgressIndicator matchId="NA1_1" />
      </Profiler>,
    );
    const region = screen.getByRole("status"),
      commits = committed.mock.calls.length;
    act(() =>
      useUiStore.getState().setProgress("NA1_2", {
        status: "downloading",
        message: "Downloading another replay",
        downloadProgress: 50,
      }),
    );
    expect(committed).toHaveBeenCalledTimes(commits);
    expect(screen.getByRole("status")).toBe(region);
    act(() =>
      useUiStore.getState().setProgress("NA1_1", {
        status: "analyzing",
        message: "Reading events",
        requestedAt: 90,
        estimatedRemainingSeconds: 4,
      }),
    );
    expect(committed.mock.calls.length).toBeGreaterThan(commits);
    expect(screen.getByText("Reading events")).toBeTruthy();
    expect(screen.getByRole("status")).toBe(region);
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("ticks elapsed time, updates the ETA and clears the timer at readiness", () => {
    useUiStore.getState().setProgress("NA1_1", {
      status: "analyzing",
      message: "Analyzing",
      requestedAt: 90,
      estimatedRemainingSeconds: 5,
    });
    render(<ProgressIndicator matchId="NA1_1" />);
    expect(screen.getByText("10s elapsed · ~5s left")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByText("11s elapsed · ~5s left")).toBeTruthy();
    act(() =>
      useUiStore.getState().setProgress("NA1_1", {
        status: "analyzing",
        message: "Analyzing",
        requestedAt: 90,
        estimatedRemainingSeconds: 2,
      }),
    );
    expect(screen.getByText("11s elapsed · ~2s left")).toBeTruthy();
    act(() =>
      useUiStore.getState().setProgress("NA1_1", { status: "ready", message: "Analysis ready" }),
    );
    expect(screen.queryByRole("status")).toBeNull();
    expect(vi.getTimerCount()).toBe(0);
  });
});
