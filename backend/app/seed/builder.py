"""Deterministic seed for one demo workspace: "Northbridge Construction Group (Demo)".

All dates are relative to the workspace's local "today" at seed/reset time. All people,
programs, obligations and documents are fictional. Records are inserted in states that satisfy
the same rules the services enforce (independent approval, evidence history, etc.).
"""

from __future__ import annotations

import uuid
import zlib
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, cast
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core import clock
from app.models import (
    Action,
    ActionEvent,
    ActionSubmission,
    AgendaItem,
    AuditEvent,
    ChangeAffectedDepartment,
    ChangeAffectedDocument,
    ChangeAffectedProgram,
    ChangeRequest,
    ChangeVersion,
    CodeCounter,
    Committee,
    CommitteeMember,
    CommitteeProgram,
    Department,
    DepartmentMembership,
    Document,
    DocumentRevision,
    EvidenceSubmission,
    Improvement,
    ImprovementMeasurement,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    MinutesRevision,
    Obligation,
    ObligationOccurrence,
    Program,
    ProgramObjective,
    ProgramReview,
    ReviewAssignment,
    ReviewDecision,
    ReviewRequest,
    User,
    Workspace,
)
from app.models.enums import (
    ActionSource,
    ActionStatus,
    AssignmentKind,
    AttendeeStatus,
    ChangeStatus,
    Classification,
    DocumentStatus,
    DocumentType,
    EffectivenessOutcome,
    EvidenceDecision,
    ImprovementStatus,
    MeetingFrequency,
    MeetingStatus,
    MinutesStatus,
    ObligationSourceType,
    OccurrenceStatus,
    Priority,
    ProgramCategory,
    ProgramReviewDecision,
    ProgramStatus,
    Recurrence,
    ReviewDecisionType,
    ReviewStatus,
    ReviewTargetType,
    RevisionStatus,
    Role,
    SubmissionDecision,
)
from app.models.work import ACTION_SOURCE_COLUMNS
from app.seed import content as C
from app.seed.cases import Attempt, seed_cases
from app.services import obligations as obligation_service
from app.services.changes import version_hash
from app.services.documents import content_hash

CASE_PREFIXES = {"MTG", "ACT", "CHG", "IMP", "DEC"}
ORG_NAME = "Northbridge Construction Group (Demo)"


class Seeder:
    def __init__(self, db: Session, ws: Workspace):
        self.db = db
        self.ws = ws
        self.tz = ZoneInfo(ws.timezone)
        self.T = clock.local_today(ws.timezone)
        self.now = clock.utcnow()
        self.u: dict[str, User] = {}
        self.d: dict[str, Department] = {}
        self.p: dict[str, Program] = {}
        self.o: dict[str, Obligation] = {}
        self.occ: dict[tuple[str, int], ObligationOccurrence] = {}
        self.doc: dict[str, Document] = {}
        self.rev: dict[str, DocumentRevision] = {}
        self.rr: dict[str, ReviewRequest] = {}
        self.chg: dict[str, ChangeRequest] = {}
        self.cv: dict[str, ChangeVersion] = {}
        self.dec: dict[str, MeetingDecision] = {}
        self.mtg: dict[str, Meeting] = {}
        self.imp: dict[str, Improvement] = {}
        self.prv: dict[str, ProgramReview] = {}
        self.actions: list[Action] = []
        # The documented case owns 001 (and DEC-002), so older demo records start after it.
        self.codes: dict[str, int] = dict.fromkeys(CASE_PREFIXES, 1) | {"DEC": 2}
        self.fixed: dict[str, str] = {}

    # ---- helpers --------------------------------------------------------------------------
    def day(self, offset: int) -> date:
        return self.T + timedelta(days=offset)

    def at(self, offset: int, hour: int = 10, minute: int = 0) -> datetime:
        instant = datetime.combine(self.day(offset), time(hour, minute), tzinfo=self.tz).astimezone(UTC)
        return min(instant, self.now - timedelta(minutes=1)) if offset <= 0 else instant

    def code(self, prefix: str, width: int = 3) -> str:
        """Codes are handed out in memory; the counters are stored once at the end of the run."""
        if prefix in self.fixed:
            return self.fixed.pop(prefix)
        self.codes[prefix] = value = self.codes.get(prefix, 0) + 1
        return f"{prefix}-{value:0{width}d}"

    def add(self, obj: Any, created: datetime | None = None) -> Any:
        obj.workspace_id = self.ws.id
        if created is not None:
            obj.created_at = created
            obj.updated_at = created
        self.db.add(obj)
        return obj

    def audit(
        self,
        resource_type: str,
        resource: Any,
        action: str,
        actor: str | None,
        when: datetime,
        after: dict | None = None,
        before: dict | None = None,
        note: str | None = None,
    ) -> None:
        self.db.add(
            AuditEvent(
                workspace_id=self.ws.id,
                actor_id=self.u[actor].id if actor else None,
                action=action,
                resource_type=resource_type,
                resource_id=resource.id,
                resource_code=getattr(resource, "code", None),
                department_id=getattr(resource, "department_id", None),
                before=before,
                after=after,
                note=note,
                request_id="seed",
                created_at=when,
                updated_at=when,
            )
        )

    # ---- identity -------------------------------------------------------------------------------
    def identity(self) -> None:
        for code, name, desc in [
            ("CHSE", "Corporate HSE", "Corporate health, safety and environment governance (fictional)."),
            ("FOPS", "Field Operations", "Fictional construction field crews and supervisors."),
            ("LND", "Learning & Development", "Fictional training and orientation team."),
            ("ENV", "Environmental Programs", "Fictional environmental stewardship team."),
        ]:
            self.d[code] = self.add(Department(code=code, name=name, description=desc))
        self.db.flush()
        all_depts = list(self.d)
        people = [
            (
                "mgr1",
                "morgan.hale",
                "Morgan Hale",
                "HSE Manager",
                Role.HSE_MANAGER,
                "CHSE",
                all_depts,
                "Approves activations, final document approvals, exceptions and closures.",
            ),
            (
                "mgr2",
                "jordan.avery",
                "Jordan Avery",
                "HSE Manager, Field Operations",
                Role.HSE_MANAGER,
                "FOPS",
                all_depts,
                "Second manager so that independent approvals are always possible.",
            ),
            (
                "coord1",
                "casey.brooks",
                "Casey Brooks",
                "HSE Coordinator",
                Role.HSE_COORDINATOR,
                "CHSE",
                all_depts,
                "Facilitates reviews, checks evidence, verifies actions, publishes approved documents.",
            ),
            (
                "coord2",
                "taylor.quinn",
                "Taylor Quinn",
                "HSE Coordinator, Environment",
                Role.HSE_COORDINATOR,
                "ENV",
                ["ENV", "FOPS", "CHSE"],
                "Coordinates environmental programs and their evidence reviews.",
            ),
            (
                "po1",
                "sam.okafor",
                "Sam Okafor",
                "Program Owner, Field Operations",
                Role.PROGRAM_OWNER,
                "FOPS",
                ["FOPS", "CHSE"],
                "Owns hazard awareness, emergency preparedness and procedure review programs.",
            ),
            (
                "po2",
                "jamie.lindqvist",
                "Jamie Lindqvist",
                "Program Owner, L&D and Environment",
                Role.PROGRAM_OWNER,
                "LND",
                ["LND", "ENV", "CHSE"],
                "Owns orientation, stewardship and wellbeing programs.",
            ),
            (
                "rev1",
                "robin.marsh",
                "Robin Marsh",
                "Site Superintendent (Stakeholder Reviewer)",
                Role.STAKEHOLDER_REVIEWER,
                "FOPS",
                ["FOPS", "CHSE"],
                "Reviews field procedures and change proposals assigned to them.",
            ),
            (
                "rev2",
                "avery.kim",
                "Avery Kim",
                "Training Lead (Stakeholder Reviewer)",
                Role.STAKEHOLDER_REVIEWER,
                "LND",
                ["LND", "ENV", "CHSE"],
                "Reviews training and environmental documents assigned to them.",
            ),
            (
                "viewer",
                "parker.lee",
                "Parker Lee",
                "Project Manager (Read-only)",
                Role.VIEWER,
                "FOPS",
                ["FOPS", "CHSE"],
                "Views published documents, active programs and aggregate dashboards.",
            ),
            (
                "admin",
                "demo.admin",
                "Riley Demo",
                "Demo Administrator",
                Role.DEMO_ADMIN,
                "CHSE",
                all_depts,
                "Configures fictional users and departments; can reset this demo workspace.",
            ),
        ]
        for key, username, name, title, role, dept, _scope, summary in people:
            user = self.add(
                User(
                    username=username,
                    display_name=name,
                    job_title=title,
                    role=role,
                    department_id=self.d[dept].id,
                    is_active=True,
                    persona_summary=summary,
                )
            )
            self.u[key] = user
        self.db.flush()
        for person in people:
            key, scope = person[0], person[6]
            for dept in scope:
                self.add(DepartmentMembership(user_id=self.u[key].id, department_id=self.d[dept].id))
        self.db.flush()

    # ---- programs ---------------------------------------------------------------------------------
    def programs(self) -> None:
        spec = [
            (
                "P1",
                "Hazard Awareness Program",
                ProgramCategory.OCCUPATIONAL_SAFETY,
                "FOPS",
                "po1",
                "mgr2",
                ProgramStatus.ACTIVE,
                6,
                75,
                -420,
                "Keeps field crews aware of changing site hazards through briefings and communication boards.",
                [
                    ("Hazard briefings recorded for every shift", "Share of shifts with a recorded briefing", ">= 95%"),
                    ("Communication boards current", "Monthly board checks completed", "100%"),
                ],
            ),
            (
                "P2",
                "Environmental Stewardship Program",
                ProgramCategory.ENVIRONMENT,
                "ENV",
                "po2",
                "mgr1",
                ProgramStatus.ACTIVE,
                12,
                140,
                -500,
                "Coordinates waste segregation, spill preparedness and environmental awareness.",
                [
                    ("Improve waste segregation accuracy", "Correctly segregated loads", ">= 92%"),
                    ("Spill kits verified each quarter", "Quarterly verification completed", "100%"),
                ],
            ),
            (
                "P3",
                "Contractor Orientation Program",
                ProgramCategory.TRAINING_AWARENESS,
                "LND",
                "po2",
                "mgr1",
                ProgramStatus.ACTIVE,
                12,
                25,
                -380,
                "Ensures contractors receive a consistent orientation before starting work.",
                [("Orientation completed before site access", "Completion log reviewed monthly", "100%")],
            ),
            (
                "P4",
                "Emergency Preparedness Program",
                ProgramCategory.EMERGENCY_PREPAREDNESS,
                "CHSE",
                "po1",
                "mgr1",
                ProgramStatus.UNDER_REVIEW,
                12,
                -3,
                -760,
                "Schedules drills, maintains contact lists and coordinates debriefs.",
                [
                    ("Quarterly drill held and debriefed", "Debrief records accepted", "4 per year"),
                    ("Emergency contacts verified monthly", "Verification accepted", "12 per year"),
                ],
            ),
            (
                "P5",
                "Procedure Review Program",
                ProgramCategory.CONTINUOUS_IMPROVEMENT,
                "CHSE",
                "po1",
                "mgr1",
                ProgramStatus.ACTIVE,
                12,
                160,
                -600,
                "Keeps controlled documents current through scheduled reviews and document control.",
                [("Documents reviewed before their review date", "Effective documents within review date", ">= 90%")],
            ),
            (
                "P6",
                "Health & Wellbeing Awareness Program",
                ProgramCategory.HEALTH_WELLBEING,
                "LND",
                "po2",
                "mgr2",
                ProgramStatus.ACTIVE,
                12,
                210,
                -300,
                "Awareness campaigns on ergonomics and wellbeing (no personal health information is recorded).",
                [("Quarterly awareness campaign delivered", "Campaign record accepted", "4 per year")],
            ),
            (
                "P7",
                "Field Supervision Standards Program",
                ProgramCategory.OCCUPATIONAL_SAFETY,
                "FOPS",
                "po1",
                "mgr2",
                ProgramStatus.DRAFT,
                12,
                365,
                -6,
                "Proposed program to standardize daily supervision checks (awaiting manager activation).",
                [("Daily supervision checklist adopted", "Crews using the checklist", "All demo crews")],
            ),
            (
                "P8",
                "Legacy Spill Kit Audit Program",
                ProgramCategory.ENVIRONMENT,
                "ENV",
                "po2",
                "mgr1",
                ProgramStatus.ARCHIVED,
                12,
                None,
                -900,
                "Superseded by the Environmental Stewardship Program.",
                [("Annual spill kit audit", "Audit completed", "1 per year")],
            ),
        ]
        for key, name, cat, dept, owner, sponsor, status, freq, next_review, created, desc, objectives in spec:
            prog = self.add(
                Program(
                    code=self.code("PRG"),
                    name=name,
                    description=desc,
                    category=cat,
                    department_id=self.d[dept].id,
                    owner_id=self.u[owner].id,
                    sponsor_id=self.u[sponsor].id,
                    created_by_id=self.u[owner].id,
                    start_date=self.day(created),
                    review_frequency_months=freq,
                    next_review_date=self.day(next_review) if next_review is not None else None,
                    status=status,
                    success_measures="; ".join(o[0] for o in objectives),
                    archive_reason="Merged into PRG-002 Environmental Stewardship Program."
                    if status == ProgramStatus.ARCHIVED
                    else None,
                    activated_by_id=self.u[sponsor].id if status != ProgramStatus.DRAFT else None,
                    activated_at=self.at(created + 5) if status != ProgramStatus.DRAFT else None,
                    archived_at=self.at(-120) if status == ProgramStatus.ARCHIVED else None,
                ),
                created=self.at(created),
            )
            self.p[key] = prog
            self.db.flush()
            for i, (title, measure, target) in enumerate(objectives):
                self.add(
                    ProgramObjective(program_id=prog.id, title=title, measure=measure, target=target, sort_order=i)
                )
            self.audit("program", prog, "create", owner, self.at(created), after={"status": "draft", "name": name})
            if status != ProgramStatus.DRAFT:
                self.audit(
                    "program",
                    prog,
                    "transition:activate",
                    sponsor,
                    self.at(created + 5),
                    before={"status": "draft"},
                    after={"status": "active"},
                )
            if status == ProgramStatus.ARCHIVED:
                self.audit(
                    "program",
                    prog,
                    "transition:archive",
                    sponsor,
                    self.at(-120),
                    before={"status": "active"},
                    after={"status": "archived"},
                    note=prog.archive_reason,
                )
        self.db.flush()
        reviews = [
            (
                "R-P1a",
                "P1",
                -380,
                -200,
                "coord1",
                ProgramReviewDecision.CONTINUE_WITH_ACTIONS,
                165 - 200,
                "Briefings mostly recorded; late paper records remain a gap.",
                "Late records in two crews.",
                "Pilot a digital briefing record; refresh boards.",
            ),
            (
                "R-P1b",
                "P1",
                -199,
                -15,
                "coord1",
                ProgramReviewDecision.CONTINUE,
                75,
                "Late records reduced after the pilot (see IMP-002).",
                "Board checks occasionally missed.",
                "Keep monthly board check obligation.",
            ),
            (
                "R-P2",
                "P2",
                -470,
                -100,
                "coord2",
                ProgramReviewDecision.CONTINUE_WITH_ACTIONS,
                140,
                "Segregation accuracy improving; spill kit checks on time.",
                "Yard B kit location hard to reach.",
                "Raise a change request to relocate Yard B spill kit.",
            ),
            (
                "R-P4",
                "P4",
                -760,
                -370,
                "coord2",
                ProgramReviewDecision.CONTINUE,
                -3,
                "All quarterly drills held.",
                "Contact list verification late twice.",
                "Move to monthly verification.",
            ),
        ]
        for key, pkey, start, end, reviewer, decision, _nr, summary, gaps, recs in reviews:
            prv = self.add(
                ProgramReview(
                    program_id=self.p[pkey].id,
                    code=self.code("PRV"),
                    period_start=self.day(start),
                    period_end=self.day(end),
                    progress_summary=summary,
                    evidence="Program dashboard export and accepted obligation evidence (fictional).",
                    gaps=gaps,
                    recommendations=recs,
                    next_review_date=self.day(end + 180),
                    reviewer_id=self.u[reviewer].id,
                    decision=decision,
                    reviewed_at=self.at(end + 2),
                ),
                created=self.at(end + 2),
            )
            self.prv[key] = prv
        self.db.flush()
        self.audit(
            "program",
            self.p["P4"],
            "transition:start_review",
            "po1",
            self.at(-4),
            before={"status": "active"},
            after={"status": "under_review"},
        )

    # ---- obligations ---------------------------------------------------------------------------------
    def obligations(self) -> None:
        spec = [
            # key, program, title, recurrence, custom, anchor, owner, reviewer, priority, source
            (
                "O1",
                "P1",
                "Monthly hazard awareness briefing summary",
                Recurrence.MONTHLY,
                None,
                -80,
                "po1",
                "coord1",
                Priority.HIGH,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O2",
                "P1",
                "Quarterly hazard register review",
                Recurrence.QUARTERLY,
                None,
                -95,
                "po1",
                "coord1",
                Priority.HIGH,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O3",
                "P1",
                "Annual hazard awareness program evaluation",
                Recurrence.ANNUAL,
                None,
                40,
                "po1",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O4",
                "P1",
                "Site hazard communication board check",
                Recurrence.MONTHLY,
                None,
                -20,
                "po1",
                "coord1",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O5",
                "P2",
                "Monthly waste segregation inspection summary",
                Recurrence.MONTHLY,
                None,
                -70,
                "po2",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O6",
                "P2",
                "Quarterly environmental objectives progress report",
                Recurrence.QUARTERLY,
                None,
                -60,
                "po2",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O7",
                "P2",
                "Spill kit inventory verification",
                Recurrence.QUARTERLY,
                None,
                -30,
                "po2",
                "coord2",
                Priority.HIGH,
                ObligationSourceType.ILLUSTRATIVE_REQUIREMENT,
            ),
            (
                "O8",
                "P2",
                "Annual environmental aspects register refresh",
                Recurrence.ANNUAL,
                None,
                -10,
                "po2",
                "coord2",
                Priority.HIGH,
                ObligationSourceType.ILLUSTRATIVE_REQUIREMENT,
            ),
            (
                "O9",
                "P3",
                "Contractor orientation completion log review",
                Recurrence.MONTHLY,
                None,
                -50,
                "po2",
                "coord1",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O10",
                "P3",
                "Orientation content accuracy check",
                Recurrence.QUARTERLY,
                None,
                -85,
                "po2",
                "coord1",
                Priority.LOW,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O11",
                "P3",
                "Orientation module launch sign-off",
                Recurrence.ONE_TIME,
                None,
                -25,
                "po2",
                "coord1",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O12",
                "P4",
                "Quarterly emergency drill debrief record",
                Recurrence.QUARTERLY,
                None,
                -120,
                "po1",
                "coord2",
                Priority.HIGH,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O13",
                "P4",
                "Emergency contact list verification",
                Recurrence.MONTHLY,
                None,
                -40,
                "po1",
                "coord2",
                Priority.HIGH,
                ObligationSourceType.ILLUSTRATIVE_REQUIREMENT,
            ),
            (
                "O14",
                "P4",
                "Annual emergency response plan review",
                Recurrence.ANNUAL,
                None,
                25,
                "po1",
                "coord1",
                Priority.HIGH,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O15",
                "P4",
                "First-aid kit restocking confirmation",
                Recurrence.CUSTOM,
                2,
                -55,
                "po1",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.ILLUSTRATIVE_REQUIREMENT,
            ),
            (
                "O16",
                "P5",
                "Quarterly program documentation review",
                Recurrence.QUARTERLY,
                None,
                -90,
                "po1",
                "coord1",
                Priority.HIGH,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O17",
                "P5",
                "Document control register reconciliation",
                Recurrence.MONTHLY,
                None,
                -35,
                "coord1",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.INTERNAL_POLICY,
            ),
            (
                "O18",
                "P5",
                "Annual procedure library health check",
                Recurrence.ANNUAL,
                None,
                -150,
                "po1",
                "coord1",
                Priority.LOW,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O19",
                "P6",
                "Wellbeing awareness campaign record",
                Recurrence.QUARTERLY,
                None,
                -45,
                "po2",
                "coord1",
                Priority.LOW,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O20",
                "P6",
                "Ergonomic awareness session log",
                Recurrence.MONTHLY,
                None,
                -15,
                "po2",
                "coord1",
                Priority.LOW,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O21",
                "P6",
                "Annual wellbeing program feedback summary",
                Recurrence.ANNUAL,
                None,
                -200,
                "po2",
                "coord1",
                Priority.LOW,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O22",
                "P1",
                "Toolbox talk topic rotation plan",
                Recurrence.QUARTERLY,
                None,
                -15,
                "po1",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O23",
                "P2",
                "Stormwater awareness poster refresh",
                Recurrence.ONE_TIME,
                None,
                12,
                "po2",
                "coord2",
                Priority.LOW,
                ObligationSourceType.PROGRAM_COMMITMENT,
            ),
            (
                "O24",
                "P2",
                "Contractor environmental briefing acknowledgment check",
                Recurrence.MONTHLY,
                None,
                -100,
                "po2",
                "coord2",
                Priority.MEDIUM,
                ObligationSourceType.ILLUSTRATIVE_REQUIREMENT,
            ),
        ]
        horizon = self.day(60)
        for key, pkey, title, rec, custom, anchor, owner, reviewer, prio, src in spec:
            prog = self.p[pkey]
            obl = self.add(
                Obligation(
                    code=self.code("OBL"),
                    program_id=prog.id,
                    title=title,
                    description=f"Fictional internal requirement for the {prog.name}. Not a statutory obligation.",
                    source_type=src,
                    source_reference=f"{prog.code} commitment {key} (illustrative internal reference)",
                    owner_id=self.u[owner].id,
                    reviewer_id=self.u[reviewer].id,
                    department_id=prog.department_id,
                    recurrence=rec,
                    custom_interval_months=custom,
                    first_due_date=self.day(anchor),
                    required_evidence="Summary of what was done and a fictional record reference (e.g. DMS-#### demo ID).",
                    priority=prio,
                    is_active=True,
                    created_by_id=self.u["coord1"].id,
                ),
                created=self.at(min(anchor, 0) - 20),
            )
            self.o[key] = obl
            self.db.flush()
            obligation_service.generate_occurrences(self.db, obl, horizon)
            self.audit(
                "obligation",
                obl,
                "create",
                "coord1",
                self.at(min(anchor, 0) - 20),
                after={"recurrence": rec.value, "first_due_date": self.day(anchor).isoformat()},
            )
        self.db.flush()
        from sqlalchemy import select

        for occ in self.db.scalars(select(ObligationOccurrence).where(ObligationOccurrence.workspace_id == self.ws.id)):
            key = next(k for k, o in self.o.items() if o.id == occ.obligation_id)
            self.occ[(key, occ.sequence)] = occ
        self._occurrence_states()

    def _evidence(
        self,
        occ: ObligationOccurrence,
        owner: str,
        submitted: datetime,
        *,
        decision: EvidenceDecision,
        decider: str | None = None,
        decided: datetime | None = None,
        reason: str | None = None,
        reference: str | None = None,
        summary: str | None = None,
    ) -> None:
        self.add(
            EvidenceSubmission(
                occurrence_id=occ.id,
                summary=summary
                or f"Completed {occ.obligation.title.lower()} for the period; summary attached (fictional).",
                reference=reference or f"DMS-{zlib.crc32(occ.code.encode()) % 9000 + 1000} (fictional record)",
                notes="",
                submitted_by_id=self.u[owner].id,
                submitted_at=submitted,
                decision=decision,
                decided_by_id=self.u[decider].id if decider else None,
                decided_at=decided,
                decision_reason=reason,
            ),
            created=submitted,
        )

    def _occurrence_states(self) -> None:
        owner_key = {o.id: k for k, o in self.u.items()}
        overrides = {
            ("O2", 1): "in_progress_overdue",
            ("O8", 0): "not_started",
            ("O13", 1): "returned",
            ("O21", 0): "waived",
            ("O17", 1): "submitted",
            ("O5", 2): "submitted",
            ("O24", 3): "in_progress_overdue",
            ("O10", 1): "in_progress",
        }
        late_keys = {("O1", 1), ("O9", 0), ("O12", 1), ("O24", 1)}
        for (key, seq), occ in sorted(self.occ.items(), key=lambda kv: kv[1].due_date):
            obl = self.o[key]
            owner = owner_key[obl.owner_id]
            reviewer = owner_key[obl.reviewer_id]
            due_off = (occ.due_date - self.T).days
            state = overrides.get((key, seq))
            if state is None:
                state = "accepted" if due_off < 0 else "not_started"
            if state == "accepted":
                late = (key, seq) in late_keys
                sub_off = due_off + (1 if late else -3)
                acc_off = due_off + (2 if late else -1)
                acc_off = min(acc_off, -1)
                sub_off = min(sub_off, acc_off)
                summary = reference = None
                if key == "O16":
                    summary = (
                        "Quarterly review of program documentation completed: 6 controlled documents checked "
                        "against their review dates; 1 flagged for revision (fictional)."
                    )
                    reference = "DOC-CTRL-REG-Q (fictional document register extract)"
                self._evidence(
                    occ,
                    owner,
                    self.at(sub_off, 9),
                    decision=EvidenceDecision.ACCEPTED,
                    decider=reviewer,
                    decided=self.at(acc_off, 15),
                    reference=reference,
                    summary=summary,
                )
                occ.status = OccurrenceStatus.ACCEPTED
                occ.accepted_at = self.at(acc_off, 15)
                occ.accepted_by_id = self.u[reviewer].id
                occ.version = 4
                self.audit(
                    "obligation_occurrence",
                    occ,
                    "evidence_submitted",
                    owner,
                    self.at(sub_off, 9),
                    after={"status": "evidence_submitted"},
                )
                self.audit(
                    "obligation_occurrence",
                    occ,
                    "approval",
                    reviewer,
                    self.at(acc_off, 15),
                    before={"status": "evidence_submitted"},
                    after={"status": "accepted"},
                )
            elif state == "returned":
                self._evidence(
                    occ,
                    owner,
                    self.at(due_off - 2, 9),
                    decision=EvidenceDecision.RETURNED,
                    decider=reviewer,
                    decided=self.at(due_off + 1, 11),
                    reason="Contact list extract is missing the after-hours numbers; resubmit with the full list.",
                )
                occ.status = OccurrenceStatus.RETURNED
                occ.version = 4
                self.audit(
                    "obligation_occurrence",
                    occ,
                    "evidence_returned",
                    reviewer,
                    self.at(due_off + 1, 11),
                    before={"status": "evidence_submitted"},
                    after={"status": "returned"},
                    note="Contact list extract is missing the after-hours numbers.",
                )
            elif state == "submitted":
                self._evidence(
                    occ, owner, self.at(due_off - 1 if due_off > 0 else -1, 9), decision=EvidenceDecision.PENDING
                )
                occ.status = OccurrenceStatus.EVIDENCE_SUBMITTED
                occ.version = 3
            elif state == "waived":
                occ.status = OccurrenceStatus.WAIVED
                occ.closed_reason = (
                    "Feedback survey replaced by the wellbeing campaign record this cycle; waived by "
                    "HSE manager (illustrative exception)."
                )
                occ.closed_by_id = self.u["mgr1"].id
                occ.version = 2
                self.audit(
                    "obligation_occurrence",
                    occ,
                    "transition:waive",
                    "mgr1",
                    self.at(due_off + 3),
                    before={"status": "not_started"},
                    after={"status": "waived"},
                    note=occ.closed_reason,
                )
            elif state in ("in_progress", "in_progress_overdue"):
                occ.status = OccurrenceStatus.IN_PROGRESS
                occ.version = 2
            else:
                occ.status = OccurrenceStatus.NOT_STARTED
        self.db.flush()

    # ---- documents & reviews ---------------------------------------------------------------------------
    def _doc(
        self,
        key: str,
        title: str,
        dtype: DocumentType,
        dept: str,
        prog: str | None,
        owner: str,
        interval: int,
        next_review: int | None,
        status: DocumentStatus,
        created: int,
        classification: Classification = Classification.DEMO_INTERNAL,
    ) -> Document:
        prefix = {
            "policy": "POL",
            "procedure": "PRC",
            "guideline": "GDL",
            "checklist": "CHK",
            "form": "FRM",
            "training_reference": "TRN",
        }[dtype.value]
        doc = self.add(
            Document(
                code=self.code(prefix),
                title=title,
                doc_type=dtype,
                program_id=self.p[prog].id if prog else None,
                department_id=self.d[dept].id,
                owner_id=self.u[owner].id,
                classification=classification,
                review_interval_months=interval,
                next_review_date=self.day(next_review) if next_review is not None else None,
                status=status,
                requires_manager_signoff=True,
                created_by_id=self.u[owner].id,
            ),
            created=self.at(created),
        )
        self.doc[key] = doc
        self.db.flush()
        self.audit("document", doc, "create", owner, self.at(created), after={"title": title})
        return doc

    def _rev(
        self,
        key: str,
        doc: Document,
        number: int,
        body: str,
        summary: str,
        status: RevisionStatus,
        editor: str,
        created: int,
        *,
        published: int | None = None,
        publisher: str | None = None,
        superseded: int | None = None,
        supersedes: str | None = None,
        change: str | None = None,
        submitted: int | None = None,
    ) -> DocumentRevision:
        rev = self.add(
            DocumentRevision(
                document_id=doc.id,
                revision_number=number,
                version_label=f"{number}.0",
                body_markdown=body,
                change_summary=summary,
                content_hash=content_hash(body, summary),
                status=status,
                editor_id=self.u[editor].id,
                submitted_at=self.at(submitted)
                if submitted is not None
                else (self.at(published - 6) if published is not None else None),
                approved_at=self.at(published - 1) if published is not None else None,
                published_at=self.at(published) if published is not None else None,
                published_by_id=self.u[publisher].id if publisher else None,
                effective_date=self.day(published) if published is not None else None,
                superseded_at=self.at(superseded) if superseded is not None else None,
                supersedes_id=self.rev[supersedes].id if supersedes else None,
                change_request_id=self.chg[change].id if change else None,
                version=3 if published is not None else 1,
            ),
            created=self.at(created),
        )
        self.rev[key] = rev
        self.db.flush()
        if published is not None:
            self.audit(
                "document_revision",
                rev,
                "publication",
                publisher,
                self.at(published),
                after={"status": "effective", "version": rev.version_label},
            )
            self.audit(
                "document",
                doc,
                "publication",
                publisher,
                self.at(published),
                note=f"Revision {rev.version_label} effective",
            )
        if superseded is not None:
            self.audit(
                "document_revision", rev, "superseded", publisher, self.at(superseded), after={"status": "superseded"}
            )
        return rev

    def _review(
        self,
        key: str,
        *,
        rev_key: str | None = None,
        cv_key: str | None = None,
        title: str,
        author: str,
        requester: str,
        dept: str,
        created: int,
        due: int,
        status: ReviewStatus,
        required: list[str],
        final: str | None,
        consulted: list[str] | None = None,
        decisions: list[tuple[str, ReviewDecisionType, str, int]] | None = None,
        round_number: int = 1,
        content: str | None = None,
        cancel_reason: str | None = None,
    ) -> ReviewRequest:
        target_hash = content or (self.rev[rev_key].content_hash if rev_key else self.cv[cv_key].content_hash)  # type: ignore[index]
        rr = self.add(
            ReviewRequest(
                code=self.code("REV"),
                target_type=ReviewTargetType.DOCUMENT_REVISION if rev_key else ReviewTargetType.CHANGE_VERSION,
                document_revision_id=self.rev[rev_key].id if rev_key else None,
                change_version_id=self.cv[cv_key].id if cv_key else None,
                target_content_hash=target_hash,
                round_number=round_number,
                title=title,
                requester_id=self.u[requester].id,
                author_id=self.u[author].id,
                department_id=self.d[dept].id,
                due_date=self.day(due),
                status=status,
                message="Please review the attached revision (fictional demo).",
                cancel_reason=cancel_reason,
                completed_at=self.at(max(d[3] for d in decisions))
                if decisions and status in (ReviewStatus.APPROVED, ReviewStatus.CHANGES_REQUESTED)
                else (self.at(created + 1) if cancel_reason else None),
                version=1 + len(decisions or []),
            ),
            created=self.at(created),
        )
        self.rr[key] = rr
        self.db.flush()
        assignments: dict[str, ReviewAssignment] = {}
        for r in required:
            assignments[r] = self.add(
                ReviewAssignment(review_id=rr.id, reviewer_id=self.u[r].id, kind=AssignmentKind.REQUIRED)
            )
        for r in consulted or []:
            assignments[r] = self.add(
                ReviewAssignment(review_id=rr.id, reviewer_id=self.u[r].id, kind=AssignmentKind.CONSULTED)
            )
        if final:
            assignments[final] = self.add(
                ReviewAssignment(review_id=rr.id, reviewer_id=self.u[final].id, kind=AssignmentKind.FINAL_APPROVER)
            )
        self.db.flush()
        self.audit(
            "review_request", rr, "review_requested", requester, self.at(created), after={"round_number": round_number}
        )
        for reviewer, decision, comment, when in decisions or []:
            self.add(
                ReviewDecision(
                    review_id=rr.id,
                    assignment_id=assignments[reviewer].id,
                    reviewer_id=self.u[reviewer].id,
                    decision=decision,
                    comment=comment,
                    content_hash=target_hash,
                    decided_at=self.at(when),
                ),
                created=self.at(when),
            )
            self.audit(
                "review_request",
                rr,
                "approval" if decision == ReviewDecisionType.APPROVE else "changes_requested",
                reviewer,
                self.at(when),
                note=comment or None,
            )
        self.db.flush()
        return rr

    def documents(self) -> None:
        A = ReviewDecisionType.APPROVE
        RC = ReviewDecisionType.REQUEST_CHANGES
        # D1 governance policy: rev1 superseded, rev2 effective (historical)
        d1 = self._doc(
            "D1",
            "HSE Governance Policy",
            DocumentType.POLICY,
            "CHSE",
            "P5",
            "mgr1",
            24,
            20,
            DocumentStatus.EFFECTIVE,
            -800,
            Classification.PUBLIC,
        )
        self._rev(
            "D1r1",
            d1,
            1,
            C.GOVERNANCE_POLICY_V1,
            "Initial issue",
            RevisionStatus.SUPERSEDED,
            "mgr1",
            -800,
            published=-790,
            publisher="coord1",
            superseded=-710,
        )
        self._rev(
            "D1r2",
            d1,
            2,
            C.GOVERNANCE_POLICY_V2,
            "Adds independence principle and coordinator responsibilities",
            RevisionStatus.EFFECTIVE,
            "coord1",
            -730,
            published=-710,
            publisher="coord1",
            supersedes="D1r1",
        )
        self._review(
            "RV1",
            rev_key="D1r2",
            title=f"{d1.code} HSE Governance Policy - revision 2.0",
            author="coord1",
            requester="coord1",
            dept="CHSE",
            created=-716,
            due=-711,
            status=ReviewStatus.APPROVED,
            required=["rev1", "po1"],
            final="mgr1",
            decisions=[("rev1", A, "", -714), ("po1", A, "Clear.", -713), ("mgr1", A, "Approved.", -712)],
        )
        # D2 hazard briefing procedure: rev1, rev2 superseded, rev3 effective (historical)
        d2 = self._doc(
            "D2",
            "Pre-Task Hazard Briefing Procedure",
            DocumentType.PROCEDURE,
            "FOPS",
            "P1",
            "po1",
            12,
            150,
            DocumentStatus.EFFECTIVE,
            -600,
        )
        self._rev(
            "D2r1",
            d2,
            1,
            C.HAZARD_BRIEFING_V1,
            "Initial issue",
            RevisionStatus.SUPERSEDED,
            "po1",
            -600,
            published=-590,
            publisher="coord1",
            superseded=-400,
        )
        self._rev(
            "D2r2",
            d2,
            2,
            C.HAZARD_BRIEFING_V2,
            "Introduce briefing form and monthly sampling",
            RevisionStatus.SUPERSEDED,
            "po1",
            -420,
            published=-400,
            publisher="coord1",
            superseded=-215,
            supersedes="D2r1",
        )
        self._rev(
            "D2r3",
            d2,
            3,
            C.HAZARD_BRIEFING_V3,
            "Add contact confirmation step and late-record reporting",
            RevisionStatus.EFFECTIVE,
            "po1",
            -230,
            published=-215,
            publisher="coord1",
            supersedes="D2r2",
        )
        self._review(
            "RV2",
            rev_key="D2r3",
            title=f"{d2.code} Pre-Task Hazard Briefing Procedure - revision 3.0",
            author="po1",
            requester="po1",
            dept="FOPS",
            created=-222,
            due=-216,
            status=ReviewStatus.APPROVED,
            required=["rev1"],
            final="mgr2",
            consulted=["coord1"],
            decisions=[("rev1", A, "Works for crews.", -219), ("mgr2", A, "Approved for publication.", -217)],
        )
        # D3 drill procedure: rev1 effective, rev2 in review (pending, partially decided)
        d3 = self._doc(
            "D3",
            "Emergency Drill Coordination Procedure",
            DocumentType.PROCEDURE,
            "CHSE",
            "P4",
            "po1",
            12,
            45,
            DocumentStatus.EFFECTIVE,
            -330,
        )
        self._rev(
            "D3r1",
            d3,
            1,
            C.DRILL_PROCEDURE_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po1",
            -330,
            published=-320,
            publisher="coord1",
        )
        self._rev(
            "D3r2",
            d3,
            2,
            C.DRILL_PROCEDURE_V2,
            "Rotate drill scenarios; log debrief actions in SafetyPulse",
            RevisionStatus.IN_REVIEW,
            "po1",
            -8,
            submitted=-4,
            supersedes="D3r1",
        )
        self._review(
            "RV3",
            rev_key="D3r2",
            title=f"{d3.code} Emergency Drill Coordination Procedure - revision 2.0",
            author="po1",
            requester="po1",
            dept="CHSE",
            created=-4,
            due=6,
            status=ReviewStatus.IN_REVIEW,
            required=["rev1", "coord2"],
            final="mgr1",
            decisions=[("coord2", A, "Fine from coordination side.", -2)],
        )
        # D4 waste guideline: rev1 effective, rev2 in review (overdue, no decisions)
        d4 = self._doc(
            "D4",
            "Waste Segregation Guideline",
            DocumentType.GUIDELINE,
            "ENV",
            "P2",
            "po2",
            12,
            100,
            DocumentStatus.EFFECTIVE,
            -400,
            Classification.PUBLIC,
        )
        self._rev(
            "D4r1",
            d4,
            1,
            C.WASTE_GUIDELINE_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po2",
            -400,
            published=-390,
            publisher="coord2",
        )
        self._rev(
            "D4r2",
            d4,
            2,
            C.WASTE_GUIDELINE_V2,
            "Add yellow bin trial and photo evidence",
            RevisionStatus.IN_REVIEW,
            "po2",
            -16,
            submitted=-12,
            supersedes="D4r1",
        )
        self._review(
            "RV4",
            rev_key="D4r2",
            title=f"{d4.code} Waste Segregation Guideline - revision 2.0",
            author="po2",
            requester="po2",
            dept="ENV",
            created=-12,
            due=-2,
            status=ReviewStatus.REQUESTED,
            required=["rev2"],
            final="mgr1",
        )
        # D5 board checklist: rev1 effective, rev2 changes requested
        d5 = self._doc(
            "D5",
            "Site Hazard Communication Board Checklist",
            DocumentType.CHECKLIST,
            "FOPS",
            "P1",
            "po1",
            12,
            200,
            DocumentStatus.EFFECTIVE,
            -250,
        )
        self._rev(
            "D5r1",
            d5,
            1,
            C.BOARD_CHECKLIST_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po1",
            -250,
            published=-240,
            publisher="coord1",
        )
        self._rev(
            "D5r2",
            d5,
            2,
            C.BOARD_CHECKLIST_V2,
            "Add QR code link to briefing form",
            RevisionStatus.CHANGES_REQUESTED,
            "po1",
            -14,
            submitted=-10,
            supersedes="D5r1",
        )
        self._review(
            "RV5",
            rev_key="D5r2",
            title=f"{d5.code} Site Hazard Communication Board Checklist - revision 2.0",
            author="po1",
            requester="po1",
            dept="FOPS",
            created=-10,
            due=-1,
            status=ReviewStatus.CHANGES_REQUESTED,
            required=["rev1"],
            final="mgr2",
            decisions=[("rev1", RC, "QR codes are not usable at all demo sites; add a paper fallback.", -7)],
        )
        # D6 orientation reference (CHG-004 requires a revision)
        d6 = self._doc(
            "D6",
            "Contractor Orientation Training Reference",
            DocumentType.TRAINING_REFERENCE,
            "LND",
            "P3",
            "po2",
            12,
            180,
            DocumentStatus.EFFECTIVE,
            -360,
        )
        self._rev(
            "D6r1",
            d6,
            1,
            C.ORIENTATION_REF_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po2",
            -360,
            published=-350,
            publisher="coord1",
        )
        # D7 document control procedure (journey 2 target)
        d7 = self._doc(
            "D7",
            "Document Control Procedure",
            DocumentType.PROCEDURE,
            "CHSE",
            "P5",
            "po1",
            12,
            60,
            DocumentStatus.EFFECTIVE,
            -300,
        )
        self._rev(
            "D7r1",
            d7,
            1,
            C.DOC_CONTROL_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po1",
            -300,
            published=-290,
            publisher="coord1",
        )
        # D8 minutes template: rev1 superseded, rev2 effective (linked to CHG-006)
        d8 = self._doc(
            "D8",
            "Committee Minutes Template",
            DocumentType.FORM,
            "CHSE",
            "P5",
            "coord1",
            24,
            600,
            DocumentStatus.EFFECTIVE,
            -500,
        )
        self._rev(
            "D8r1",
            d8,
            1,
            C.MINUTES_TEMPLATE_V1,
            "Initial issue",
            RevisionStatus.SUPERSEDED,
            "coord1",
            -500,
            published=-495,
            publisher="coord2",
            superseded=-130,
        )
        # D9 environmental policy (review overdue)
        d9 = self._doc(
            "D9",
            "Environmental Stewardship Policy",
            DocumentType.POLICY,
            "ENV",
            "P2",
            "po2",
            24,
            -5,
            DocumentStatus.EFFECTIVE,
            -735,
            Classification.PUBLIC,
        )
        self._rev(
            "D9r1",
            d9,
            1,
            C.ENV_POLICY_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po2",
            -735,
            published=-735 + 5,
            publisher="coord2",
        )
        d10 = self._doc(
            "D10",
            "Ergonomic Awareness Guideline",
            DocumentType.GUIDELINE,
            "LND",
            "P6",
            "po2",
            12,
            12,
            DocumentStatus.EFFECTIVE,
            -360,
        )
        self._rev(
            "D10r1",
            d10,
            1,
            C.ERGONOMIC_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po2",
            -360,
            published=-353,
            publisher="coord1",
        )
        d11 = self._doc(
            "D11",
            "Spill Response Kit Procedure",
            DocumentType.PROCEDURE,
            "ENV",
            "P2",
            "po2",
            12,
            250,
            DocumentStatus.EFFECTIVE,
            -200,
        )
        self._rev(
            "D11r1",
            d11,
            1,
            C.SPILL_KIT_V1,
            "Initial issue",
            RevisionStatus.EFFECTIVE,
            "po2",
            -200,
            published=-115,
            publisher="coord2",
        )
        d12 = self._doc(
            "D12",
            "Field Supervision Daily Checklist",
            DocumentType.CHECKLIST,
            "FOPS",
            "P7",
            "po1",
            12,
            None,
            DocumentStatus.DRAFT,
            -5,
        )
        self._rev("D12r1", d12, 1, C.SUPERVISION_CHECKLIST_V1, "Initial draft", RevisionStatus.DRAFT, "po1", -5)
        self.db.flush()

    # ---- change management -----------------------------------------------------------------------------
    def _change(
        self,
        key: str,
        title: str,
        dept: str,
        proposer: str,
        owner: str,
        status: ChangeStatus,
        created: int,
        content: dict[str, str],
        docs: list[tuple[str, bool]],
        programs: list[str],
        frozen: int | None,
        **extra: Any,
    ) -> ChangeRequest:
        chg = self.add(
            ChangeRequest(
                code=self.code("CHG"),
                title=title,
                proposer_id=self.u[proposer].id,
                owner_id=self.u[owner].id,
                department_id=self.d[dept].id,
                target_date=self.day(created + 90),
                status=status,
                **extra,
            ),
            created=self.at(created),
        )
        self.chg[key] = chg
        self.db.flush()
        cv = self.add(
            ChangeVersion(
                change_id=chg.id, version_number=1, content_hash="", created_by_id=self.u[proposer].id, **content
            ),
            created=self.at(created),
        )
        self.db.flush()
        for dkey, requires in docs:
            self.add(
                ChangeAffectedDocument(
                    change_version_id=cv.id, document_id=self.doc[dkey].id, requires_revision=requires
                )
            )
        for pkey in programs:
            self.add(ChangeAffectedProgram(change_version_id=cv.id, program_id=self.p[pkey].id))
        self.add(ChangeAffectedDepartment(change_version_id=cv.id, department_id=self.d[dept].id))
        self.db.flush()
        cv.content_hash = version_hash(
            cv, [str(self.doc[k].id) for k, _ in docs], [str(self.p[k].id) for k in programs], [str(self.d[dept].id)]
        )
        self.db.flush()
        if frozen is not None:
            cv.frozen_at = self.at(frozen)
            self.db.flush()
        self.cv[key] = cv
        self.audit("change_request", chg, "create", proposer, self.at(created), after={"status": "draft"})
        return chg

    @staticmethod
    def _content(reason: str, current: str, proposed: str, *, full: bool = True) -> dict[str, str]:
        base = {"reason": reason, "current_state": current, "proposed_state": proposed}
        if full:
            base.update(
                {
                    "impact_people": "Crews and supervisors in the affected demo unit need a short briefing.",
                    "impact_processes": "One existing step is replaced; no new approvals are introduced.",
                    "impact_documentation": "Linked controlled document requires a revision through normal review.",
                    "impact_training": "10-minute toolbox talk; no formal course required.",
                    "impact_safety_environment": "Expected to reduce missed steps; no new hazards identified (illustrative).",
                    "risk_summary": "Low. Main concern is adoption at sites with poor connectivity.",
                    "implementation_plan": "Pilot with one crew, then roll out to all demo crews over four weeks.",
                    "communication_training_needs": "Announce at the monthly committee; brief supervisors.",
                    "rollback_plan": "Revert to the previous paper process if adoption is below 70% after four weeks.",
                    "effectiveness_review_plan": "Compare the late-record rate for 90 days before and after rollout.",
                    "success_criteria": "Late records reduced below 8% of briefings over a comparable 90-day window.",
                }
            )
        return base

    def changes(self) -> None:
        A = ReviewDecisionType.APPROVE
        # CHG-002 submitted, ready for impact assessment (journey 4)
        self._change(
            "C1",
            "Introduce digital pre-task hazard briefing checklist",
            "FOPS",
            "po1",
            "po1",
            ChangeStatus.SUBMITTED,
            -3,
            self._content(
                "Paper briefing records arrive late and are hard to sample.",
                "Crews complete a paper briefing form filed weekly.",
                "Crews complete a short digital checklist at the start of each shift.",
            ),
            [("D2", True)],
            ["P1"],
            None,
        )
        self.audit(
            "change_request",
            self.chg["C1"],
            "transition:submit",
            "po1",
            self.at(-2),
            before={"status": "draft"},
            after={"status": "submitted"},
        )
        # CHG-003 stakeholder review pending
        c2 = self._change(
            "C2",
            "Consolidate emergency contact verification evidence",
            "CHSE",
            "po1",
            "po1",
            ChangeStatus.STAKEHOLDER_REVIEW,
            -20,
            self._content(
                "Monthly verification evidence is spread across three records.",
                "Three separate contact lists are verified monthly.",
                "One consolidated contact list is verified monthly.",
            ),
            [("D3", False)],
            ["P4"],
            -6,
        )
        self._review(
            "RV6",
            cv_key="C2",
            title=f"{c2.code} {c2.title} - proposal v1",
            author="po1",
            requester="coord1",
            dept="CHSE",
            created=-6,
            due=4,
            status=ReviewStatus.REQUESTED,
            required=["rev1"],
            final="mgr1",
        )
        # CHG-004 approved, awaiting implementation (affects D6)
        c3 = self._change(
            "C3",
            "Update contractor orientation for revised site access sequence",
            "LND",
            "po2",
            "po2",
            ChangeStatus.APPROVED,
            -40,
            self._content(
                "The demo site access sequence changed; orientation content is outdated.",
                "Orientation describes the old gatehouse sequence.",
                "Orientation describes the new sign-in kiosk sequence (fictional).",
            ),
            [("D6", True)],
            ["P3"],
            -25,
            approved_at=self.at(-18),
        )
        c3.approved_version_id = self.cv["C3"].id
        self._review(
            "RV7",
            cv_key="C3",
            title=f"{c3.code} {c3.title} - proposal v1",
            author="po2",
            requester="coord1",
            dept="LND",
            created=-25,
            due=-15,
            status=ReviewStatus.APPROVED,
            required=["rev2"],
            final="mgr1",
            decisions=[("rev2", A, "", -21), ("mgr1", A, "Approved. Revise TRN document via normal review.", -18)],
        )
        # CHG-005 effectiveness review; closure blocked by an incomplete required action
        c4 = self._change(
            "C4",
            "Relocate Yard B spill kit to the workshop entrance",
            "ENV",
            "po2",
            "coord2",
            ChangeStatus.EFFECTIVENESS_REVIEW,
            -110,
            self._content(
                "Program review found the Yard B kit hard to reach.",
                "Kit stored behind the workshop.",
                "Kit stored at the workshop entrance with signage.",
            ),
            [("D11", False)],
            ["P2"],
            -100,
            approved_at=self.at(-92),
            implementation_started_at=self.at(-90),
            effectiveness_due_date=self.day(10),
            effectiveness_result="Kit reached in under one minute in two fictional walk-through checks.",
            effectiveness_outcome=EffectivenessOutcome.EFFECTIVE,
            effectiveness_reviewed_by_id=self.u["coord2"].id,
            effectiveness_reviewed_at=self.at(-4),
        )
        c4.approved_version_id = self.cv["C4"].id
        self._review(
            "RV8",
            cv_key="C4",
            title=f"{c4.code} {c4.title} - proposal v1",
            author="po2",
            requester="coord2",
            dept="ENV",
            created=-100,
            due=-93,
            status=ReviewStatus.APPROVED,
            required=["rev2"],
            final="mgr1",
            decisions=[("rev2", A, "", -96), ("mgr1", A, "", -92)],
        )
        # CHG-006 closed (linked revision published)
        c5 = self._change(
            "C5",
            "Standardize committee minutes template",
            "CHSE",
            "coord1",
            "coord1",
            ChangeStatus.CLOSED,
            -170,
            self._content(
                "Minutes used inconsistent decision and action references.",
                "Free-form minutes.",
                "Template with decision and action reference fields.",
            ),
            [("D8", True)],
            ["P5"],
            -160,
            approved_at=self.at(-150),
            implementation_started_at=self.at(-148),
            effectiveness_due_date=self.day(-40),
            effectiveness_result="All three committees used the template for two consecutive meetings.",
            effectiveness_outcome=EffectivenessOutcome.EFFECTIVE,
            effectiveness_reviewed_by_id=self.u["coord2"].id,
            effectiveness_reviewed_at=self.at(-45),
            closed_by_id=self.u["mgr1"].id,
            closed_at=self.at(-40),
        )
        c5.approved_version_id = self.cv["C5"].id
        self._review(
            "RV9",
            cv_key="C5",
            title=f"{c5.code} {c5.title} - proposal v1",
            author="coord1",
            requester="coord1",
            dept="CHSE",
            created=-160,
            due=-152,
            status=ReviewStatus.APPROVED,
            required=["rev1", "po1"],
            final="mgr2",
            decisions=[("rev1", A, "", -157), ("po1", A, "", -156), ("mgr2", A, "", -150)],
        )
        d8 = self.doc["D8"]
        self._rev(
            "D8r2",
            d8,
            2,
            C.MINUTES_TEMPLATE_V2,
            "Standardize decision and action references (CHG-006)",
            RevisionStatus.EFFECTIVE,
            "coord1",
            -145,
            published=-130,
            publisher="coord2",
            supersedes="D8r1",
            change="C5",
        )
        self._review(
            "RV10",
            rev_key="D8r2",
            title=f"{d8.code} Committee Minutes Template - revision 2.0",
            author="coord1",
            requester="coord1",
            dept="CHSE",
            created=-138,
            due=-131,
            status=ReviewStatus.APPROVED,
            required=["po1"],
            final="mgr1",
            decisions=[("po1", A, "", -135), ("mgr1", A, "", -132)],
        )
        # CHG-007 rejected
        c6 = self._change(
            "C6",
            "Remove quarterly toolbox talk rotation plan",
            "FOPS",
            "po1",
            "po1",
            ChangeStatus.REJECTED,
            -60,
            self._content(
                "Rotation plan seen as administrative overhead.",
                "Quarterly rotation plan prepared.",
                "No formal rotation plan.",
            ),
            [],
            ["P1"],
            -50,
            decision_reason="Rejected: the rotation plan is the only evidence that topics are refreshed. "
            "Revise to simplify the plan instead.",
        )
        self._review(
            "RV11",
            cv_key="C6",
            title=f"{c6.code} {c6.title} - proposal v1",
            author="po1",
            requester="coord1",
            dept="FOPS",
            created=-50,
            due=-40,
            status=ReviewStatus.CANCELED,
            required=["rev1"],
            final="mgr2",
            cancel_reason="Change rejected by HSE manager.",
        )
        for key, events in {
            "C2": [
                ("transition:submit", "po1", -18),
                ("transition:begin_assessment", "coord1", -15),
                ("transition:send_for_review", "coord1", -6),
            ],
            "C3": [
                ("transition:submit", "po2", -38),
                ("transition:send_for_review", "coord1", -25),
                ("approval", "mgr1", -18),
            ],
            "C4": [
                ("transition:send_for_review", "coord2", -100),
                ("approval", "mgr1", -92),
                ("transition:start_implementation", "coord2", -90),
                ("transition:begin_effectiveness_review", "coord2", -20),
                ("transition:record_effectiveness", "coord2", -4),
            ],
            "C5": [
                ("approval", "mgr2", -150),
                ("transition:start_implementation", "coord1", -148),
                ("transition:record_effectiveness", "coord2", -45),
                ("transition:close", "mgr1", -40),
            ],
            "C6": [("transition:send_for_review", "coord1", -50), ("transition:reject", "mgr2", -45)],
        }.items():
            for action, actor, when in events:
                self.audit("change_request", self.chg[key], action, actor, self.at(when))
        self.db.flush()

    # ---- committees & meetings -------------------------------------------------------------------------
    def committees(self) -> None:
        spec = [
            (
                "C1",
                "Corporate HSE Committee",
                "CHSE",
                "mgr1",
                "coord1",
                MeetingFrequency.QUARTERLY,
                ["mgr2", "po1", "po2", "rev1"],
                ["P4", "P5"],
                "Oversees HSE program performance, document control and cross-unit changes (fictional).",
            ),
            (
                "C2",
                "Field Operations Safety Committee",
                "FOPS",
                "mgr2",
                "coord1",
                MeetingFrequency.MONTHLY,
                ["po1", "rev1"],
                ["P1", "P7"],
                "Reviews field hazard awareness and supervision topics (fictional).",
            ),
            (
                "C3",
                "Environmental & Wellbeing Committee",
                "ENV",
                "po2",
                "coord2",
                MeetingFrequency.BIMONTHLY,
                ["rev2", "mgr1"],
                ["P2", "P6"],
                "Coordinates environmental and wellbeing awareness programs (fictional).",
            ),
        ]
        self.com: dict[str, Committee] = {}
        for key, name, dept, chair, coord, freq, members, programs, purpose in spec:
            com = self.add(
                Committee(
                    code=self.code("COM", 2),
                    name=name,
                    purpose=purpose,
                    department_id=self.d[dept].id,
                    chair_id=self.u[chair].id,
                    coordinator_id=self.u[coord].id,
                    meeting_frequency=freq,
                ),
                created=self.at(-700),
            )
            self.db.flush()
            for uid, role in [(chair, "chair"), (coord, "coordinator"), *[(m, "member") for m in members]]:
                self.add(CommitteeMember(committee_id=com.id, user_id=self.u[uid].id, member_role=role))
            for pkey in programs:
                self.add(CommitteeProgram(committee_id=com.id, program_id=self.p[pkey].id))
            self.com[key] = com
        self.db.flush()

        def meeting(key: str, ckey: str, title: str, offset: int, status: MeetingStatus, **kw: Any) -> Meeting:
            com = self.com[ckey]
            start = (
                self.at(offset, 13)
                if offset <= 0
                else datetime.combine(self.day(offset), time(13), tzinfo=self.tz).astimezone(UTC)
            )
            m = self.add(
                Meeting(
                    code=self.code("MTG"),
                    committee_id=com.id,
                    department_id=com.department_id,
                    title=title,
                    scheduled_start=start,
                    scheduled_end=start + timedelta(hours=1, minutes=30),
                    location="Head office boardroom (fictional)",
                    status=status,
                    created_by_id=com.coordinator_id,
                    **kw,
                ),
                created=self.at(min(offset, 0) - 21),
            )
            self.mtg[key] = m
            self.db.flush()
            members = [cm for cm in self.db.query(CommitteeMember).filter(CommitteeMember.committee_id == com.id)]
            for i, cm in enumerate(members):
                if status == MeetingStatus.PLANNED:
                    att = AttendeeStatus.INVITED
                else:
                    att = AttendeeStatus.APOLOGIES if i == len(members) - 1 else AttendeeStatus.PRESENT
                self.add(MeetingAttendee(meeting_id=m.id, user_id=cm.user_id, status=att))
            return m

        def agenda(m: Meeting, items: list[tuple[str, str | None, str]]) -> list[AgendaItem]:
            rows = []
            for i, (title, owner, outcome) in enumerate(items, start=1):
                rows.append(
                    self.add(
                        AgendaItem(
                            meeting_id=m.id,
                            sequence=i,
                            title=title,
                            owner_id=self.u[owner].id if owner else None,
                            description="Discussion item (fictional).",
                            outcome=outcome,
                        )
                    )
                )
            self.db.flush()
            return rows

        def decision(
            key: str, m: Meeting, item: AgendaItem | None, text: str, prog: str | None, by: str
        ) -> MeetingDecision:
            dec = self.add(
                MeetingDecision(
                    code=self.code("DEC"),
                    meeting_id=m.id,
                    agenda_item_id=item.id if item else None,
                    decision_text=text,
                    program_id=self.p[prog].id if prog else None,
                    department_id=self.p[prog].department_id if prog else m.department_id,
                    recorded_by_id=self.u[by].id,
                ),
                created=m.scheduled_start + timedelta(hours=1),
            )
            self.dec[key] = dec
            return dec

        m1 = meeting(
            "M1",
            "C1",
            "Corporate HSE Committee - quarterly meeting",
            -60,
            MeetingStatus.FINALIZED,
            held_at=self.at(-60, 15),
            reviewed_by_id=self.u["mgr1"].id,
            reviewed_at=self.at(-55),
            finalized_by_id=self.u["mgr1"].id,
            finalized_at=self.at(-54),
            version=6,
        )
        a1 = agenda(
            m1,
            [
                ("Program performance dashboard", "coord1", "Two overdue obligations discussed."),
                ("Procedure review backlog", "po1", "Drill procedure revision prioritized."),
            ],
        )
        self.add(
            MinutesRevision(
                meeting_id=m1.id,
                revision_number=1,
                body_markdown=C.MINUTES_M1,
                author_id=self.u["coord1"].id,
                status=MinutesStatus.FINALIZED,
                finalized_at=self.at(-54),
            ),
            created=self.at(-58),
        )
        decision("DEC1", m1, a1[0], "Program owners present recovery plans for overdue obligations.", "P4", "coord1")
        decision("DEC2", m1, a1[1], "Prioritize the emergency drill procedure revision.", "P4", "coord1")
        decision("DEC2b", m1, a1[0], "Coordinators to sample evidence quality across all programs.", "P5", "coord1")

        m2 = meeting(
            "M2",
            "C2",
            "Field Operations Safety Committee - monthly meeting",
            -35,
            MeetingStatus.FINALIZED,
            held_at=self.at(-35, 15),
            reviewed_by_id=self.u["mgr2"].id,
            reviewed_at=self.at(-25),
            finalized_by_id=self.u["mgr2"].id,
            finalized_at=self.at(-25),
            version=9,
        )
        a2 = agenda(
            m2,
            [
                ("Hazard briefing records", "po1", "Late records discussed; digital pilot agreed."),
                ("Communication boards", "coord1", "Refresh agreed."),
            ],
        )
        self.add(
            MinutesRevision(
                meeting_id=m2.id,
                revision_number=1,
                body_markdown=C.MINUTES_M2_V1,
                author_id=self.u["coord1"].id,
                status=MinutesStatus.SUPERSEDED,
                finalized_at=self.at(-31),
            ),
            created=self.at(-34),
        )
        self.add(
            MinutesRevision(
                meeting_id=m2.id,
                revision_number=2,
                body_markdown=C.MINUTES_M2_V2,
                author_id=self.u["coord1"].id,
                status=MinutesStatus.FINALIZED,
                amendment_reason="Board refresh decision was omitted from the finalized minutes.",
                finalized_at=self.at(-25),
            ),
            created=self.at(-28),
        )
        decision("DEC3", m2, a2[0], "Pilot a digital briefing checklist with one demo crew.", "P1", "coord1")
        decision("DEC4", m2, a2[1], "Refresh communication boards at all demo sites.", "P1", "coord1")

        m3 = meeting(
            "M3",
            "C3",
            "Environmental & Wellbeing Committee meeting",
            -12,
            MeetingStatus.MINUTES_DRAFT,
            held_at=self.at(-12, 15),
            version=4,
        )
        a3 = agenda(
            m3,
            [
                ("Waste segregation results", "po2", "Accuracy improving; yellow bin trial proposed."),
                ("Wellbeing campaign", "po2", "Sessions delivered as planned."),
            ],
        )
        self.add(
            MinutesRevision(
                meeting_id=m3.id,
                revision_number=1,
                body_markdown=C.MINUTES_M3,
                author_id=self.u["coord2"].id,
                status=MinutesStatus.DRAFT,
            ),
            created=self.at(-10),
        )
        decision("DEC5", m3, a3[0], "Trial a yellow bin at one demo site and report accuracy.", "P2", "coord2")

        m4 = meeting(
            "M4",
            "C2",
            "Field Operations Safety Committee - monthly meeting",
            -2,
            MeetingStatus.HELD,
            held_at=self.at(-2, 15),
            version=3,
        )
        agenda(
            m4, [("Supervision standards program proposal", "po1", ""), ("Briefing checklist pilot update", "po1", "")]
        )
        meeting("M5", "C1", "Corporate HSE Committee - quarterly meeting", 20, MeetingStatus.PLANNED)
        m6 = meeting("M6", "C3", "Environmental & Wellbeing Committee meeting", 45, MeetingStatus.PLANNED)
        agenda(self.mtg["M5"], [("Quarterly dashboard review", "coord1", ""), ("Change pipeline", "mgr1", "")])
        agenda(m6, [("Yellow bin trial results", "po2", "")])
        self.db.flush()
        for key, m in self.mtg.items():
            self.audit("meeting", m, "create", None, m.created_at)
            if m.status == MeetingStatus.FINALIZED:
                self.audit("meeting", m, "transition:finalize", "mgr1" if key == "M1" else "mgr2", m.finalized_at)  # type: ignore[arg-type]
        self.audit(
            "meeting",
            m2,
            "minutes_amendment",
            "coord1",
            self.at(-28),
            note="Board refresh decision was omitted from the finalized minutes.",
        )

    # ---- improvements ---------------------------------------------------------------------------------------
    def improvements(self) -> None:
        spec = [
            (
                "I1",
                "Reduce late hazard briefing records",
                "P1",
                "FOPS",
                "po1",
                "Late briefing records",
                "Briefing records received more than 2 days after the shift / all briefing records, same 90-day window.",
                "18",
                "% of briefings",
                (-270, -181),
                "8",
                ImprovementStatus.COMPLETED,
                -280,
                [
                    ("12.5", (-180, -91), "Monthly sampling extracts (fictional)."),
                    ("7.0", (-90, -1), "Monthly sampling extracts (fictional)."),
                ],
                dict(
                    approved_by_id="mgr1",
                    approved_at=-265,
                    completed_by_id="mgr2",
                    completed_at=-1,
                    lessons_learned="The digital pilot helped, but board refreshes ran in parallel, so the change cannot "
                    "be attributed to one intervention.",
                ),
            ),
            (
                "I2",
                "Increase evidence submitted before due date",
                "P5",
                "CHSE",
                "po1",
                "Evidence submitted on time",
                "Occurrences with evidence submitted by the due date / occurrences due, same 90-day window.",
                "61",
                "% of occurrences",
                (-200, -111),
                "85",
                ImprovementStatus.EFFECTIVENESS_REVIEW,
                -210,
                [("78", (-110, -21), "SafetyPulse obligation export (fictional).")],
                dict(approved_by_id="mgr1", approved_at=-205),
            ),
            (
                "I3",
                "Cut contractor orientation rescheduling",
                "P3",
                "LND",
                "po2",
                "Orientation reschedules",
                "Orientation sessions rescheduled per 30-day window.",
                "9",
                "reschedules per month",
                (-150, -121),
                "4",
                ImprovementStatus.IMPLEMENTING,
                -160,
                [("6", (-30, -1), "L&D booking log extract (fictional).")],
                dict(approved_by_id="mgr1", approved_at=-140),
            ),
            (
                "I4",
                "Improve waste segregation accuracy",
                "P2",
                "ENV",
                "po2",
                "Correctly segregated loads",
                "Loads passing visual inspection / loads inspected, same 90-day window.",
                "82",
                "% of loads",
                (-120, -31),
                "92",
                ImprovementStatus.APPROVED,
                -25,
                [],
                dict(approved_by_id="mgr1", approved_at=-20),
            ),
            (
                "I5",
                "Reduce repeat minor events at Yard B",
                "P2",
                "ENV",
                "po2",
                "Repeat minor events",
                "Minor events logged in an external system with the same category, per quarter.",
                "5",
                "events per quarter",
                (-180, -91),
                "2",
                ImprovementStatus.PROPOSED,
                -6,
                [],
                dict(external_reference="Site event log ref SEL-0142 (fictional)"),
            ),
        ]
        for (
            key,
            title,
            prog,
            dept,
            owner,
            metric,
            definition,
            base,
            unit,
            period,
            target,
            status,
            created,
            ms,
            extra,
        ) in spec:
            kw: dict[str, Any] = {}
            for k, v in cast(dict[str, Any], extra).items():
                if k.endswith("_by_id"):
                    kw[k] = self.u[v].id
                elif k.endswith("_at"):
                    kw[k] = self.at(v)
                else:
                    kw[k] = v
            imp = self.add(
                Improvement(
                    code=self.code("IMP"),
                    title=title,
                    problem_statement=f"{metric} above the level the program owner considers acceptable (fictional baseline).",
                    program_id=self.p[prog].id,
                    department_id=self.d[dept].id,
                    owner_id=self.u[owner].id,
                    metric_name=metric,
                    metric_definition=definition,
                    baseline_value=Decimal(base),
                    unit=unit,
                    baseline_period_start=self.day(period[0]),
                    baseline_period_end=self.day(period[1]),
                    target_value=Decimal(target),
                    target_unit=unit,
                    intervention="See linked actions and change requests for the intervention steps (fictional).",
                    start_date=self.day(created + 10)
                    if status not in (ImprovementStatus.PROPOSED, ImprovementStatus.APPROVED)
                    else None,
                    target_review_date=self.day(max(created + 200, 15)),
                    status=status,
                    created_by_id=self.u[owner].id,
                    **kw,
                ),
                created=self.at(created),
            )
            self.imp[key] = imp
            self.db.flush()
            for value, (s, e), evidence in ms:
                self.add(
                    ImprovementMeasurement(
                        improvement_id=imp.id,
                        value=Decimal(value),
                        unit=unit,
                        period_start=self.day(s),
                        period_end=self.day(e),
                        evidence=evidence,
                        assessment="Same metric definition and window length as the baseline.",
                        recorded_by_id=self.u[owner].id,
                    ),
                    created=self.at(min(e + 1, 0)),
                )
            self.audit("improvement", imp, "create", owner, self.at(created), after={"status": "proposed"})
        self.db.flush()

    # ---- actions ------------------------------------------------------------------------------------------
    def _action(
        self,
        title: str,
        source: ActionSource,
        source_obj: Any,
        assignee: str,
        status: ActionStatus,
        due: int,
        created: int,
        *,
        prio: Priority = Priority.MEDIUM,
        verifier: str | None = None,
        verified_by: str | None = None,
        required: bool = True,
        criteria: str | None = None,
        program: Program | None = None,
        dept: uuid.UUID | None = None,
        cancel: str | None = None,
        category: str | None = None,
        creator: str = "coord1",
        attempts: list[Attempt] | None = None,
    ) -> Action:
        prog_id = program.id if program else getattr(source_obj, "program_id", None)
        dept_id = dept or getattr(source_obj, "department_id", None) or (program.department_id if program else None)
        if dept_id is None and prog_id is not None:
            dept_id = next(p.department_id for p in self.p.values() if p.id == prog_id)
        a = Action(
            code=self.code("ACT"),
            title=title,
            description=f"{title} (fictional demo action).",
            source_type=source,
            program_id=prog_id,
            department_id=dept_id,
            assignee_id=self.u[assignee].id,
            verifier_id=self.u[verifier].id if verifier else None,
            created_by_id=self.u[creator].id,
            priority=prio,
            due_date=self.day(due),
            completion_criteria=criteria or "Evidence of completion recorded and checked by an independent verifier.",
            category=category,
            status=status,
            is_required=required,
        )
        setattr(a, ACTION_SOURCE_COLUMNS[source], source_obj.id)
        created_at = self.at(created)
        events: list[tuple[str, str | None, str, str, int]] = [("created", None, "open", creator, created)]
        if status in (ActionStatus.IN_PROGRESS, ActionStatus.SUBMITTED, ActionStatus.VERIFIED):
            events.append(("start", "open", "in_progress", assignee, created + 1))
        if attempts is None:
            attempts = []
            if status in (ActionStatus.SUBMITTED, ActionStatus.VERIFIED):
                sub = max(min(due - 1, -1) if status == ActionStatus.VERIFIED else -1, created + 1)
                reviewer = (verified_by or verifier or "coord1") if status == ActionStatus.VERIFIED else None
                number = zlib.crc32(title.encode()) % 3000 + 6000
                attempts.append(
                    Attempt(
                        sub,
                        "Completed as described in the action.",
                        f"DMS-{number} (fictional)",
                        reviewer,
                        min(sub + 2, 0) if reviewer else None,
                    )
                )
        for t in attempts:
            a.submitted_at = self.at(t.submitted)
            a.submitted_by_id = self.u[assignee].id
            a.completion_summary = t.summary
            events.append(("submit", "in_progress", "submitted", assignee, t.submitted))
            if t.reviewer is None or t.reviewed is None:
                continue
            if t.returned:
                events.append(("reject", "submitted", "in_progress", t.reviewer, t.reviewed))
            else:
                a.verified_at = self.at(t.reviewed)
                a.verified_by_id = self.u[t.reviewer].id
                events.append(("verify", "submitted", "verified", t.reviewer, t.reviewed))
        if status == ActionStatus.CANCELED:
            a.cancel_reason = cancel
            a.canceled_by_id = self.u["mgr1"].id
            events.append(("cancel", "open", "canceled", "mgr1", created + 3))
        a.version = len(events)
        self.add(a, created=created_at)
        self.db.flush()
        for n, t in enumerate(attempts, start=1):
            decision = SubmissionDecision.RETURNED if t.returned else SubmissionDecision.VERIFIED
            self.add(
                ActionSubmission(
                    action_id=a.id,
                    attempt=n,
                    summary=t.summary,
                    evidence_reference=t.evidence,
                    submitted_by_id=self.u[assignee].id,
                    submitted_at=self.at(t.submitted),
                    decision=decision if t.reviewer else None,
                    reviewer_id=self.u[t.reviewer].id if t.reviewer else None,
                    reviewed_at=self.at(t.reviewed) if t.reviewed is not None else None,
                    decision_reason=t.returned,
                ),
                created=self.at(t.submitted),
            )
        notes = {("submit", t.submitted): t.summary for t in attempts}
        notes |= {("reject", t.reviewed): t.returned or "" for t in attempts if t.reviewed is not None}
        for etype, frm, to, actor, when in events:
            self.add(
                ActionEvent(
                    action_id=a.id,
                    event_type=etype,
                    actor_id=self.u[actor].id,
                    from_status=frm,
                    to_status=to,
                    note=(cancel or "") if etype == "cancel" else notes.get((etype, when), ""),
                ),
                created=self.at(when),
            )
            self.audit(
                "action",
                a,
                "verification" if etype == "verify" else ("create" if etype == "created" else f"transition:{etype}"),
                actor,
                self.at(when),
                after={"status": to},
            )
        self.actions.append(a)
        return a

    def actions_seed(self) -> None:
        S = ActionStatus
        V, IP, O, SUB, X = S.VERIFIED, S.IN_PROGRESS, S.OPEN, S.SUBMITTED, S.CANCELED
        MD, OCC, PR, RR, CR, IM = (
            ActionSource.MEETING_DECISION,
            ActionSource.OBLIGATION_OCCURRENCE,
            ActionSource.PROGRAM_REVIEW,
            ActionSource.REVIEW_REQUEST,
            ActionSource.CHANGE_REQUEST,
            ActionSource.IMPROVEMENT,
        )
        d, occ, prv, rr, chg, imp = self.dec, self.occ, self.prv, self.rr, self.chg, self.imp
        # meeting decisions (10)
        self._action(
            "Present recovery plan for overdue contact list verification",
            MD,
            d["DEC1"],
            "po1",
            V,
            -40,
            -59,
            verifier="coord1",
        )
        self._action(
            "Present recovery plan for overdue drill debrief", MD, d["DEC1"], "po1", V, -38, -59, verified_by="coord2"
        )
        self._action("Schedule drill procedure revision workshop", MD, d["DEC2"], "po1", V, -30, -59, verifier="coord1")
        self._action(
            "Sample evidence quality across programs",
            MD,
            d["DEC2b"],
            "coord2",
            IP,
            -5,
            -59,
            prio=Priority.HIGH,
            verifier="coord1",
        )
        self._action(
            "Select pilot crew for digital briefing checklist", MD, d["DEC3"], "po1", V, -20, -34, verifier="coord1"
        )
        self._action(
            "Collect pilot crew feedback on digital checklist", MD, d["DEC3"], "rev1", SUB, 3, -34, verifier="coord1"
        )
        self._action("Refresh communication boards at Yard A and Yard B", MD, d["DEC4"], "po1", IP, 6, -34)
        self._action(
            "Confirm board refresh at the head office site", MD, d["DEC4"], "coord1", O, 12, -25, verifier="mgr2"
        )
        self._action("Run yellow bin trial at one demo site", MD, d["DEC5"], "po2", O, 30, -11)
        self._action(
            "Report yellow bin trial accuracy to committee", MD, d["DEC5"], "po2", O, 44, -11, prio=Priority.LOW
        )
        # obligation gaps (5)
        self._action(
            "Resubmit full emergency contact list including after-hours numbers",
            OCC,
            occ[("O13", 1)],
            "po1",
            IP,
            2,
            -8,
            prio=Priority.HIGH,
            category="correction",
        )
        self._action(
            "Complete overdue quarterly hazard register review",
            OCC,
            occ[("O2", 1)],
            "po1",
            O,
            -1,
            -2,
            prio=Priority.HIGH,
            category="correction",
        )
        self._action(
            "Assign backup reviewer for environmental aspects register",
            OCC,
            occ[("O8", 0)],
            "coord2",
            O,
            5,
            -6,
            category="prevention",
        )
        self._action(
            "Add contractor acknowledgment check to orientation log",
            OCC,
            occ[("O9", 0)],
            "po2",
            V,
            -20,
            -45,
            verifier="coord1",
            category="prevention",
        )
        self._action(
            "Archive superseded first-aid kit checklist copies",
            OCC,
            occ[("O15", 0)],
            "po1",
            X,
            10,
            -50,
            cancel="Superseded by change CHG-006 template update; no longer required.",
        )
        # program reviews (4)
        self._action("Pilot a digital briefing record", PR, prv["R-P1a"], "po1", V, -150, -198, verifier="coord2")
        self._action(
            "Refresh site communication boards (program review follow-up)",
            PR,
            prv["R-P1a"],
            "coord1",
            V,
            -160,
            -198,
            verifier="mgr2",
        )
        self._action(
            "Raise change request for Yard B spill kit location",
            PR,
            prv["R-P2"],
            "po2",
            V,
            -105,
            -98,
            verifier="coord2",
        )
        self._action(
            "Move emergency contact verification to monthly", PR, prv["R-P4"], "po1", V, -300, -368, verifier="coord2"
        )
        # review requests (3)
        self._action(
            "Add paper fallback to board checklist revision", RR, rr["RV5"], "po1", IP, 7, -7, category="correction"
        )
        self._action(
            "Brief supervisors on revised briefing procedure", RR, rr["RV2"], "po1", V, -200, -216, verifier="coord1"
        )
        self._action(
            "Provide scenario rotation schedule for drill procedure", RR, rr["RV3"], "po1", O, 9, -2, prio=Priority.LOW
        )
        # change requests (4) - CHG-005 has one verified and one in-progress required action (closure blocked)
        self._action(
            "Install signage at relocated Yard B spill kit", CR, chg["C4"], "po2", V, -60, -90, verifier="coord2"
        )
        self._action(
            "Update spill kit location map in site induction pack",
            CR,
            chg["C4"],
            "coord1",
            IP,
            -3,
            -90,
            prio=Priority.HIGH,
            verifier="mgr1",
        )
        self._action("Publish revised minutes template", CR, chg["C5"], "coord1", V, -135, -148, verified_by="coord2")
        self._action(
            "Brief committee coordinators on new template", CR, chg["C5"], "coord2", V, -120, -148, verified_by="coord1"
        )
        # improvements (4)
        self._action(
            "Roll out digital checklist to all demo crews", IM, imp["I1"], "po1", V, -100, -240, verifier="coord1"
        )
        self._action(
            "Send weekly due-date digest to program owners", IM, imp["I2"], "coord1", SUB, 4, -150, verifier="coord2"
        )
        self._action("Offer two additional orientation time slots", IM, imp["I3"], "po2", IP, 14, -60)
        self._action(
            "Confirm orientation bookings 48 hours ahead", IM, imp["I3"], "rev2", O, -4, -30, verifier="coord1"
        )
        self.db.flush()

    # ---- notifications ------------------------------------------------------------------------------------
    def notifications(self) -> None:
        from app.services.records import notify

        for key in ("RV3", "RV4", "RV6"):
            rr = self.rr[key]
            for a in self.db.query(ReviewAssignment).filter(
                ReviewAssignment.review_id == rr.id, ReviewAssignment.kind == AssignmentKind.REQUIRED
            ):
                notify(
                    self.db,
                    self.ws.id,
                    {a.reviewer_id},
                    event_type="review_request",
                    title=f"Review requested ({rr.code}, round {rr.round_number}): {rr.title}",
                    resource_type="review_request",
                    resource_id=rr.id,
                    link=f"/app/reviews/{rr.id}",
                    priority=Priority.HIGH,
                    dedupe_key=f"review_request:{rr.id}",
                )
        for occ in self.occ.values():
            if occ.status == OccurrenceStatus.EVIDENCE_SUBMITTED:
                notify(
                    self.db,
                    self.ws.id,
                    {occ.reviewer_id},
                    event_type="verification_request",
                    title=f"Evidence submitted for {occ.code}: {occ.obligation.title}",
                    resource_type="obligation_occurrence",
                    resource_id=occ.id,
                    link=f"/app/occurrences/{occ.id}",
                )
        for act in self.actions:
            if act.status == ActionStatus.SUBMITTED:
                notify(
                    self.db,
                    self.ws.id,
                    {act.verifier_id or self.u["coord1"].id},
                    event_type="verification_request",
                    title=f"Verify action {act.code}: {act.title}",
                    resource_type="action",
                    resource_id=act.id,
                    link=f"/app/actions/{act.id}",
                    priority=Priority.HIGH,
                )
        rr = self.rr["RV5"]
        notify(
            self.db,
            self.ws.id,
            {self.u["po1"].id},
            event_type="changes_requested",
            title=f"Changes requested on {self.doc['D5'].code} revision 2.0",
            resource_type="document",
            resource_id=self.doc["D5"].id,
            link=f"/app/documents/{self.doc['D5'].id}",
            dedupe_key=f"review_outcome:{rr.id}",
        )
        notify(
            self.db,
            self.ws.id,
            {self.u["mgr2"].id, self.u["mgr1"].id},
            event_type="approval_requested",
            title=f"Activation requested: {self.p['P7'].code} {self.p['P7'].name}",
            resource_type="program",
            resource_id=self.p["P7"].id,
            link=f"/app/programs/{self.p['P7'].id}",
        )

    def run(self) -> dict[str, int]:
        self.identity()
        self.programs()
        self.obligations()
        self.documents()
        self.changes()
        self.committees()
        self.improvements()
        self.actions_seed()
        seed_cases(self)
        self.p["P7"].activation_requested_at = self.at(-1)
        self.notifications()
        # Records created later start above the completed case's 101 series.
        self.db.add_all(
            CodeCounter(workspace_id=self.ws.id, prefix=k, next_value=max(v, 200 if k in CASE_PREFIXES else 0) + 1)
            for k, v in self.codes.items()
        )
        self.db.flush()
        from app.services.jobs import run_reminders

        run_reminders(self.db, self.ws)
        self.db.flush()
        return counts(self.db, self.ws.id)


def counts(db: Session, ws_id: uuid.UUID) -> dict[str, int]:
    from sqlalchemy import func, select

    models: dict[str, Any] = {
        "departments": Department,
        "users": User,
        "programs": Program,
        "program_reviews": ProgramReview,
        "obligations": Obligation,
        "occurrences": ObligationOccurrence,
        "evidence": EvidenceSubmission,
        "documents": Document,
        "document_revisions": DocumentRevision,
        "review_requests": ReviewRequest,
        "committees": Committee,
        "meetings": Meeting,
        "meeting_decisions": MeetingDecision,
        "actions": Action,
        "change_requests": ChangeRequest,
        "improvements": Improvement,
        "measurements": ImprovementMeasurement,
    }
    return {
        name: int(db.scalar(select(func.count()).select_from(m).where(m.workspace_id == ws_id)) or 0)
        for name, m in models.items()
    }


def create_seeded_workspace(
    db: Session,
    *,
    name: str = ORG_NAME,
    is_demo: bool = True,
    timezone: str = "America/Edmonton",
    expires_at: datetime | None = None,
) -> tuple[Workspace, dict[str, int]]:
    ws = Workspace(
        name=name,
        timezone=timezone,
        is_demo=is_demo,
        expires_at=expires_at,
        seed_reference_date=clock.local_today(timezone),
        created_at=clock.utcnow(),
        last_activity_at=clock.utcnow(),
    )
    db.add(ws)
    db.flush()
    result = Seeder(db, ws).run()
    return ws, result
