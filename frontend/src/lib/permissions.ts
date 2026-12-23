/**
 * Client-side permission hints. These only decide which controls to show; the server re-checks every
 * role, scope, assignment and independence rule and remains authoritative.
 */
import type {
  ActionOut,
  ChangeOut,
  DocumentOut,
  ImprovementOut,
  MeetingDetail,
  OccurrenceOut,
  ProgramOut,
  RevisionSummary,
} from "./types";

export interface Viewer {
  id: string;
  role: string;
  capabilities: string[];
}

export function can(viewer: Viewer | null | undefined, capability: string): boolean {
  return !!viewer && viewer.capabilities.includes(capability);
}

export function canAny(viewer: Viewer | null | undefined, ...capabilities: string[]): boolean {
  return capabilities.some((c) => can(viewer, c));
}

const isCoordination = (v: Viewer) => v.role === "hse_coordinator" || v.role === "hse_manager";
const isManager = (v: Viewer) => v.role === "hse_manager";

export interface TransitionSpec {
  transition: string;
  label: string;
  /** Reason prompt: "required", "optional" or absent (no reason field). */
  reason?: "required" | "optional";
  tone?: "primary" | "danger" | "default";
  help?: string;
}

export function programTransitions(v: Viewer | null, p: ProgramOut): TransitionSpec[] {
  if (!v) return [];
  const owner = p.owner?.id === v.id;
  const editor = owner || isCoordination(v);
  const out: TransitionSpec[] = [];
  if (p.status === "draft") {
    if (editor && !p.activation_requested_at)
      out.push({ transition: "request_activation", label: "Request activation", tone: "primary", help: "Requires an owner, at least one objective and a next review date. An HSE manager approves." });
    if (can(v, "programs.activate") && !owner)
      out.push({ transition: "activate", label: "Approve activation", tone: "primary", reason: "optional", help: "Independent manager approval; you cannot activate a program you own or created." });
  }
  if (p.status === "active" && editor) out.push({ transition: "start_review", label: "Start program review" });
  if (p.status !== "archived" && can(v, "programs.archive"))
    out.push({ transition: "archive", label: "Archive program", tone: "danger", reason: "required", help: "Open obligations and actions must be transferred to another active program or already closed." });
  return out;
}

export function occurrenceTransitions(v: Viewer | null, o: OccurrenceOut): TransitionSpec[] {
  if (!v) return [];
  const owner = o.obligation.owner.id === v.id;
  const out: TransitionSpec[] = [];
  if (o.status === "not_started" && (owner || isCoordination(v)) && can(v, "evidence.submit"))
    out.push({ transition: "start", label: "Start work" });
  if (o.status === "evidence_submitted" && can(v, "evidence.review") && !owner && (o.reviewer.id === v.id || isManager(v))) {
    out.push({ transition: "accept", label: "Accept evidence", tone: "primary", reason: "optional", help: "Accepting confirms the internal evidence check only — it is not a legal compliance conclusion." });
    out.push({ transition: "return", label: "Return evidence", reason: "required", help: "Explain what is missing so the owner can resubmit." });
  }
  if (!["accepted", "waived", "canceled"].includes(o.status) && can(v, "occurrences.waive") && !owner) {
    out.push({ transition: "waive", label: "Waive", reason: "required", tone: "danger", help: "Waived items are never counted as accepted." });
    out.push({ transition: "cancel", label: "Cancel occurrence", reason: "required", tone: "danger" });
  }
  return out;
}

export function canSubmitEvidence(v: Viewer | null, o: OccurrenceOut): boolean {
  if (!v || !can(v, "evidence.submit")) return false;
  const owner = o.obligation.owner.id === v.id;
  return (owner || isCoordination(v)) && ["not_started", "in_progress", "returned"].includes(o.status);
}

export function revisionTransitions(v: Viewer | null, doc: DocumentOut, rev: RevisionSummary): TransitionSpec[] {
  if (!v) return [];
  const editor = rev.editor.id === v.id;
  const out: TransitionSpec[] = [];
  if (doc.status === "archived") return out;
  if (["draft", "changes_requested"].includes(rev.status) && (editor || isCoordination(v)) && can(v, "documents.create"))
    out.push({ transition: "submit", label: rev.status === "changes_requested" ? "Resubmit for review" : "Submit for review", tone: "primary" });
  if (rev.status === "approved" && can(v, "documents.publish"))
    out.push({ transition: "publish", label: "Publish revision", tone: "primary", help: "Makes this revision effective and supersedes the current effective version in one step." });
  if (["draft", "in_review", "changes_requested", "approved"].includes(rev.status) && (editor || isManager(v)))
    out.push({ transition: "withdraw", label: "Withdraw revision", reason: "required", tone: "danger" });
  return out;
}

export function actionTransitions(v: Viewer | null, a: ActionOut): TransitionSpec[] {
  if (!v) return [];
  const assignee = a.assignee.id === v.id;
  const out: TransitionSpec[] = [];
  if (a.status === "open" && assignee) out.push({ transition: "start", label: "Start", tone: "primary" });
  if (["open", "in_progress"].includes(a.status) && assignee)
    out.push({ transition: "submit", label: "Submit for verification", tone: "primary" });
  if (a.status === "submitted" && can(v, "actions.verify") && !assignee && (!a.verifier || a.verifier.id === v.id || isManager(v))) {
    out.push({ transition: "verify", label: "Verify", tone: "primary", reason: "optional", help: "Independent verification: you cannot verify an action you are assigned or submitted." });
    out.push({ transition: "reject", label: "Reject (return to assignee)", reason: "required" });
  }
  if (!["verified", "canceled"].includes(a.status) && can(v, "actions.cancel") && !assignee)
    out.push({ transition: "cancel", label: "Cancel action", reason: "required", tone: "danger" });
  if (a.status === "verified" && can(v, "actions.verify") && !assignee)
    out.push({ transition: "reopen", label: "Reopen", reason: "required", help: "Use this when the evidence proves wrong. The earlier submission and its verification stay in the history." });
  return out;
}

export function meetingTransitions(v: Viewer | null, m: MeetingDetail, chairId?: string, coordinatorId?: string): TransitionSpec[] {
  if (!v) return [];
  const officer = v.id === chairId || v.id === coordinatorId || isCoordination(v);
  const draft = m.minutes?.find((x) => x.status === "draft");
  const author = draft?.author.id === v.id;
  const out: TransitionSpec[] = [];
  if (m.status === "planned" && officer) {
    out.push({ transition: "mark_held", label: "Mark as held", tone: "primary" });
    out.push({ transition: "cancel", label: "Cancel meeting", reason: "required", tone: "danger" });
  }
  if (m.status === "minutes_draft" && draft && !author && (isCoordination(v) || v.id === chairId)) {
    out.push({ transition: "review_approve", label: "Approve minutes review", tone: "primary", reason: "optional" });
    out.push({ transition: "review_return", label: "Return minutes to author", reason: "required" });
  }
  if (m.status === "reviewed" && !author && (isCoordination(v) || v.id === chairId))
    out.push({ transition: "finalize", label: "Finalize minutes", tone: "primary", help: "Finalized minutes become read-only; later changes require an amendment with a reason." });
  return out;
}

export function changeTransitions(v: Viewer | null, c: ChangeOut): TransitionSpec[] {
  if (!v) return [];
  const party = c.proposer.id === v.id || c.owner.id === v.id;
  const out: TransitionSpec[] = [];
  switch (c.status) {
    case "draft":
      if (party || isCoordination(v)) out.push({ transition: "submit", label: "Submit change request", tone: "primary" });
      break;
    case "submitted":
      if (can(v, "changes.assess")) {
        out.push({ transition: "begin_assessment", label: "Begin impact assessment", tone: "primary" });
        out.push({ transition: "return_to_draft", label: "Return to draft", reason: "required" });
      }
      break;
    case "impact_assessment":
      if (can(v, "changes.assess")) {
        out.push({ transition: "send_for_review", label: "Send for stakeholder review", tone: "primary" });
        out.push({ transition: "return_to_draft", label: "Return to draft", reason: "required" });
      }
      if (can(v, "changes.decide") && !party) out.push({ transition: "reject", label: "Reject change", reason: "required", tone: "danger" });
      break;
    case "stakeholder_review":
      if (can(v, "changes.decide") && !party) out.push({ transition: "reject", label: "Reject change", reason: "required", tone: "danger" });
      break;
    case "approved":
      if (c.owner.id === v.id || isCoordination(v)) out.push({ transition: "start_implementation", label: "Start implementation", tone: "primary" });
      break;
    case "implementation":
      if (c.owner.id === v.id || isCoordination(v)) out.push({ transition: "begin_effectiveness_review", label: "Begin effectiveness review", tone: "primary" });
      break;
    case "effectiveness_review":
      if (c.owner.id === v.id || isCoordination(v)) out.push({ transition: "record_effectiveness", label: "Record effectiveness result", tone: "primary" });
      if (can(v, "changes.close") && !party) out.push({ transition: "close", label: "Close change", tone: "primary" });
      break;
  }
  if (["draft", "submitted", "impact_assessment", "rejected"].includes(c.status) && (party || isManager(v)))
    out.push({ transition: "withdraw", label: "Withdraw", reason: "required", tone: "danger" });
  return out;
}

export function improvementTransitions(v: Viewer | null, i: ImprovementOut): TransitionSpec[] {
  if (!v) return [];
  const owner = i.owner.id === v.id;
  const editor = owner || isCoordination(v);
  const out: TransitionSpec[] = [];
  if (i.status === "proposed" && can(v, "improvements.approve") && !owner)
    out.push({ transition: "approve", label: "Approve initiative", tone: "primary", reason: "optional" });
  if (["approved", "revise"].includes(i.status) && editor) out.push({ transition: "start", label: "Start implementation", tone: "primary" });
  if (i.status === "implementing" && editor)
    out.push({ transition: "begin_effectiveness_review", label: "Begin effectiveness review", tone: "primary", help: "Requires at least one recorded measurement." });
  if (i.status === "effectiveness_review" && can(v, "improvements.approve") && !owner) {
    out.push({ transition: "complete", label: "Complete initiative", tone: "primary" });
    out.push({ transition: "revise", label: "Send back for revision", reason: "required" });
  }
  return out;
}
