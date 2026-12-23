import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, buildQuery, parseError, readCookie, setCsrfToken } from "./api";

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

describe("api client", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    setCsrfToken("csrf-123");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    setCsrfToken(null);
  });

  it("sends the CSRF header on unsafe methods", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    await api.post("/actions", { title: "x" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/actions");
    expect(init.method).toBe("POST");
    expect(init.headers["X-CSRF-Token"]).toBe("csrf-123");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ title: "x" });
    expect(init.credentials).toBe("same-origin");
  });

  it("does not send the CSRF header on GET and serialises params", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { items: [] }));
    await api.get("/actions", { status: "overdue", page: 2, empty: "", nothing: null });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/actions?status=overdue&page=2");
    expect(init.headers["X-CSRF-Token"]).toBeUndefined();
  });

  it("parses the server error shape into ApiError", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(422, { code: "validation_error", message: "Check the highlighted fields", field_errors: { title: "Too short" }, request_id: "req-1", details: {} }),
    );
    const err = (await api.post("/programs", {}).catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.code).toBe("validation_error");
    expect(err.fieldErrors).toEqual({ title: "Too short" });
    expect(err.requestId).toBe("req-1");
  });

  it("flags version conflicts", async () => {
    fetchMock.mockResolvedValue(jsonResponse(409, { code: "version_conflict", message: "Changed", field_errors: {}, request_id: null }));
    const err = (await api.patch("/programs/1", {}).catch((e) => e)) as ApiError;
    expect(err.isConflict).toBe(true);
  });

  it("falls back to a friendly message for non-JSON errors", async () => {
    const res = new Response("<html>", { status: 429, headers: { "X-Request-ID": "abc" } });
    const err = await parseError(res);
    expect(err.message).toMatch(/Too many requests/);
    expect(err.requestId).toBe("abc");
  });

  it("maps network failures to a network_error", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const err = (await api.get("/me").catch((e) => e)) as ApiError;
    expect(err.code).toBe("network_error");
  });
});

describe("helpers", () => {
  it("reads a cookie value", () => {
    expect(readCookie("sp_csrf", "a=1; sp_csrf=tok%3D; b=2")).toBe("tok=");
    expect(readCookie("missing", "a=1")).toBeNull();
  });
  it("builds empty query strings", () => {
    expect(buildQuery({})).toBe("");
    expect(buildQuery({ a: true })).toBe("?a=true");
  });
});
