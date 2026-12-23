from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import Action, ActionSubmission, User, Workspace
from app.models.enums import ActionSource, ActionStatus
from app.seed.builder import Seeder
from app.seed.cases import Attempt
from app.services import cases, metrics
from app.services.context import build_ctx
from tests.conftest import Demo

EVIDENCE = "DMS-9001 record list (fictional)"


def case(demo: Demo, kind: str) -> dict:
    row = next(c for c in demo.get("/cases") if c["kind"] == kind)
    return demo.get(f"/cases/{row['id']}")


def stage(summary: dict, key: str) -> dict:
    return next(s for s in summary["stages"] if s["key"] == key)


@pytest.fixture
def seeder(db) -> Seeder:
    ws = Workspace(name="Case fixture", timezone="America/Edmonton", is_demo=True)
    db.add(ws)
    db.flush()
    s = Seeder(db, ws)
    s.run()
    yield s
    db.rollback()


def ctx_for(s: Seeder, key: str = "coord1"):
    s.db.expire(s.u[key])
    return build_ctx(s.db, s.ws, s.db.get(User, s.u[key].id))


# ---- documentation completeness ----------------------------------------------------------------------------
def completeness(s: Seeder, start: int = -30, end: int = 0, prog: str = "P6") -> metrics.Completeness:
    s.db.flush()
    f = metrics.Filters(program_id=s.p[prog].id, period_from=s.day(start), period_to=s.day(end))
    return metrics.documentation_completeness(ctx_for(s), f)


def add(s: Seeder, status: ActionStatus, *tries: Attempt, **kw) -> Action:
    # P6 has no reviewed submissions in the seed, so counts start at zero
    return s._action(
        "Fixture", ActionSource.PROGRAM_REVIEW, s.prv["R-P2"], "po2", status, 5, -25,
        program=s.p["P6"], attempts=list(tries), **kw,
    )  # fmt: skip


def test_completeness_counts_each_reviewed_attempt_once(seeder):
    s = seeder
    V, IP, SUB = ActionStatus.VERIFIED, ActionStatus.IN_PROGRESS, ActionStatus.SUBMITTED
    empty = completeness(s)
    assert (empty.numerator, empty.denominator, empty.value, empty.display) == (0, 0, None, "N/A")

    # three complete reviewed records and one incomplete: 75%. One action holds a return and its resubmission.
    add(s, V, Attempt(-20, "Done", None, "coord1", -19, "No evidence"), Attempt(-15, "Done", "R-1", "coord1", -14))
    add(s, V, Attempt(-12, "Done", "R-2", "coord1", -11))
    # returned for another reason, but its record is complete: a complete record is not an approved one
    add(s, IP, Attempt(-10, "Done", "R-3", "coord1", -9, "Wrong attachment"))
    result = completeness(s)
    assert (result.numerator, result.denominator, result.value) == (3, 4, 75.0)

    # a pending submission and a canceled action change neither count
    add(s, SUB, Attempt(-3, "Done", "R-4"))
    canceled = add(s, IP, Attempt(-8, "Done", None, "coord1", -7, "No evidence"))
    canceled.status = ActionStatus.CANCELED
    canceled.cancel_reason = "Duplicate"
    after = completeness(s)
    assert (after.numerator, after.denominator) == (3, 4)

    # the review decision date decides the period, not the submission date
    assert completeness(s, -19, -19).denominator == 1
    assert completeness(s, -20, -20).denominator == 0
    # whitespace is not evidence
    row = s.db.scalar(select(ActionSubmission).where(ActionSubmission.evidence_reference == "R-2"))
    row.evidence_reference = "   "
    assert completeness(s).numerator == 2


def test_verification_rate_is_not_affected_by_completeness(seeder):
    s = seeder
    f = metrics.Filters(program_id=s.p["P6"].id, period_from=s.day(-30), period_to=s.day(0))

    def rate():
        s.db.flush()
        m = {m.key: m for m in metrics.compute(ctx_for(s), f).metrics}["action_verification_rate"]
        return m.numerator, m.denominator

    before = rate()
    add(s, ActionStatus.IN_PROGRESS, Attempt(-10, "Done", None, "coord1", -9, "No evidence"),
        Attempt(-8, "Done", None, "coord1", -7, "No evidence"))  # fmt: skip
    assert rate() == (before[0], before[1] + 1)  # one action, however many attempts


def test_overdue_starts_the_day_after_the_due_date(seeder):
    s = seeder
    a = add(s, ActionStatus.IN_PROGRESS)
    today = s.T
    for due, overdue in ((today - timedelta(days=1), True), (today, False)):
        a.due_date = due
        assert ("overdue" in cases.action_flags(a, today)) is overdue


def test_case_rates_come_from_saved_submissions(seeder):
    s = seeder
    ctx = ctx_for(s)
    for row in cases.list_cases(ctx):
        out = cases.summary(ctx, cases.get_case(ctx, case_id=row.id))
        assert out.restricted_records == 0
        measure = out.measure
        assert (
            measure.baseline_display == f"{round(100 * measure.baseline_numerator / measure.baseline_denominator, 1)}%"
        )
        assert measure.pending is (row.kind == "starting")
        if not measure.pending:
            shown = round(100 * measure.result_numerator / measure.result_denominator, 1)
            assert measure.result_display == f"{shown}%"


# ---- access ---------------------------------------------------------------------------------------------------
def test_viewer_sees_published_content_only(demo: Demo):
    demo.as_("viewer")
    s = case(demo, "starting")
    assert s["gap"] is None and s["recommendation"] is None and s["original_note"] is None and s["measure"] is None
    assert s["restricted_records"] == 5 and s["steps"] == []
    shown = [x for x in s["stages"] if not x["restricted"]]
    assert [x["key"] for x in shown] == ["procedure"]
    assert "1.0" in shown[0]["status"] and "3.0" not in str(s)
    assert demo.get(f"/documents/{s['document_id']}/feedback") == []
    demo.get("/review-queue", expect=403)


def test_case_and_related_records_stay_in_their_workspace(new_demo):
    a, b = new_demo(), new_demo()
    a.as_("coord1")
    b.as_("mgr1")
    s = case(a, "starting")
    note = a.get(f"/documents/{s['document_id']}/feedback")[0]
    b.get(f"/cases/{s['id']}", expect=404)
    b.get(f"/programs/{s['program']['id']}/case-summary", expect=404)
    b.get(f"/documents/{s['document_id']}/feedback", expect=404)
    b.get(f"/changes/{s['change_id']}/communications", expect=404)
    b.patch(f"/feedback/{note['id']}", {"response": "x y z", "disposition": "accepted"}, expect=404)
    b.request("PUT", f"/changes/{s['change_id']}/communications/workers", json={"subject": "abc", "body": "x"})
    assert "abc" not in str(a.get(f"/changes/{s['change_id']}/communications"))
    assert s["id"] not in str(b.get("/cases")) and b.get("/review-queue")["total_records"] > 0


# ---- the starting case, worked through --------------------------------------------------------------------------
def test_starting_case_can_be_worked_to_the_follow_up_gate(demo: Demo):
    demo.as_("coord1")
    s = case(demo, "starting")
    change_id, doc_id, meeting_id = s["change_id"], s["document_id"], s["meeting_id"]
    action_id = stage(s, "action")["link"].rsplit("/", 1)[-1]
    imp_id = stage(s, "effectiveness")["link"].rsplit("/", 1)[-1]
    minutes_before = demo.get(f"/meetings/{meeting_id}")["minutes"][0]["body_markdown"]

    # the draft cannot be published before its change is decided, even once the revision itself is approved
    review_id = next(x for x in s["steps"] if x["title"] == "Review the procedure revision" and not x["done"])[
        "link"
    ].rsplit("/", 1)[-1]
    for who in ("coord2", "mgr1"):
        demo.as_(who)
        r = demo.get(f"/reviews/{review_id}")
        body = {"decision": "approve", "comment": "", "content_hash": r["target_content_hash"]}
        demo.post(f"/reviews/{review_id}/decisions", {**body, "expected_version": r["version"]})
    demo.as_("coord1")
    rev = next(r for r in demo.get(f"/documents/{doc_id}")["revisions"] if r["revision_number"] == 3)
    blocked = demo.transition(f"/document-revisions/{rev['id']}", rev, "publish", expect=409)
    assert blocked["code"] == "change_not_approved"
    assert "CHG-001" in stage(case(demo, "starting"), "procedure")["blocked"][0]

    # a submission without evidence can be sent, cannot be verified, and can be returned with a reason
    demo.as_("po1")
    a = demo.get(f"/actions/{action_id}")
    assert a["submissions"][0]["decision"] == "returned" and a["submissions"][0]["evidence_reference"] is None
    a = demo.transition(f"/actions/{action_id}", a, "submit", completion_summary="Resolved.")
    demo.as_("coord2")
    assert demo.transition(f"/actions/{action_id}", a, "verify", expect=409)["code"] == "evidence_missing"
    a = demo.transition(f"/actions/{action_id}", a, "reject", reason="Attach the list")
    demo.as_("po1")
    a = demo.transition(
        f"/actions/{action_id}", a, "submit", completion_summary="Nine records listed.", evidence_reference=EVIDENCE
    )
    demo.transition(f"/actions/{action_id}", a, "verify", expect=403)
    demo.as_("coord2")
    a = demo.transition(f"/actions/{action_id}", a, "verify")
    assert [x["decision"] for x in a["submissions"]] == ["returned", "returned", "verified"]

    # finalize the minutes; later action changes leave their wording alone
    demo.as_("mgr1")
    m = demo.transition(f"/meetings/{meeting_id}", demo.get(f"/meetings/{meeting_id}"), "review", approve=True)
    demo.transition(f"/meetings/{meeting_id}", m, "finalize")
    demo.as_("coord2")
    a = demo.transition(f"/actions/{action_id}", a, "reopen", reason="The list has one wrong record number")
    assert a["status"] == "in_progress" and a["reopened_count"] == 1 and a["verified_at"] is None
    assert a["submissions"][-1]["decision"] == "verified"  # history is kept
    item = next(i for i in demo.get("/review-queue")["items"] if i["record_id"] == action_id)
    assert "reopened" in item["flags"]
    assert demo.get(f"/meetings/{meeting_id}")["minutes"][0]["body_markdown"] == minutes_before

    # decide on the change, implement, publish
    demo.as_("mgr1")
    review_id = next(x for x in case(demo, "starting")["steps"] if x["key"] == "approve_change")["link"][13:]
    r = demo.get(f"/reviews/{review_id}")
    demo.post(
        f"/reviews/{review_id}/decisions",
        {"decision": "approve", "content_hash": r["target_content_hash"], "expected_version": r["version"]},
    )
    demo.as_("po1")
    c = demo.get(f"/changes/{change_id}")
    rollout = {
        "title": "Brief supervisors", "assignee_id": demo.ids["coord1"], "due_date": "2027-01-15",
        "completion_criteria": "Sign-in sheet on file",
    }  # fmt: skip
    c = demo.transition(f"/changes/{change_id}", c, "start_implementation", actions=[rollout])
    demo.as_("coord1")
    rev = next(r for r in demo.get(f"/documents/{doc_id}")["revisions"] if r["revision_number"] == 3)
    demo.transition(f"/document-revisions/{rev['id']}", rev, "publish")
    demo.as_("po1")
    c = demo.transition(f"/changes/{change_id}", demo.get(f"/changes/{change_id}"), "begin_effectiveness_review")
    assert c["effectiveness_due_date"] > c["follow_up_end"]

    # nothing skips the follow-up period
    r = demo.transition(
        f"/changes/{change_id}", c, "record_effectiveness", effectiveness_result="Better",
        effectiveness_outcome="effective", expect=409,
    )  # fmt: skip
    assert r["code"] == "follow_up_open"
    i = demo.transition(f"/improvements/{imp_id}", demo.get(f"/improvements/{imp_id}"), "start")
    period = {"period_start": c["follow_up_start"], "period_end": c["follow_up_end"]}
    r = demo.post(f"/improvements/{imp_id}/measurements/calculated", period, expect=422)
    assert "not ended" in r["message"]
    typed = {**period, "value": "99", "unit": i["unit"], "evidence": "Typed by hand"}
    r = demo.post(f"/improvements/{imp_id}/measurements", typed, expect=409)
    assert r["code"] == "calculated_metric"
    # the baseline is not an editable field, so a rate cannot be improved by moving it
    r = demo.patch(f"/improvements/{imp_id}", {"expected_version": i["version"], "baseline_value": "1"})
    assert r["baseline_value"] == i["baseline_value"]
    demo.as_("mgr1")
    r = demo.transition(f"/changes/{change_id}", c, "close", expect=409)
    assert r["code"] == "closure_blocked" and any("follow-up period" in b for b in r["details"]["blockers"])
    s = case(demo, "starting")
    assert s["measure"]["pending"] and "Pending" in s["measure"]["outcome"]


# ---- feedback and communications ----------------------------------------------------------------------------------
def test_feedback_is_tied_to_a_revision_and_answered_by_someone_else(demo: Demo):
    demo.as_("coord1")
    s = case(demo, "starting")
    rows = demo.get(f"/documents/{s['document_id']}/feedback")
    assert len(rows) == 3 and {r["revision_label"] for r in rows} == {"2.0"}
    assert {r["resolved_revision_label"] for r in rows} == {"3.0"}
    assert all(r["resulting_section"] and r["response"] and r["reviewer_role"] for r in rows)

    step = next(x for x in s["steps"] if x["title"] == "Review the procedure revision" and not x["done"])
    review_id = step["link"].rsplit("/", 1)[-1]
    demo.as_("coord2")
    r = demo.get(f"/reviews/{review_id}")
    demo.post(
        f"/reviews/{review_id}/decisions",
        {"decision": "request_changes", "comment": "Define two working days", "expected_version": r["version"],
         "content_hash": r["target_content_hash"]},
    )  # fmt: skip
    new = demo.get(f"/documents/{s['document_id']}/feedback")[-1]
    assert new["revision_label"] == "3.0" and new["disposition"] == "open"
    answer = {"response": "Business days, Monday to Friday", "disposition": "accepted", "expected_version": 1}
    demo.patch(f"/feedback/{new['id']}", answer, expect=403)  # cannot answer your own comment
    demo.as_("rev1")
    demo.patch(f"/feedback/{new['id']}", answer, expect=403)
    demo.as_("po1")
    assert demo.patch(f"/feedback/{new['id']}", answer)["responded_by"]["id"] == demo.ids["po1"]
    demo.patch(f"/feedback/{new['id']}", answer, expect=409)  # stale version


def test_communications_are_drafts_with_version_checks(demo: Demo):
    demo.as_("coord1")
    s = case(demo, "starting")
    url = f"/changes/{s['change_id']}/communications"
    drafts = {d["audience"]: d for d in demo.get(url)}
    assert set(drafts) == {"supervisors", "workers"}
    body = {"subject": "Updated", "body": "New text", "expected_version": 1}
    r = demo.request("PUT", f"{url}/workers", json=body)
    assert r.status_code == 200 and r.json()["version"] == 2
    assert demo.request("PUT", f"{url}/workers", json=body).status_code == 409
    demo.as_("rev1")
    demo.get(url, expect=404)
    demo.as_("coord1")
    done = case(demo, "completed")
    r = demo.request("PUT", f"/changes/{done['change_id']}/communications/workers", json=body)
    assert r.status_code == 409


def test_queue_flags_overlap_but_records_are_counted_once(demo: Demo):
    demo.as_("coord1")
    q = demo.get("/review-queue")
    ids = [i["record_id"] for i in q["items"]]
    assert len(ids) == len(set(ids)) == q["total_records"]
    assert sum(q["counts"].values()) > q["total_records"]
    note = next(i for i in q["items"] if i["code"] == "OBS-001")
    assert note["status"] == "exception" and note["flags"] == ["missing_documentation"]
    only = demo.get("/review-queue", flag="returned")
    assert len(only["items"]) == q["counts"]["returned"] and only["total_records"] == q["total_records"]
    program = case(demo, "starting")["program"]["id"]
    scoped = demo.get("/review-queue", program_id=program)
    assert 0 < scoped["total_records"] < q["total_records"]


def test_dates_in_the_case_are_consistent(seeder):
    s = seeder
    for a in s.db.scalars(select(Action).where(Action.workspace_id == s.ws.id)):
        s.db.refresh(a, ["submissions"])
        times = [t for x in a.submissions for t in (x.submitted_at, x.reviewed_at) if t]
        assert times == sorted(times), a.code
        assert not times or times[0] >= a.created_at, a.code
        assert (a.status == ActionStatus.VERIFIED) == bool(
            a.submissions and a.submissions[-1].decision == "verified"
        ), a.code
    assert isinstance(s.T, date)
