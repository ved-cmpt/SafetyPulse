/** Date and label formatting. Instants are shown in the workspace timezone; date-only values are shown as-is. */

let workspaceTz = "America/Edmonton";

export function setWorkspaceTimezone(tz: string | undefined | null): void {
  if (tz) workspaceTz = tz;
}

export function getWorkspaceTimezone(): string {
  return workspaceTz;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Format a YYYY-MM-DD date without timezone conversion (business dates are local dates). */
export function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!m) return value;
  return `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])}, ${m[1]}`;
}

export function fmtDateTime(value: string | null | undefined, tz: string = workspaceTz): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: tz,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}

/** Local date (YYYY-MM-DD) of an instant in the workspace timezone. */
export function localDateOf(value: string | Date, tz: string = workspaceTz): string {
  const d = typeof value === "string" ? new Date(value) : value;
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** Convert an instant to a value for <input type="datetime-local"> in the workspace timezone. */
export function toLocalInput(value: string | null | undefined, tz: string = workspaceTz): string {
  if (!value) return "";
  const d = new Date(value);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: tz,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "00";
  const hour = get("hour") === "24" ? "00" : get("hour");
  return `${get("year")}-${get("month")}-${get("day")}T${hour}:${get("minute")}`;
}

/** Interpret a datetime-local value as wall time in the workspace timezone and return an ISO instant. */
export function fromLocalInput(value: string, tz: string = workspaceTz): string {
  const [datePart, timePart = "00:00"] = value.split("T");
  const [y, mo, d] = datePart.split("-").map(Number);
  const [h, mi] = timePart.split(":").map(Number);
  const asUtc = Date.UTC(y, mo - 1, d, h, mi);
  // offset of tz at that wall time (iterate twice for DST edges)
  let guess = asUtc;
  for (let i = 0; i < 2; i++) {
    const local = toLocalInput(new Date(guess).toISOString(), tz);
    const [ld, lt] = local.split("T");
    const [ly, lmo, lday] = ld.split("-").map(Number);
    const [lh, lmi] = lt.split(":").map(Number);
    const diff = Date.UTC(ly, lmo - 1, lday, lh, lmi) - asUtc;
    guess -= diff;
  }
  return new Date(guess).toISOString();
}

export function addDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

export function daysBetween(fromIso: string, toIso: string): number {
  const a = Date.parse(`${fromIso.slice(0, 10)}T00:00:00Z`);
  const b = Date.parse(`${toIso.slice(0, 10)}T00:00:00Z`);
  return Math.round((b - a) / 86400000);
}

const LABEL_OVERRIDES: Record<string, string> = {
  hse_manager: "HSE Manager",
  hse_coordinator: "HSE Coordinator",
  program_owner: "Program Owner",
  stakeholder_reviewer: "Stakeholder Reviewer",
  viewer: "Read-only Viewer",
  demo_admin: "Demo Administrator",
  demo_internal: "Demo internal",
  one_time: "One-time",
  evidence_submitted: "Evidence submitted",
  minutes_draft: "Minutes draft",
  in_review: "In review",
  changes_requested: "Changes requested",
  request_changes: "Request changes",
  final_approver: "Final approver",
  as_needed: "As needed",
  meeting_decision: "Meeting decision",
  obligation_occurrence: "Obligation occurrence",
  program_review: "Program review",
  review_request: "Document/change review",
  change_request: "Change request",
  document_revision: "Document revision",
  change_version: "Change proposal version",
  under_review: "Under review",
};

/** Human label for an enum value: "evidence_submitted" -> "Evidence submitted". */
export function label(value: string | null | undefined): string {
  if (!value) return "—";
  if (LABEL_OVERRIDES[value]) return LABEL_OVERRIDES[value];
  const s = value.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function truncate(s: string, n: number): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}
