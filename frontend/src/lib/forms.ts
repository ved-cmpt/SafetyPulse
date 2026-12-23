import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import { ApiError } from "./api";

/**
 * Map a server 422 `field_errors` object onto react-hook-form fields.
 * Returns the messages that could not be attached to a known field (shown as a form-level error).
 */
export function applyServerErrors<T extends FieldValues>(err: unknown, setError: UseFormSetError<T>, knownFields: readonly string[]): string[] {
  if (!(err instanceof ApiError)) return [err instanceof Error ? err.message : "Something went wrong."];
  const unmatched: string[] = [];
  const entries = Object.entries(err.fieldErrors);
  for (const [field, message] of entries) {
    // server may report nested paths like "objectives.0.title"
    const root = field.split(".")[0];
    if (knownFields.includes(field)) setError(field as Path<T>, { type: "server", message });
    else if (knownFields.includes(root)) setError(root as Path<T>, { type: "server", message: `${field}: ${message}` });
    else unmatched.push(`${field.replace(/_/g, " ")}: ${message}`);
  }
  if (entries.length === 0 || unmatched.length) unmatched.unshift(err.message);
  return unmatched;
}

/** Remove empty strings so optional fields are sent as absent rather than "". */
export function compact<T extends Record<string, unknown>>(obj: T): Partial<T> {
  const out: Partial<T> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v === "" || v === undefined) continue;
    (out as Record<string, unknown>)[k] = v;
  }
  return out;
}
