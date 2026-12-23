/* Convenience aliases over the generated OpenAPI types (src/lib/api-types.ts; regenerate with `npm run gen:api`). */
import type { components } from "./api-types";

type S = components["schemas"];

export type ActionSubmissionOut = S["ActionSubmissionOut"];
export type CaseOut = S["CaseOut"];
export type CaseStage = S["CaseStage"];
export type CaseStep = S["CaseStep"];
export type CaseSummary = S["CaseSummary"];
export type CommunicationOut = S["CommunicationOut"];
export type FeedbackOut = S["FeedbackOut"];
export type QueueItem = S["QueueItem"];
export type ReviewQueue = S["ReviewQueue"];
export type ActionBrief = S["ActionBrief"];
export type ActionCategory = S["ActionCategory"];
export type ActionCreate = S["ActionCreate"];
export type ActionDetail = S["ActionDetail"];
export type ActionEventOut = S["ActionEventOut"];
export type ActionOut = S["ActionOut"];
export type ActionSource = S["ActionSource"];
export type ActionStatus = S["ActionStatus"];
export type ActionTransition = S["ActionTransition"];
export type ActionUpdate = S["ActionUpdate"];
export type AffectedDocOut = S["AffectedDocOut"];
export type AgendaItemIn = S["AgendaItemIn"];
export type AgendaItemOut = S["AgendaItemOut"];
export type AgendaUpdateIn = S["AgendaUpdateIn"];
export type AssignmentKind = S["AssignmentKind"];
export type AssignmentOut = S["AssignmentOut"];
export type AttendanceIn = S["AttendanceIn"];
export type AttendeeOut = S["AttendeeOut"];
export type AttendeeStatus = S["AttendeeStatus"];
export type AuditEventOut = S["AuditEventOut"];
export type ChangeCreate = S["ChangeCreate"];
export type ChangeDetail = S["ChangeDetail"];
export type ChangeOut = S["ChangeOut"];
export type ChangeStatus = S["ChangeStatus"];
export type ChangeTransition = S["ChangeTransition"];
export type ChangeUpdate = S["ChangeUpdate"];
export type ChangeVersionCreate = S["ChangeVersionCreate"];
export type ChangeVersionOut = S["ChangeVersionOut"];
export type Classification = S["Classification"];
export type ClosureCheck = S["ClosureCheck"];
export type CommentOut = S["CommentOut"];
export type CommitteeCreate = S["CommitteeCreate"];
export type CommitteeMemberOut = S["CommitteeMemberOut"];
export type CommitteeOut = S["CommitteeOut"];
export type CommitteeRef = S["CommitteeRef"];
export type CommitteeStatus = S["CommitteeStatus"];
export type CommitteeUpdate = S["CommitteeUpdate"];
export type DecisionActionIn = S["DecisionActionIn"];
export type DecisionOut = S["DecisionOut"];
export type DepartmentCreateIn = S["DepartmentCreateIn"];
export type DeptRef = S["DeptRef"];
export type DiffLine = S["DiffLine"];
export type DiffOut = S["DiffOut"];
export type DocumentCreate = S["DocumentCreate"];
export type DocumentDetail = S["DocumentDetail"];
export type DocumentOut = S["DocumentOut"];
export type DocumentStatus = S["DocumentStatus"];
export type DocumentTransition = S["DocumentTransition"];
export type DocumentType = S["DocumentType"];
export type EffectivenessOutcome = S["EffectivenessOutcome"];
export type EvidenceDecision = S["EvidenceDecision"];
export type EvidenceIn = S["EvidenceIn"];
export type EvidenceOut = S["EvidenceOut"];
export type ImplementationActionIn = S["ImplementationActionIn"];
export type ImprovementCreate = S["ImprovementCreate"];
export type ImprovementDetail = S["ImprovementDetail"];
export type ImprovementOut = S["ImprovementOut"];
export type ImprovementStatus = S["ImprovementStatus"];
export type ImprovementTransition = S["ImprovementTransition"];
export type ImprovementUpdate = S["ImprovementUpdate"];
export type MeOut = S["MeOut"];
export type MeasurementIn = S["MeasurementIn"];
export type MeasurementOut = S["MeasurementOut"];
export type MeetingCreate = S["MeetingCreate"];
export type MeetingDecisionIn = S["MeetingDecisionIn"];
export type MeetingDecisionOut = S["MeetingDecisionOut"];
export type MeetingDetail = S["MeetingDetail"];
export type MeetingFrequency = S["MeetingFrequency"];
export type MeetingOut = S["MeetingOut"];
export type MeetingStatus = S["MeetingStatus"];
export type MeetingTransition = S["MeetingTransition"];
export type MeetingUpdate = S["MeetingUpdate"];
export type MinutesIn = S["MinutesIn"];
export type MinutesOut = S["MinutesOut"];
export type MinutesStatus = S["MinutesStatus"];
export type NotificationOut = S["NotificationOut"];
export type ObjectiveIn = S["ObjectiveIn"];
export type ObjectiveOut = S["ObjectiveOut"];
export type ObligationBrief = S["ObligationBrief"];
export type ObligationCreate = S["ObligationCreate"];
export type ObligationOut = S["ObligationOut"];
export type ObligationSourceType = S["ObligationSourceType"];
export type ObligationUpdate = S["ObligationUpdate"];
export type OccurrenceDetail = S["OccurrenceDetail"];
export type OccurrenceOut = S["OccurrenceOut"];
export type OccurrenceStatus = S["OccurrenceStatus"];
export type OccurrenceTransition = S["OccurrenceTransition"];
export type PersonaOut = S["PersonaOut"];
export type PersonaSwitchIn = S["PersonaSwitchIn"];
export type Priority = S["Priority"];
export type ProgramCategory = S["ProgramCategory"];
export type ProgramCreate = S["ProgramCreate"];
export type ProgramOut = S["ProgramOut"];
export type ProgramRef = S["ProgramRef"];
export type ProgramReviewDecision = S["ProgramReviewDecision"];
export type ProgramReviewIn = S["ProgramReviewIn"];
export type ProgramReviewOut = S["ProgramReviewOut"];
export type ProgramStatus = S["ProgramStatus"];
export type ProgramTransition = S["ProgramTransition"];
export type ProgramUpdate = S["ProgramUpdate"];
export type Recurrence = S["Recurrence"];
export type ResetIn = S["ResetIn"];
export type ReviewBrief = S["ReviewBrief"];
export type ReviewCommentIn = S["ReviewCommentIn"];
export type ReviewCreate = S["ReviewCreate"];
export type ReviewDecisionIn = S["ReviewDecisionIn"];
export type ReviewDecisionType = S["ReviewDecisionType"];
export type ReviewDetail = S["ReviewDetail"];
export type ReviewOut = S["ReviewOut"];
export type ReviewStatus = S["ReviewStatus"];
export type ReviewTarget = S["ReviewTarget"];
export type ReviewTargetType = S["ReviewTargetType"];
export type ReviewTransition = S["ReviewTransition"];
export type RevisionCreate = S["RevisionCreate"];
export type RevisionOut = S["RevisionOut"];
export type RevisionStatus = S["RevisionStatus"];
export type RevisionSummary = S["RevisionSummary"];
export type RevisionTransition = S["RevisionTransition"];
export type RevisionUpdate = S["RevisionUpdate"];
export type Role = S["Role"];
export type SourceRef = S["SourceRef"];
export type UserCreateIn = S["UserCreateIn"];
export type UserRef = S["UserRef"];
export type UserUpdateIn = S["UserUpdateIn"];

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface MetricOut {
  key: string;
  label: string;
  value: number | null;
  display: string;
  definition: string;
  semantics: "as_of_now" | "period";
  numerator: number | null;
  denominator: number | null;
  link: string | null;
  note: string | null;
}

export interface DashboardOut {
  as_of: string;
  today: string;
  timezone: string;
  period_from: string;
  period_to: string;
  filters: { department_id: string | null; program_id: string | null; owner_id: string | null };
  metrics: MetricOut[];
  charts: Record<string, Array<Record<string, string | number>>>;
  lists: Record<string, Array<Record<string, string | number | boolean>>>;
  notice: string;
}

export interface WorkspaceInfo {
  id: string;
  name: string;
  timezone: string;
  today: string;
  is_demo: boolean;
  added_records: number;
  reset_count: number;
  expires_at: string | null;
}

export interface ReportOut {
  key: string;
  title: string;
  definition: string;
  generated_at: string;
  period_from: string;
  period_to: string;
  rows: Array<Record<string, string | number | boolean | null>>;
}

export interface SearchResult {
  type: string;
  id: string;
  code: string;
  title: string;
  link: string;
}

export interface SchedulerRun {
  job: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  details: Record<string, unknown> | null;
  error: string | null;
}
