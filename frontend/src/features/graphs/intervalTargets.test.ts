import { describe, expect, it } from "vitest";
import type { MatchData } from "../../domain/model";
import { indexIntervalTargets, intervalTargets } from "./intervalTargets";

describe("interval target index", () => {
  it("matches recorded target sums on every interval boundary and at match end", () => {
    const events: MatchData["events"] = [
      [0, 1, 2, 10],
      [59.99, 1, 3, 20],
      [60, 1, 2, 30],
      [61, 2, 1, 40],
      [119.99, 1, 3, 50],
      [120, 1, 2, 60],
    ];
    for (const interval of [5, 30, 60]) {
      const index = indexIntervalTargets(events, interval);
      for (const time of [0, 5, 29.99, 30, 59.99, 60, 61, 119.99, 120])
        for (const source of [1, 2, 99]) {
          const bin = Math.floor(Math.min(time, 119.999) / interval),
            expected = new Map<number, number>();
          for (const [when, id, target, amount] of events)
            if (id === source && when >= bin * interval && when < (bin + 1) * interval)
              expected.set(target, (expected.get(target) || 0) + amount);
          expect(intervalTargets(index, source, time, 120, interval)).toEqual(expected);
        }
    }
  });
});
