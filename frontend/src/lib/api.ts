/**
 * Minimal same-origin API client.
 * - Cookies carry the opaque session (HttpOnly); the CSRF token is mirrored into a header on unsafe methods.
 * - Errors are normalized into ApiError with the server's {code, message, field_errors, request_id} shape.
 */

export const API_BASE = "/api/v1";
export const CSRF_COOKIE = "sp_csrf";
export const CSRF_HEADER = "X-CSRF-Token";

export class ApiError extends Error {
  status: number;
  code: string;
  fieldErrors: Record<string, string>;
  requestId: string | null;
  details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    fieldErrors: Record<string, string> = {},
    requestId: string | null = null,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
    this.requestId = requestId;
    this.details = details;
  }

  get isConflict(): boolean {
    return this.status === 409 && ["version_conflict", "stale_version"].includes(this.code);
  }
}

let csrfOverride: string | null = null;

/** Remember a CSRF token returned by the API (used when the cookie is not readable, e.g. in tests). */
export function setCsrfToken(token: string | null): void {
  csrfOverride = token;
}

export function readCookie(name: string, source: string = typeof document !== "undefined" ? document.cookie : ""): string | null {
  for (const part of source.split(";")) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

export function csrfToken(): string | null {
  return readCookie(CSRF_COOKIE) ?? csrfOverride;
}

export type QueryValue = string | number | boolean | null | undefined;

export function buildQuery(params?: Record<string, QueryValue>): string {
  if (!params) return "";
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export async function parseError(res: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  const requestId = res.headers.get("X-Request-ID");
  if (body && typeof body === "object" && "code" in body) {
    const b = body as {
      code: string;
      message?: string;
      field_errors?: Record<string, string>;
      request_id?: string | null;
      details?: Record<string, unknown>;
    };
    return new ApiError(
      res.status,
      b.code,
      b.message ?? res.statusText,
      b.field_errors ?? {},
      b.request_id ?? requestId,
      b.details ?? {},
    );
  }
  const fallback: Record<number, string> = {
    401: "Your demo session has ended. Start a new demo to continue.",
    403: "You do not have permission to do that.",
    404: "That record was not found.",
    429: "Too many requests. Please wait and try again.",
  };
  return new ApiError(res.status, "error", fallback[res.status] ?? `Request failed (${res.status})`, {}, requestId);
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  params?: Record<string, QueryValue>;
  signal?: AbortSignal;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = (opts.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}${buildQuery(opts.params)}`, {
      method,
      headers,
      credentials: "same-origin",
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "Network error: the server could not be reached.");
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("Content-Type") ?? "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T>(path: string, params?: Record<string, QueryValue>, signal?: AbortSignal) =>
    request<T>(path, { params, signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body ?? {} }),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body }),
};

/** Download a binary file (XLSX/CSV) through fetch so errors (403/429) can be shown in the UI. */
export async function downloadFile(path: string, params?: Record<string, QueryValue>): Promise<string> {
  const res = await fetch(`${API_BASE}${path}${buildQuery(params)}`, { credentials: "same-origin" });
  if (!res.ok) throw await parseError(res);
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(cd);
  const filename = match?.[1] ?? "safetypulse-export";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Something went wrong.";
}
