import { describe, expect, it } from "vitest";
import { addDays, daysBetween, fmtDate, fmtDateTime, fromLocalInput, label, toLocalInput } from "./format";

describe("format helpers", () => {
  it("formats date-only values without timezone shifts", () => {
    expect(fmtDate("2026-03-01")).toBe("Mar 1, 2026");
    expect(fmtDate(null)).toBe("—");
  });

  it("humanises enum labels with overrides", () => {
    expect(label("evidence_submitted")).toBe("Evidence submitted");
    expect(label("viewer")).toBe("Read-only Viewer");
    expect(label(undefined)).toBe("—");
  });

  it("does date arithmetic on ISO dates", () => {
    expect(addDays("2026-12-30", 3)).toBe("2027-01-02");
    expect(daysBetween("2026-01-01", "2026-01-31")).toBe(30);
  });

  it("round-trips datetime-local values in the workspace timezone", () => {
    const iso = fromLocalInput("2026-06-15T09:30", "America/Vancouver");
    expect(new Date(iso).toISOString()).toBe("2026-06-15T16:30:00.000Z");
    expect(toLocalInput(iso, "America/Vancouver")).toBe("2026-06-15T09:30");
    expect(fmtDateTime(iso, "America/Vancouver")).toMatch(/9:30/);
  });
});
