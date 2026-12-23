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
  // feedback
  accepted_in_part: "success",
  declined: "muted",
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
  neutral: "border-slate-300 text-slate-700",
  info: "border-slate-300 text-slate-700",
  success: "border-teal-700/40 text-teal-800",
  warning: "border-amber-400 bg-amber-50 text-amber-900",
  danger: "border-red-300 bg-red-50 text-red-800",
  accent: "border-teal-700/40 text-teal-800",
  muted: "border-slate-200 text-slate-600",
};

/** Marker shown before a status label: filled when settled, outlined while still moving. */
export const TONE_MARKS: Record<Tone, string> = {
  neutral: "border border-slate-500",
  info: "bg-slate-500",
  success: "bg-teal-700",
  warning: "bg-amber-500",
  danger: "bg-red-600",
  accent: "border-2 border-teal-700",
  muted: "bg-slate-300",
};

export const TONE_TEXT: Record<Tone, string> = {
  neutral: "text-slate-700",
  info: "text-slate-800",
  success: "text-teal-800",
  warning: "text-amber-900",
  danger: "text-red-800",
  accent: "text-teal-800",
  muted: "text-slate-600",
};
