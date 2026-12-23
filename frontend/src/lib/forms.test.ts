import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { applyServerErrors, compact } from "./forms";

describe("applyServerErrors", () => {
  it("maps known fields and returns the rest as form-level messages", () => {
    const setError = vi.fn();
    const err = new ApiError(422, "validation_error", "Check the fields", { title: "Too short", "objectives.0.title": "Required", mystery: "Bad" });
    const rest = applyServerErrors(err, setError, ["title", "objectives"]);
    expect(setError).toHaveBeenCalledWith("title", { type: "server", message: "Too short" });
    expect(setError).toHaveBeenCalledWith("objectives", { type: "server", message: "objectives.0.title: Required" });
    expect(rest).toEqual(["Check the fields", "mystery: Bad"]);
  });

  it("returns the message for non-field errors", () => {
    const setError = vi.fn();
    expect(applyServerErrors(new ApiError(409, "version_conflict", "Record changed"), setError, ["title"])).toEqual(["Record changed"]);
    expect(applyServerErrors(new Error("boom"), setError, [])).toEqual(["boom"]);
    expect(setError).not.toHaveBeenCalled();
  });

  it("compact drops empty strings", () => {
    expect(compact({ a: "", b: "x", c: 0, d: undefined })).toEqual({ b: "x", c: 0 });
  });
});
