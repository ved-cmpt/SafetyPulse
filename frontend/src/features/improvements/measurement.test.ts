import { describe, expect, it } from "vitest";
import { measurementWarnings } from "./ImprovementDetailPage";

const imp = { unit: "%", baseline_period_start: "2026-01-01", baseline_period_end: "2026-03-31" };

describe("measurementWarnings", () => {
  it("accepts a comparable window in the same unit", () => {
    expect(measurementWarnings(imp, "%", "2026-07-01", "2026-09-30")).toEqual([]);
  });
  it("flags a different unit and a non-comparable window", () => {
    const w = measurementWarnings(imp, "count", "2026-07-01", "2026-07-15");
    expect(w).toHaveLength(2);
    expect(w[0]).toMatch(/Unit must match/);
    expect(w[1]).toMatch(/not comparable/);
  });
});
