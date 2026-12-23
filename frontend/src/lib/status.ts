export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent" | "muted";

const TONES: Record<string, Tone> = {
  // generic
  draft: "neutral",
  active: "success",
  inactive: "muted",
  archived: "muted",
  canceled: "muted",
  withdrawn: "muted",
  superseded: "muted",
  // programs
  under_review: "info",
  // occurrences
  not_started: "neutral",
  in_progress: "info",
  evidence_submitted: "accent",
  returned: "warning",
  accepted: "success",
  waived: "muted",
  overdue: "danger",
  // documents & reviews
  in_review: "accent",
  changes_requested: "warning",
  approved: "success",
  effective: "success",
  requested: "info",
  pending: "neutral",
  // meetings
  planned: "info",
  held: "accent",
  minutes_draft: "warning",
  reviewed: "accent",
  finalized: "success",
  invited: "neutral",
  present: "success",
  absent: "danger",
  apologies: "warning",
  // actions
  open: "info",
  submitted: "accent",
  verified: "success",
  // changes
  impact_assessment: "info",
  stakeholder_review: "accent",
  rejected: "danger",
  implementation: "info",
  effectiveness_review: "accent",
  closed: "success",
  // improvements
  proposed: "neutral",
  implementing: "info",
  completed: "success",
  revise: "warning",
  // priority
  low: "muted",
  medium: "neutral",
  high: "warning",
  critical: "danger",
  // jobs
  running: "info",
  succeeded: "success",
  failed: "danger",
  // effectiveness
  partially_effective: "warning",
  not_effective: "danger",
};

export function toneFor(status: string | null | undefined): Tone {
  if (!status) return "neutral";
  return TONES[status] ?? "neutral";
}

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-slate-100 text-slate-800 ring-slate-300",
  info: "bg-sky-50 text-sky-900 ring-sky-300",
  success: "bg-emerald-50 text-emerald-900 ring-emerald-300",
  warning: "bg-amber-50 text-amber-900 ring-amber-300",
  danger: "bg-red-50 text-red-900 ring-red-300",
  accent: "bg-teal-50 text-teal-900 ring-teal-300",
  muted: "bg-slate-50 text-slate-600 ring-slate-200",
};
