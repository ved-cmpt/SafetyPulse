import { describe, expect, it } from "vitest";
import { diffStats, lineDiff } from "./diff";

describe("lineDiff", () => {
  it("marks inserted, deleted and unchanged lines with numbers", () => {
    const lines = lineDiff("a\nb\nc\n", "a\nB\nc\nd\n");
    expect(lines.map((l) => `${l.kind}:${l.text}`)).toEqual(["equal:a", "delete:b", "insert:B", "equal:c", "insert:d"]);
    expect(lines[0]).toMatchObject({ old_number: 1, new_number: 1 });
    expect(lines[1]).toMatchObject({ old_number: 2, new_number: null });
    expect(lines[2]).toMatchObject({ old_number: null, new_number: 2 });
    expect(diffStats(lines)).toEqual({ added: 2, removed: 1 });
  });

  it("normalises CRLF so identical text yields only equal lines", () => {
    const lines = lineDiff("x\r\ny", "x\ny");
    expect(lines.every((l) => l.kind === "equal")).toBe(true);
  });
});
