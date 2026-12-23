import { describe, expect, it } from "vitest";
import { actionTransitions, can, canAny, occurrenceTransitions, programTransitions, type Viewer } from "./permissions";
import type { ActionOut, OccurrenceOut, ProgramOut } from "./types";

const viewer = (id: string, role: string, capabilities: string[]): Viewer => ({ id, role, capabilities });
const manager = viewer("m1", "hse_manager", ["programs.activate", "programs.archive", "actions.verify", "actions.cancel", "evidence.review", "occurrences.waive", "evidence.submit"]);
const coordinator = viewer("c1", "hse_coordinator", ["actions.verify", "evidence.review", "evidence.submit"]);
const owner = viewer("o1", "program_owner", ["evidence.submit", "actions.create"]);
const readOnly = viewer("v1", "viewer", ["dashboard.view"]);

describe("capability gating", () => {
  it("can / canAny check the capability list", () => {
    expect(can(owner, "actions.create")).toBe(true);
    expect(can(readOnly, "actions.create")).toBe(false);
    expect(can(null, "dashboard.view")).toBe(false);
    expect(canAny(readOnly, "actions.create", "dashboard.view")).toBe(true);
  });

  it("only offers independent activation to a manager who does not own the program", () => {
    const p = { status: "draft", owner: { id: "m1" }, activation_requested_at: "2026-01-01" } as unknown as ProgramOut;
    expect(programTransitions(manager, p).map((t) => t.transition)).not.toContain("activate");
    const p2 = { ...p, owner: { id: "o1" } } as ProgramOut;
    expect(programTransitions(manager, p2).map((t) => t.transition)).toContain("activate");
    expect(programTransitions(readOnly, p2)).toEqual([]);
  });

  it("requires a reason for archiving", () => {
    const p = { status: "active", owner: { id: "o1" } } as unknown as ProgramOut;
    const archive = programTransitions(manager, p).find((t) => t.transition === "archive");
    expect(archive?.reason).toBe("required");
  });

  it("never lets the evidence owner accept their own submission", () => {
    const o = { status: "evidence_submitted", obligation: { owner: { id: "c1" } }, reviewer: { id: "c1" } } as unknown as OccurrenceOut;
    expect(occurrenceTransitions(coordinator, o).map((t) => t.transition)).not.toContain("accept");
    const o2 = { ...o, obligation: { owner: { id: "o1" } } } as unknown as OccurrenceOut;
    expect(occurrenceTransitions(coordinator, o2).map((t) => t.transition)).toEqual(["accept", "return"]);
  });

  it("separates action submission and verification", () => {
    const a = { status: "submitted", assignee: { id: "c1" }, verifier: null } as unknown as ActionOut;
    expect(actionTransitions(coordinator, a).map((t) => t.transition)).toEqual([]);
    expect(actionTransitions(manager, a).map((t) => t.transition)).toEqual(["verify", "reject", "cancel"]);
    const open = { status: "open", assignee: { id: "o1" }, verifier: null } as unknown as ActionOut;
    expect(actionTransitions(owner, open).map((t) => t.transition)).toEqual(["start", "submit"]);
  });
});
