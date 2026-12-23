"""Domain enumerations. Stored as VARCHAR with CHECK constraints (non-native enums)."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


def db_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=40,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


class Role(StrEnum):
    PROGRAM_OWNER = "program_owner"
    HSE_COORDINATOR = "hse_coordinator"
    STAKEHOLDER_REVIEWER = "stakeholder_reviewer"
    HSE_MANAGER = "hse_manager"
    VIEWER = "viewer"
    DEMO_ADMIN = "demo_admin"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ProgramStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    UNDER_REVIEW = "under_review"
    ARCHIVED = "archived"


class ProgramCategory(StrEnum):
    OCCUPATIONAL_SAFETY = "occupational_safety"
    HEALTH_WELLBEING = "health_wellbeing"
    ENVIRONMENT = "environment"
    TRAINING_AWARENESS = "training_awareness"
    EMERGENCY_PREPAREDNESS = "emergency_preparedness"
    CONTINUOUS_IMPROVEMENT = "continuous_improvement"
    OTHER = "other"


class ProgramReviewDecision(StrEnum):
    CONTINUE = "continue"
    CONTINUE_WITH_ACTIONS = "continue_with_actions"
    RECOMMEND_ARCHIVE = "recommend_archive"


class ObligationSourceType(StrEnum):
    INTERNAL_POLICY = "internal_policy"
    PROGRAM_COMMITMENT = "program_commitment"
    ILLUSTRATIVE_REQUIREMENT = "illustrative_requirement"


class Recurrence(StrEnum):
    ONE_TIME = "one_time"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"
    CUSTOM = "custom"


class OccurrenceStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    EVIDENCE_SUBMITTED = "evidence_submitted"
    RETURNED = "returned"
    ACCEPTED = "accepted"
    WAIVED = "waived"
    CANCELED = "canceled"


OCCURRENCE_TERMINAL = {OccurrenceStatus.ACCEPTED, OccurrenceStatus.WAIVED, OccurrenceStatus.CANCELED}


class EvidenceDecision(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    RETURNED = "returned"


class DocumentType(StrEnum):
    POLICY = "policy"
    PROCEDURE = "procedure"
    GUIDELINE = "guideline"
    CHECKLIST = "checklist"
    FORM = "form"
    TRAINING_REFERENCE = "training_reference"


class Classification(StrEnum):
    DEMO_INTERNAL = "demo_internal"
    PUBLIC = "public"


class DocumentStatus(StrEnum):
    DRAFT = "draft"
    EFFECTIVE = "effective"
    ARCHIVED = "archived"


class RevisionStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    EFFECTIVE = "effective"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"
    ARCHIVED = "archived"


REVISION_OPEN = {
    RevisionStatus.DRAFT,
    RevisionStatus.IN_REVIEW,
    RevisionStatus.CHANGES_REQUESTED,
    RevisionStatus.APPROVED,
}
REVISION_PUBLISHED = {RevisionStatus.EFFECTIVE, RevisionStatus.SUPERSEDED, RevisionStatus.ARCHIVED}


class ReviewStatus(StrEnum):
    REQUESTED = "requested"
    IN_REVIEW = "in_review"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    CANCELED = "canceled"


REVIEW_OPEN = {ReviewStatus.REQUESTED, ReviewStatus.IN_REVIEW}


class ReviewTargetType(StrEnum):
    DOCUMENT_REVISION = "document_revision"
    CHANGE_VERSION = "change_version"


class AssignmentKind(StrEnum):
    REQUIRED = "required"
    CONSULTED = "consulted"
    FINAL_APPROVER = "final_approver"


class ReviewDecisionType(StrEnum):
    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"


class CommitteeStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class MeetingFrequency(StrEnum):
    MONTHLY = "monthly"
    BIMONTHLY = "bimonthly"
    QUARTERLY = "quarterly"
    AS_NEEDED = "as_needed"


class MeetingStatus(StrEnum):
    PLANNED = "planned"
    HELD = "held"
    MINUTES_DRAFT = "minutes_draft"
    REVIEWED = "reviewed"
    FINALIZED = "finalized"
    CANCELED = "canceled"


class AttendeeStatus(StrEnum):
    INVITED = "invited"
    PRESENT = "present"
    ABSENT = "absent"
    APOLOGIES = "apologies"


class MinutesStatus(StrEnum):
    DRAFT = "draft"
    FINALIZED = "finalized"
    SUPERSEDED = "superseded"


class ActionSource(StrEnum):
    PROGRAM_REVIEW = "program_review"
    OBLIGATION_OCCURRENCE = "obligation_occurrence"
    MEETING_DECISION = "meeting_decision"
    REVIEW_REQUEST = "review_request"
    CHANGE_REQUEST = "change_request"
    IMPROVEMENT = "improvement"


class ActionStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    VERIFIED = "verified"
    CANCELED = "canceled"


ACTION_TERMINAL = {ActionStatus.VERIFIED, ActionStatus.CANCELED}


class ActionCategory(StrEnum):
    PREVENTION = "prevention"
    CORRECTION = "correction"


class ChangeStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    IMPACT_ASSESSMENT = "impact_assessment"
    STAKEHOLDER_REVIEW = "stakeholder_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    IMPLEMENTATION = "implementation"
    EFFECTIVENESS_REVIEW = "effectiveness_review"
    CLOSED = "closed"
    WITHDRAWN = "withdrawn"


CHANGE_TERMINAL = {ChangeStatus.CLOSED, ChangeStatus.WITHDRAWN}


class EffectivenessOutcome(StrEnum):
    EFFECTIVE = "effective"
    PARTIALLY_EFFECTIVE = "partially_effective"
    NOT_EFFECTIVE = "not_effective"


class ImprovementStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    IMPLEMENTING = "implementing"
    EFFECTIVENESS_REVIEW = "effectiveness_review"
    COMPLETED = "completed"
    REVISE = "revise"


class JobStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class SubmissionDecision(StrEnum):
    VERIFIED = "verified"
    RETURNED = "returned"


class FeedbackDisposition(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    ACCEPTED_IN_PART = "accepted_in_part"
    DECLINED = "declined"


class CommunicationAudience(StrEnum):
    SUPERVISORS = "supervisors"
    WORKERS = "workers"


class CaseKind(StrEnum):
    STARTING = "starting"
    COMPLETED = "completed"
