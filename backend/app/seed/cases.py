"""Seeds the starting case (001) and the completed case (101).

The starting case stops at real approval gates. The completed case shows the whole path with fictional results.
Rates are calculated by the shared metrics service from the seeded submissions, never typed in."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from app.core.clock import long_date
from app.models import (
    AgendaItem,
    ChangeRequest,
    CommitteeMember,
    Communication,
    ExternalReference,
    Improvement,
    ImprovementCase,
    ImprovementMeasurement,
    Meeting,
    MeetingAttendee,
    MeetingDecision,
    MinutesRevision,
    RevisionFeedback,
)
from app.models.enums import (
    ActionSource,
    ActionStatus,
    AttendeeStatus,
    CaseKind,
    ChangeStatus,
    CommunicationAudience,
    DocumentStatus,
    DocumentType,
    EffectivenessOutcome,
    FeedbackDisposition,
    ImprovementStatus,
    MeetingStatus,
    MinutesStatus,
    ReviewDecisionType,
    ReviewStatus,
    RevisionStatus,
)
from app.seed import case_text as T
from app.services import metrics
from app.services.context import build_ctx

if TYPE_CHECKING:
    from app.seed.builder import Seeder

APPROVE = ReviewDecisionType.APPROVE
CHANGES = ReviewDecisionType.REQUEST_CHANGES
TARGET = Decimal("90")


@dataclass
class Attempt:
    """One completion submission and, when reviewed, the decision on it. Offsets are days from the reset date."""

    submitted: int
    summary: str
    evidence: str | None
    reviewer: str | None = None
    reviewed: int | None = None
    returned: str | None = None


NO_REFERENCE = "The note says the work is done but gives no reference I can open. Add one and resubmit."


def _teams(*names: str) -> list[str]:
    return list(names)


def _reference(s: Seeder, code: str, prog: str, observed: int, by: str, **kw: Any) -> ExternalReference:
    ref = s.add(
        ExternalReference(
            code=code,
            source_system="Site walkthrough log, outside SafetyPulse (fictional)",
            observed_on=s.day(observed),
            missing_fields=["evidence", "verifier", "verification date"],
            program_id=s.p[prog].id,
            department_id=s.p[prog].department_id,
            recorded_by_id=s.u[by].id,
            **kw,
        ),
        created=s.at(observed + 3),
    )
    s.db.flush()
    s.audit("external_reference", ref, "create", by, ref.created_at, note="Recorded as a reference only")
    return ref


def _meeting(
    s: Seeder, code: str, title: str, held: int, agenda: list[tuple[str, str, str]], status: MeetingStatus, **kw: Any
) -> tuple[Meeting, list[AgendaItem]]:
    from datetime import timedelta

    com = s.com["C1"]
    start = s.at(held, 13)
    m = s.add(
        Meeting(
            code=code,
            committee_id=com.id,
            department_id=com.department_id,
            title=title,
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=1),
            location="Head office boardroom (fictional)",
            status=status,
            held_at=s.at(held, 14),
            created_by_id=com.coordinator_id,
            **kw,
        ),
        created=s.at(held - 14),
    )
    s.db.flush()
    for cm in s.db.query(CommitteeMember).filter(CommitteeMember.committee_id == com.id):
        away = cm.user_id == s.u["po2"].id
        s.add(
            MeetingAttendee(
                meeting_id=m.id,
                user_id=cm.user_id,
                status=AttendeeStatus.APOLOGIES if away else AttendeeStatus.PRESENT,
            )
        )
    items = [
        s.add(
            AgendaItem(
                meeting_id=m.id,
                sequence=n,
                title=t,
                owner_id=s.u[owner].id,
                description="Raised from the follow-up register.",
                outcome=outcome,
            )
        )
        for n, (t, owner, outcome) in enumerate(agenda, start=1)
    ]
    s.db.flush()
    s.audit("meeting", m, "create", "coord1", m.created_at)
    return m, items


def _decision(s: Seeder, code: str, m: Meeting, item: AgendaItem, text: str, prog: str) -> MeetingDecision:
    dec = s.add(
        MeetingDecision(
            code=code,
            meeting_id=m.id,
            agenda_item_id=item.id,
            decision_text=text,
            program_id=s.p[prog].id,
            department_id=s.p[prog].department_id,
            recorded_by_id=s.u["coord1"].id,
        ),
        created=m.held_at,
    )
    s.db.flush()
    return dec


def _feedback(
    s: Seeder, rev_key: str, who: str, when: int, text: tuple[str, str, str], *, answered_in: str, by: str, at: int
) -> None:
    rev = s.rev[rev_key]
    s.add(
        RevisionFeedback(
            document_id=rev.document_id,
            revision_id=rev.id,
            reviewer_id=s.u[who].id,
            reviewer_role=s.u[who].job_title,
            comment=text[0],
            response=text[1],
            disposition=FeedbackDisposition.ACCEPTED,
            resulting_section=text[2],
            resolved_revision_id=s.rev[answered_in].id,
            responded_by_id=s.u[by].id,
            responded_at=s.at(at),
            version=2,
        ),
        created=s.at(when, 11),
    )


def _communications(s: Seeder, change: ChangeRequest, by: str, when: int, texts: dict, **dates: str) -> None:
    for audience, (subject, body) in texts.items():
        s.add(
            Communication(
                change_id=change.id,
                audience=audience,
                subject=subject,
                body=body.format(**dates),
                updated_by_id=s.u[by].id,
            ),
            created=s.at(when),
        )


def _rate(s: Seeder, prog: str, start: int, end: int) -> metrics.Completeness:
    s.db.flush()
    ctx = build_ctx(s.db, s.ws, s.u["coord1"])
    return metrics.documentation_completeness(
        ctx, metrics.Filters(program_id=s.p[prog].id, period_from=s.day(start), period_to=s.day(end))
    )


def _improvement(s: Seeder, code: str, prog: str, title: str, problem: str, intervention: str, base: tuple[int, int],
                 created: int, review: int, status: ImprovementStatus, **kw: Any) -> Improvement:  # fmt: skip
    b = _rate(s, prog, *base)
    assert b.value is not None
    imp = s.add(
        Improvement(
            code=code,
            title=title,
            problem_statement=problem,
            program_id=s.p[prog].id,
            department_id=s.p[prog].department_id,
            owner_id=s.u["po1"].id,
            metric_name="Documentation completeness",
            metric_definition=metrics.COMPLETENESS_DEFINITION,
            metric_key=metrics.COMPLETENESS_KEY,
            baseline_value=Decimal(str(b.value)),
            baseline_numerator=b.numerator,
            baseline_denominator=b.denominator,
            baseline_source=b.source,
            unit="% of reviewed submissions",
            target_unit="% of reviewed submissions",
            baseline_period_start=b.period_from,
            baseline_period_end=b.period_to,
            target_value=TARGET,
            intervention=intervention,
            target_review_date=s.day(review),
            status=status,
            created_by_id=s.u["po1"].id,
            **kw,
        ),
        created=s.at(created),
    )
    s.db.flush()
    s.audit("improvement", imp, "create", "po1", s.at(created), after={"status": "proposed"})
    return imp


def supporting_actions(s: Seeder) -> None:
    """Earlier follow-up work. These reviewed submissions are what both baselines are calculated from."""
    V = ActionStatus.VERIFIED
    occ, prv = ActionSource.OBLIGATION_OCCURRENCE, ActionSource.PROGRAM_REVIEW
    p4 = s.prv["R-P4"]

    def one(title: str, src: ActionSource, obj: Any, who: str, due: int, created: int, *tries: Attempt) -> None:
        s._action(title, src, obj, who, V, due, created, verifier=tries[-1].reviewer, attempts=list(tries))

    def missing(sub: int, rev: int, by: str = "coord2") -> Attempt:
        return Attempt(sub, "Done.", None, by, rev, NO_REFERENCE)

    def good(sub: int, rev: int, what: str, ref: str, by: str = "coord2") -> Attempt:
        return Attempt(sub, what, f"{ref} (fictional)", by, rev)

    # Emergency preparedness: baseline window for the completed case
    one("Post updated muster list at the head office site", prv, p4, "po1", -340, -367,
        missing(-352, -350), good(-346, -344, "New list posted and old copies removed.", "DMS-4102"))  # fmt: skip
    one("Confirm drill attendance sheet for the night crew", prv, p4, "po1", -320, -367,
        missing(-331, -329), good(-325, -322, "Signed sheet collected from the crew lead.", "DMS-4117"))  # fmt: skip
    one("File the drill timing sheet with the debrief record", prv, p4, "coord1", -300, -366,
        missing(-312, -310), good(-306, -303, "Timing sheet scanned and filed.", "DMS-4125"))  # fmt: skip
    one("Update the drill notification template", prv, p4, "po1", -290, -360,
        good(-296, -294, "Template updated and the old version withdrawn.", "DMS-4131"))  # fmt: skip

    # Procedure review: baseline window for the starting case
    o16, o17, dec = s.occ[("O16", 0)], s.occ[("O17", 0)], s.dec["DEC2b"]
    one("Reconcile the document register with published revisions", occ, o16, "po1", -80, -92,
        missing(-89, -88), good(-85, -83, "Register matches the published list.", "DMS-5204"))  # fmt: skip
    one("Remove superseded procedure copies from the shared binder", occ, o16, "coord1", -70, -92,
        good(-75, -73, "Two superseded copies removed and logged.", "DMS-5211"))  # fmt: skip
    one("Confirm a named owner for each controlled procedure", ActionSource.MEETING_DECISION, dec, "po1", -40, -58,
        missing(-52, -50), missing(-47, -46),
        good(-43, -41, "Owner list confirmed for all procedures.", "DMS-5230"))  # fmt: skip
    one("Correct the review dates on two checklists", occ, o17, "po1", -22, -33,
        good(-26, -24, "Dates corrected in the register.", "DMS-5244"))  # fmt: skip


def completed_case(s: Seeder) -> None:
    prog = "P4"
    ref = _reference(
        s, "OBS-101", prog, -290, "coord1",
        title="Materials noted beside an assembly route",
        area="Head office, north assembly route (fictional)",
        original_note="Drill debrief: stored materials beside the north assembly route. Closed.",
        original_status="closed",
        open_questions=["Who confirmed the item was closed?", "What was checked, and when?"],
    )  # fmt: skip
    m, items = _meeting(
        s, "MTG-101", "Corporate HSE Committee: drill debrief records", -275,
        [("Record gap in OBS-101", "coord1", "Treated as a gap in the record."),
         ("Follow-up on debrief items", "po1", "A revised procedure will be proposed.")],
        MeetingStatus.FINALIZED,
        reviewed_by_id=s.u["mgr1"].id, reviewed_at=s.at(-262), finalized_by_id=s.u["mgr1"].id,
        finalized_at=s.at(-261), version=9,
    )  # fmt: skip
    s.add(
        MinutesRevision(
            meeting_id=m.id, revision_number=1, body_markdown=T.MINUTES_101, author_id=s.u["coord1"].id,
            status=MinutesStatus.SUPERSEDED, finalized_at=s.at(-270),
        ),
        created=s.at(-273),
    )  # fmt: skip
    s.add(
        MinutesRevision(
            meeting_id=m.id, revision_number=2, body_markdown=T.MINUTES_101_V2, author_id=s.u["coord1"].id,
            status=MinutesStatus.FINALIZED, amendment_reason="DEC-103 was left out of the finalized minutes.",
            finalized_at=s.at(-261),
        ),
        created=s.at(-264),
    )  # fmt: skip
    s.audit("meeting", m, "transition:finalize", "mgr1", s.at(-270))
    s.audit("meeting", m, "minutes_amendment", "coord1", s.at(-264), note="DEC-103 was left out.")
    s.audit("meeting", m, "transition:finalize", "mgr1", s.at(-261))
    d1 = _decision(s, "DEC-101", m, items[0],
                   "Review the last set of debrief items and report which closure details are missing.", prog)  # fmt: skip
    _decision(s, "DEC-102", m, items[1], "Propose a revised debrief follow-up procedure through change control.", prog)
    d3 = _decision(s, "DEC-103", m, items[1], "From the next drill, raise one action for each debrief item.", prog)

    s.fixed["ACT"] = "ACT-101"
    action = s._action(
        "Review closure details for the last set of drill debrief items",
        ActionSource.MEETING_DECISION, d1, "po1", ActionStatus.VERIFIED, -256, -274, verifier="coord2",
        criteria="A list of the items reviewed, the fields missing from each one, and a reference to the list.",
        attempts=[
            Attempt(-268, "All items reviewed and closed.", None, "coord2", -266,
                    "“Closed” does not show what was reviewed. Attach the list and name the missing fields."),
            Attempt(-260, "Six items reviewed. Four have no verifier, three have no evidence.",
                    "DMS-4160 debrief item review (fictional)", "coord2", -258),
        ],
    )  # fmt: skip

    s.fixed["CHG"] = "CHG-101"
    chg = s._change(
        "C101", "Track drill debrief items as verified actions", "CHSE", "po1", "po1", ChangeStatus.CLOSED, -258,
        T.CHANGE_101, [], [prog], None,
        approved_at=s.at(-246), implementation_started_at=s.at(-244), effectiveness_due_date=s.day(-119),
        effectiveness_result="Fictional result. Documentation completeness rose between two comparable 90-day periods "
        "but stayed just under the illustrative target. One submission was returned without an evidence reference. "
        "The count is small, and other work ran in the same period, so the change cannot be credited on its own.",
        effectiveness_outcome=EffectivenessOutcome.PARTIALLY_EFFECTIVE,
        effectiveness_reviewed_by_id=s.u["coord1"].id, effectiveness_reviewed_at=s.at(-122),
        closed_by_id=s.u["mgr1"].id, closed_at=s.at(-118),
        related_action_id=action.id, follow_up_start=s.day(-215), follow_up_end=s.day(-126),
        affected_teams=_teams("Emergency preparedness program", "Site supervisors", "HSE coordination"),
    )  # fmt: skip

    s.fixed["PRC"] = "PROC-101"
    doc = s._doc("PROC-101", T.PROC_101_TITLE, DocumentType.PROCEDURE, "CHSE", prog, "po1", 12, 140,
                 DocumentStatus.EFFECTIVE, -700)  # fmt: skip
    s._rev("P101r1", doc, 1, T.PROC_101_V1, "Initial issue", RevisionStatus.SUPERSEDED, "po1", -700,
           published=-690, publisher="coord1", superseded=-225)  # fmt: skip
    s._rev("P101r2", doc, 2, T.PROC_101_V2,
           "Each debrief item becomes an action that closes only with evidence, a verifier and a date.",
           RevisionStatus.EFFECTIVE, "po1", -244, published=-225, publisher="coord1", supersedes="P101r1",
           change="C101", submitted=-238)  # fmt: skip
    s._review("RV-P101a", rev_key="P101r2", title=f"{doc.code} {doc.title} - revision 2.0", author="po1",
              requester="po1", dept="CHSE", created=-238, due=-228, status=ReviewStatus.APPROVED,
              required=["rev1", "coord2"], final="mgr1",
              decisions=[("rev1", APPROVE, "Clear on who signs off shared items.", -234),
                         ("coord2", APPROVE, "", -232), ("mgr1", APPROVE, "", -227)])  # fmt: skip
    _feedback(s, "P101r2", "rev1", -240, T.FEEDBACK_101, answered_in="P101r2", by="po1", at=-239)
    _affected_document(s, "C101", "PROC-101")
    _freeze(s, "C101", -255)
    chg.approved_version_id = s.cv["C101"].id
    s._review("RV-C101", cv_key="C101", title=f"{chg.code} {chg.title} - proposal v1", author="po1",
              requester="coord1", dept="CHSE", created=-255, due=-247, status=ReviewStatus.APPROVED,
              required=["rev1", "mgr2"], final="mgr1",
              decisions=[("rev1", APPROVE, "", -252), ("mgr2", APPROVE, "", -250),
                         ("mgr1", APPROVE, "Approved. Report the follow-up measure to the committee.", -246)])  # fmt: skip
    s.audit("change_request", chg, "transition:close", "mgr1", s.at(-118), after={"status": "closed"})
    _communications(s, chg, "coord1", -250,
                    {CommunicationAudience.SUPERVISORS: T.SUPERVISORS_101, CommunicationAudience.WORKERS: T.WORKERS_101},
                    start=long_date(s.day(-215)))  # fmt: skip

    CR, V = ActionSource.CHANGE_REQUEST, ActionStatus.VERIFIED
    s.fixed["ACT"] = "ACT-102"
    s._action("Brief supervisors on the debrief follow-up change", CR, chg, "coord1", V, -232, -244, verifier="mgr2",
              attempts=[Attempt(-236, "Briefing given at the site supervisors' meeting.",
                                "DMS-4171 briefing sign-in sheet (fictional)", "mgr2", -234)])  # fmt: skip
    s.fixed["ACT"] = "ACT-103"
    s._action("Add an action reference to the debrief record form", CR, chg, "po1", V, -226, -244, verifier="coord2",
              attempts=[Attempt(-231, "Form updated and the old version withdrawn.",
                                "DMS-4174 form revision (fictional)", "coord2", -229)])  # fmt: skip

    # Follow-up window: one action for each debrief item, as decided in DEC-103
    follow_up = [
        ("Replace the damaged assembly point sign", "po1", -205, "New sign fitted.", "DMS-4180"),
        ("Update the contact sheet held at reception", "coord1", -198, "Sheet replaced.", "DMS-4184"),
        ("Add the visitor sign-in list to the drill pack", "po1", -186, "List added to the pack.", "DMS-4190"),
        ("Record who holds the spare radio", "po1", -171, "Holder recorded in the pack.", "DMS-4203"),
        ("Correct the drill start time in the debrief record", "coord1", -158, "Time corrected.", "DMS-4209"),
        ("Confirm the debrief attendance for one contractor crew", "po1", -144, "Attendance confirmed.", "DMS-4215"),
    ]
    for title, who, sub, what, evidence in follow_up:
        s._action(title, ActionSource.MEETING_DECISION, d3, who, V, sub + 6, sub - 8, verifier="coord2",
                  attempts=[Attempt(sub, what, f"{evidence} (fictional)", "coord2", sub + 2)])  # fmt: skip
    s._action("Share the debrief summary with the evening crew", ActionSource.MEETING_DECISION, d3, "po1", V, -130,
              -150, verifier="coord2",
              attempts=[Attempt(-139, "Shared with the crew.", None, "coord2", -137, NO_REFERENCE),
                        Attempt(-134, "Shared, and receipt noted by the crew lead.", "DMS-4221 (fictional)",
                                "coord2", -132)])  # fmt: skip

    imp = _improvement(
        s, "IMP-101", prog, "Complete records for drill debrief follow-up",
        "Drill debrief items were closed without evidence, a verifier or a date (see OBS-101).",
        "PROC-101 revision 2.0, introduced through CHG-101.", (-365, -276), -257, -122, ImprovementStatus.COMPLETED,
        approved_by_id=s.u["mgr1"].id, approved_at=s.at(-246), start_date=s.day(-215),
        completed_by_id=s.u["mgr1"].id, completed_at=s.at(-118),
        lessons_learned="Splitting shared items gave each one a clear owner. The remaining gap was a missing evidence "
        "reference, so the next revision should put that field first on the form. Fictional lesson.",
    )  # fmt: skip
    r = _rate(s, prog, -215, -126)
    s.add(
        ImprovementMeasurement(
            improvement_id=imp.id,
            value=Decimal(str(r.value)),
            unit=imp.unit,
            period_start=r.period_from,
            period_end=r.period_to,
            numerator=r.numerator,
            denominator=r.denominator,
            source=r.source,
            evidence="Calculated from reviewed action submissions in this program.",
            assessment="Same definition, program and period length as the baseline. Fictional results.",
            recorded_by_id=s.u["po1"].id,
        ),
        created=s.at(-122),
    )
    s.add(
        ImprovementCase(
            kind=CaseKind.COMPLETED,
            title="Drill debrief items closed without evidence",
            gap="A debrief item was marked “closed” with no evidence, verifier or date. Nobody could show what was "
            "checked.",
            objective="Every debrief item has one owner, evidence that can be opened and an independent check.",
            recommendation="Track each debrief item as an action and close it only with evidence, a verifier and a date.",
            decision_needed="Decided: CHG-101 was approved, followed up for 90 days and closed.",
            affected_teams=list(chg.affected_teams),
            program_id=s.p[prog].id,
            department_id=s.p[prog].department_id,
            external_reference_id=ref.id,
            meeting_id=m.id,
            action_id=action.id,
            change_id=chg.id,
            document_id=doc.id,
            improvement_id=imp.id,
        )
    )


def _affected_document(s: Seeder, change_key: str, doc_key: str) -> None:
    from app.models import ChangeAffectedDocument

    s.add(
        ChangeAffectedDocument(
            change_version_id=s.cv[change_key].id, document_id=s.doc[doc_key].id, requires_revision=True
        )
    )
    s.db.flush()


def _freeze(s: Seeder, change_key: str, when: int) -> None:
    """Hash the final content, then freeze it, in the order the database trigger expects."""
    from app.services.changes import version_hash

    cv = s.cv[change_key]
    s.db.refresh(cv)
    cv.content_hash = version_hash(
        cv,
        [str(d.document_id) for d in cv.affected_documents],
        [str(p.program_id) for p in cv.affected_programs],
        [str(d.department_id) for d in cv.affected_departments],
    )
    s.db.flush()
    cv.frozen_at = s.at(when)
    s.db.flush()


def starting_case(s: Seeder) -> None:
    prog = "P5"
    ref = _reference(
        s, "OBS-001", prog, -75, "coord1",
        title="Materials noted in a designated access route",
        area="Head office fit-out, level 2 east corridor (fictional)",
        original_note="Building walkthrough: materials stored in the designated access route, level 2 east. Resolved.",
        original_status="resolved",
        open_questions=["Who confirmed that the materials were moved, and when?",
                        "Is the similar concern noted 55 days later the same issue or a new one?",
                        "Which other records say “resolved” with nothing behind it?"],
    )  # fmt: skip
    m, items = _meeting(
        s, "MTG-001", "Corporate HSE Committee: follow-up records review", -14,
        [("Record gap in OBS-001", "coord1", "Treated as a gap in the record, not a closed item."),
         ("Current follow-up procedure", "po1", "A revised procedure will be proposed.")],
        MeetingStatus.MINUTES_DRAFT, version=4,
    )  # fmt: skip
    s.add(
        MinutesRevision(
            meeting_id=m.id, revision_number=1, body_markdown=T.MINUTES_001, author_id=s.u["coord1"].id,
            status=MinutesStatus.DRAFT,
        ),
        created=s.at(-12),
    )  # fmt: skip
    d1 = _decision(s, "DEC-001", m, items[0],
                   "Review the incomplete follow-up records and report which fields are missing.", prog)  # fmt: skip
    _decision(s, "DEC-002", m, items[1], "Propose a revised follow-up procedure through change control.", prog)
    s.fixed["ACT"] = "ACT-001"
    action = s._action(
        "Review follow-up records that have no evidence, verifier or date",
        ActionSource.MEETING_DECISION, d1, "po1", ActionStatus.IN_PROGRESS, 5, -13, verifier="coord2",
        criteria="A list of the records reviewed, the fields missing from each one, and a reference to the list. "
        "The verifier opens the list and checks two records against the register.",
        attempts=[Attempt(-6, "Reviewed the records. Resolved.", None, "coord2", -4,
                          "“Resolved” does not show which records were reviewed. Attach the list, name the missing "
                          "fields and resubmit.")],
    )  # fmt: skip

    start, end = 30, 119
    s.fixed["CHG"] = "CHG-001"
    chg = s._change(
        "C001", "Require evidence, a verifier and a date to close findings", "CHSE", "po1", "po1",
        ChangeStatus.STAKEHOLDER_REVIEW, -12, T.CHANGE_001, [], [prog], None,
        effectiveness_due_date=s.day(end + 7), related_action_id=action.id,
        follow_up_start=s.day(start), follow_up_end=s.day(end),
        affected_teams=_teams("Site supervisors", "Site crews who record findings", "Program owners",
                              "HSE coordination"),
    )  # fmt: skip
    s.fixed["PRC"] = "PROC-001"
    doc = s._doc("PROC-001", T.PROC_001_TITLE, DocumentType.PROCEDURE, "CHSE", prog, "po1", 12, 60,
                 DocumentStatus.EFFECTIVE, -320)  # fmt: skip
    s._rev("P001r1", doc, 1, T.PROC_001_V1, "Initial issue", RevisionStatus.EFFECTIVE, "po1", -320,
           published=-305, publisher="coord1")  # fmt: skip
    r2 = s._rev("P001r2", doc, 2, T.PROC_001_V2,
                "Adds a verifier and a verification date.", RevisionStatus.CHANGES_REQUESTED, "po1", -12,
                supersedes="P001r1", change="C001", submitted=-11)  # fmt: skip
    s._review("RV-P001a", rev_key="P001r2", title=f"{doc.code} {doc.title} - revision 2.0", author="po1",
              requester="po1", dept="CHSE", created=-11, due=-4, status=ReviewStatus.CHANGES_REQUESTED,
              required=["rev1", "coord2"], final="mgr1",
              decisions=[("rev1", APPROVE, "Workable, but see my question on reassignment.", -10),
                         ("coord2", CHANGES, T.FEEDBACK_001["hse"][0], -9)])  # fmt: skip
    r2.withdrawn_reason = "Replaced by revision 3.0, which answers the reviewer comments."
    r2.status = RevisionStatus.WITHDRAWN
    s.db.flush()
    s.audit("document_revision", r2, "transition:withdraw", "po1", s.at(-7), note=r2.withdrawn_reason)
    s._rev("P001r3", doc, 3, T.PROC_001_V3,
           "Findings close only with evidence, a verifier and a date. Returned records get a named owner and a new "
           "follow-up date.", RevisionStatus.IN_REVIEW, "po1", -7, supersedes="P001r1", change="C001",
           submitted=-5)  # fmt: skip
    _feedback(s, "P001r2", "rev1", -10, T.FEEDBACK_001["field"], answered_in="P001r3", by="po1", at=-7)
    _feedback(s, "P001r2", "coord2", -9, T.FEEDBACK_001["hse"], answered_in="P001r3", by="po1", at=-7)
    _feedback(s, "P001r2", "mgr2", -9, T.FEEDBACK_001["committee"], answered_in="P001r3", by="po1", at=-7)
    s._review("RV-P001b", rev_key="P001r3", title=f"{doc.code} {doc.title} - revision 3.0", author="po1",
              requester="po1", dept="CHSE", created=-5, due=6, status=ReviewStatus.IN_REVIEW,
              required=["rev1", "coord2"], final="mgr1",
              decisions=[("rev1", APPROVE, "Section 5 answers my question.", -3)])  # fmt: skip
    _affected_document(s, "C001", "PROC-001")
    _freeze(s, "C001", -6)
    s._review("RV-C001", cv_key="C001", title=f"{chg.code} {chg.title} - proposal v1", author="po1",
              requester="coord1", dept="CHSE", created=-6, due=7, status=ReviewStatus.IN_REVIEW,
              required=["rev1", "mgr2"], final="mgr1",
              decisions=[("rev1", APPROVE, "", -4),
                         ("mgr2", APPROVE, "Bring the exceptions list to the next meeting.", -2)])  # fmt: skip
    _communications(s, chg, "coord1", -6,
                    {CommunicationAudience.SUPERVISORS: T.SUPERVISORS_001, CommunicationAudience.WORKERS: T.WORKERS_001},
                    start=long_date(s.day(start)), feedback=long_date(s.day(7)))  # fmt: skip
    imp = _improvement(
        s, "IMP-001", prog, "Complete records for inspection follow-up",
        "Follow-up records are submitted without evidence, so a verifier has nothing to check (see OBS-001).",
        "PROC-001 revision 3.0, proposed through CHG-001.", (-104, -15), -10, end + 7, ImprovementStatus.APPROVED,
        approved_by_id=s.u["mgr1"].id, approved_at=s.at(-8),
    )  # fmt: skip
    nxt = s.mtg["M5"]
    s.add(
        AgendaItem(
            meeting_id=nxt.id,
            sequence=3,
            title="Exceptions list: returned and incomplete follow-up records",
            owner_id=s.u["coord1"].id,
            description="Standing item proposed in PROC-001 revision 3.0. Uses the review queue.",
            outcome="",
        )
    )
    s.add(
        ImprovementCase(
            kind=CaseKind.STARTING,
            title="Findings marked “resolved” without evidence",
            gap="A walkthrough finding is marked “resolved” with no evidence, verifier or date, and a similar concern "
            "came up later. The record cannot show whether the first one was dealt with.",
            objective="A finding closes only when someone other than the owner has checked evidence and dated the "
            "decision.",
            recommendation="Adopt PROC-001 revision 3.0 through CHG-001, then compare completeness over 90 days.",
            decision_needed="Should the committee adopt the revised follow-up process for records that have no named "
            "verifier, date or supporting evidence?",
            affected_teams=list(chg.affected_teams),
            program_id=s.p[prog].id,
            department_id=s.p[prog].department_id,
            external_reference_id=ref.id,
            meeting_id=m.id,
            next_meeting_id=nxt.id,
            action_id=action.id,
            change_id=chg.id,
            document_id=doc.id,
            improvement_id=imp.id,
        )
    )
    s.db.flush()


def seed_cases(s: Seeder) -> None:
    supporting_actions(s)
    completed_case(s)
    starting_case(s)
