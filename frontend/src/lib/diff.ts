import { diffLines } from "diff";
import type { DiffLine } from "./types";

/** Line diff computed in the browser (used where both texts are already loaded, e.g. review of a revision). */
export function lineDiff(oldText: string, newText: string): DiffLine[] {
  const out: DiffLine[] = [];
  let oldNo = 0;
  let newNo = 0;
  for (const part of diffLines(oldText.replace(/\r\n/g, "\n"), newText.replace(/\r\n/g, "\n"))) {
    const lines = part.value.replace(/\n$/, "").split("\n");
    for (const text of lines) {
      if (part.added) {
        newNo += 1;
        out.push({ kind: "insert", old_number: null, new_number: newNo, text });
      } else if (part.removed) {
        oldNo += 1;
        out.push({ kind: "delete", old_number: oldNo, new_number: null, text });
      } else {
        oldNo += 1;
        newNo += 1;
        out.push({ kind: "equal", old_number: oldNo, new_number: newNo, text });
      }
    }
  }
  return out;
}

export function diffStats(lines: DiffLine[]): { added: number; removed: number } {
  return {
    added: lines.filter((l) => l.kind === "insert").length,
    removed: lines.filter((l) => l.kind === "delete").length,
  };
}
