from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core import clock
from tests.conftest import Demo, advance_clock


def metric(dashboard: dict, key: str) -> dict:
    return next(m for m in dashboard["metrics"] if m["key"] == key)


# ---- programs -------------------------------------------------------------------------------------
def new_program(demo: Demo, **extra) -> dict:
    body = {"name": "Ladder Safety Program", "category": "occupational_safety", "department_id": demo.depts["FOPS"]}
    return demo.post("/programs", {**body, **extra}, expect=201)


def test_program_activation_gates(demo: Demo):
    demo.as_("po1")
    prog = new_program(demo, owner_id=demo.ids["po1"])
    assert prog["status"] == "draft" and prog["code"].startswith("PRG-")
    r = demo.transition(f"/programs/{prog['id']}", prog, "request_activation", expect=422)
    assert {"objectives", "next_review_date"} <= set(r["field_errors"])
    prog = demo.patch(
        f"/programs/{prog['id']}",
        {
            "expected_version": prog["version"],
            "objectives": [{"title": "All crews trained", "measure": "Training records", "target": "100%"}],
            "next_review_date": "2027-06-30",
        },
    )
    prog = demo.transition(f"/programs/{prog['id']}", prog, "request_activation")
    assert prog["status"] == "draft" and prog["activation_requested_at"]
    # program owners cannot activate
    r = demo.transition(f"/programs/{prog['id']}", prog, "activate", expect=403)
    assert r["code"] == "forbidden"
    demo.as_("mgr1")
    prog = demo.transition(f"/programs/{prog['id']}", prog, "activate")
    assert prog["status"] == "active" and prog["activated_by"]["id"] == demo.ids["mgr1"]
    audit = demo.get(f"/audit/program/{prog['id']}")
    assert [e["action"] for e in audit][-1] == "transition:activate"
    assert audit[-1]["before"]["status"] == "draft" and audit[-1]["after"]["status"] == "active"


def test_manager_cannot_activate_own_program(demo: Demo):
    prog = new_program(
        demo,
        owner_id=demo.ids["mgr1"],
        objectives=[{"title": "Objective"}],
        next_review_date="2027-03-01",
    )
    r = demo.transition(f"/programs/{prog['id']}", prog, "activate", expect=403)
    assert r["code"] == "self_approval_forbidden"
    demo.as_("mgr2")
    assert demo.transition(f"/programs/{prog['id']}", prog, "activate")["status"] == "active"


def test_stale_version_is_rejected(demo: Demo):
    prog = new_program(demo)
    demo.patch(f"/programs/{prog['id']}", {"expected_version": prog["version"], "name": "Renamed program"})
    r = demo.patch(
        f"/programs/{prog['id']}", {"expected_version": prog["version"], "name": "Second rename"}, expect=409
    )
    assert r["code"] == "version_conflict"


def test_archive_requires_reason_and_disposition_of_open_work(demo: Demo):
    prog = demo.find("programs", "PRG-001")
    target = demo.find("programs", "PRG-005")
    r = demo.transition(f"/programs/{prog['id']}", prog, "archive", expect=422)
    assert "reason" in r["field_errors"]
    r = demo.transition(f"/programs/{prog['id']}", prog, "archive", reason="Merged into new program", expect=409)
    assert r["code"] == "archive_blocked"
    assert r["details"]["open_occurrences"] + r["details"]["open_actions"] > 0
    r = demo.transition(
        f"/programs/{prog['id']}", prog, "archive", reason="Merged", transfer_to_program_id=prog["id"], expect=422
    )
    archived = demo.transition(
        f"/programs/{prog['id']}", prog, "archive", reason="Merged into PRG-005", transfer_to_program_id=target["id"]
    )
    assert archived["status"] == "archived" and archived["archive_reason"] == "Merged into PRG-005"
    moved = demo.get("/obligations", program_id=target["id"], page_size=100)["items"]
    assert any(o["code"] for o in moved)
    assert demo.get("/obligations", program_id=prog["id"], page_size=100)["total"] == 0
    r = demo.patch(
        f"/programs/{prog['id']}", {"expected_version": archived["version"], "name": "Edit archived"}, expect=409
    )
    assert r["code"] == "read_only"
    # archived programs reject new obligations
    r = demo.request(
        "POST",
        "/obligations",
        json={
            "program_id": prog["id"],
            "title": "Should fail",
            "source_type": "internal_policy",
            "owner_id": demo.ids["po1"],
            "reviewer_id": demo.ids["coord1"],
            "recurrence": "one_time",
            "first_due_date": "2027-01-15",
        },
    )
    assert r.status_code == 422


def test_program_review_keeps_history_and_requires_independence(demo: Demo):
    prog = demo.find("programs", "PRG-005")  # owned by po1
    body = {
        "period_start": "2026-01-01",
        "period_end": "2026-12-01",
        "progress_summary": "Procedures reviewed on schedule.",
        "next_review_date": "2027-12-01",
        "decision": "continue",
    }
    r = demo.post(f"/programs/{prog['id']}/reviews", body, expect=409)  # must start review first
    assert r["code"] == "invalid_transition"
    demo.as_("po1")
    prog = demo.transition(f"/programs/{prog['id']}", prog, "start_review")
    assert prog["status"] == "under_review"
    assert demo.request("POST", f"/programs/{prog['id']}/reviews", json=body).status_code == 403
    demo.as_("coord1")
    before = len(demo.get(f"/programs/{prog['id']}/reviews"))
    demo.post(f"/programs/{prog['id']}/reviews", body, expect=201)
    reviews = demo.get(f"/programs/{prog['id']}/reviews")
    assert len(reviews) == before + 1
    prog = demo.get(f"/programs/{prog['id']}")
    assert prog["status"] == "active" and prog["next_review_date"] == "2027-12-01"


# ---- recurrence -------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("anchor", "months", "expected"),
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),
        (date(2027, 1, 31), 2, date(2027, 3, 31)),  # computed from anchor: no drift to the 28th
        (date(2027, 1, 31), 3, date(2027, 4, 30)),
        (date(2028, 2, 29), 12, date(2029, 2, 28)),
        (date(2028, 2, 29), 48, date(2032, 2, 29)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2026, 12, 15), 1, date(2027, 1, 15)),
    ],
)
def test_add_months_clamped(anchor, months, expected):
    assert clock.add_months_clamped(anchor, months) == expected


def obligation_body(demo: Demo, program_id: str, **extra) -> dict:
    return {
        "program_id": program_id,
        "title": "Monthly ladder inspection record",
        "source_type": "internal_policy",
        "owner_id": demo.ids["po1"],
        "reviewer_id": demo.ids["coord1"],
        "recurrence": "monthly",
        "first_due_date": "2027-01-31",
        "required_evidence": "Signed inspection log (fictional)",
        **extra,
    }


def occurrence_dates(demo: Demo, obligation_id: str) -> list[str]:
    items = demo.get("/obligation-occurrences", obligation_id=obligation_id, page_size=100)["items"]
    return sorted(o["due_date"] for o in items)


def test_monthly_recurrence_month_end_and_dedupe(long_demo: Demo):
    demo = long_demo
    prog = demo.find("programs", "PRG-001")
    demo.as_("po1")
    obl = demo.post("/obligations", obligation_body(demo, prog["id"]), expect=201)
    # horizon is 60 days from 2026-12-15 -> only the Jan 31 occurrence exists
    assert occurrence_dates(demo, obl["id"]) == ["2027-01-31"]
    advance_clock(days=90)  # 2027-03-15
    demo.as_("admin")
    first = demo.post("/demo/run-jobs")
    assert first["occurrences_created"] >= 3
    demo.as_("po1")
    assert occurrence_dates(demo, obl["id"]) == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"]
    demo.as_("admin")
    again = demo.post("/demo/run-jobs")
    assert again["occurrences_created"] == 0
    demo.as_("po1")
    assert len(occurrence_dates(demo, obl["id"])) == 4


def test_annual_leap_day_recurrence(demo: Demo, db):
    from sqlalchemy import select

    from app.models import Obligation, Workspace
    from app.services.obligations import generate_occurrences

    prog = demo.find("programs", "PRG-001")
    demo.as_("po1")
    obl = demo.post(
        "/obligations", obligation_body(demo, prog["id"], recurrence="annual", first_due_date="2028-02-29"), expect=201
    )
    ob = db.scalar(select(Obligation).where(Obligation.id == obl["id"]))
    assert ob is not None and db.get(Workspace, demo.workspace_id) is not None
    created = generate_occurrences(db, ob, date(2032, 3, 1))
    db.flush()
    assert created == 4
    from app.models import ObligationOccurrence

    dates = sorted(
        db.scalars(select(ObligationOccurrence.due_date).where(ObligationOccurrence.obligation_id == ob.id)).all()
    )
    assert dates == [date(2028, 2, 29), date(2029, 2, 28), date(2030, 2, 28), date(2031, 2, 28), date(2032, 2, 29)]


def test_obligation_validation_rules(demo: Demo):
    prog = demo.find("programs", "PRG-001")
    demo.as_("po1")
    r = demo.request("POST", "/obligations", json=obligation_body(demo, prog["id"], reviewer_id=demo.ids["po1"]))
    assert r.status_code == 422
    r = demo.request("POST", "/obligations", json=obligation_body(demo, prog["id"], recurrence="custom"))
    assert r.status_code == 422 and "custom_interval_months" in r.json()["field_errors"]
    r = demo.request("POST", "/obligations", json=obligation_body(demo, prog["id"], recurrence="weekly"))
    assert r.status_code == 422 and "recurrence" in r.json()["field_errors"]
    other = demo.find("programs", "PRG-004")  # owned by po1 too
    assert other
    demo.as_("po2")
    r = demo.request("POST", "/obligations", json=obligation_body(demo, prog["id"], owner_id=demo.ids["po2"]))
    assert r.status_code in (403, 422)  # outside scope / not the program owner


# ---- overdue, timezone and evidence -------------------------------------------------------------------
def one_time(demo: Demo, due: str) -> dict:
    prog = demo.find("programs", "PRG-001")
    demo.as_("po1")
    obl = demo.post(
        "/obligations", obligation_body(demo, prog["id"], recurrence="one_time", first_due_date=due), expect=201
    )
    return demo.get("/obligation-occurrences", obligation_id=obl["id"])["items"][0]


def test_overdue_uses_workspace_local_date(long_demo: Demo):
    demo = long_demo
    occ = one_time(demo, "2026-12-15")
    assert occ["is_overdue"] is False
    # local midnight from the tz database (no hard-coded UTC offset)
    midnight = datetime(2026, 12, 16, tzinfo=ZoneInfo("America/Edmonton")).astimezone(UTC)
    clock.set_fixed_now(midnight - timedelta(minutes=1))  # UTC date is already Dec 16, local is still Dec 15
    assert clock.utcnow().date() == date(2026, 12, 16)
    assert demo.get(f"/obligation-occurrences/{occ['id']}")["is_overdue"] is False
    clock.set_fixed_now(midnight + timedelta(minutes=1))
    detail = demo.get(f"/obligation-occurrences/{occ['id']}")
    assert detail["is_overdue"] is True
    assert occ["code"] in demo.codes("obligation-occurrences", status="overdue")


def test_evidence_review_requires_independent_reviewer(demo: Demo):
    occ = one_time(demo, "2027-01-10")
    path = f"/obligation-occurrences/{occ['id']}"
    occ = demo.transition(path, occ, "start")
    assert occ["status"] == "in_progress"
    occ = demo.post(f"{path}/evidence", {"summary": "Inspection completed", "reference": "LOG-2027-01"}, expect=201)
    assert occ["status"] == "evidence_submitted"
    # owner cannot accept their own evidence, nor can a program owner at all
    assert demo.transition(path, occ, "accept", expect=403)["code"] in ("forbidden", "self_approval_forbidden")
    demo.as_("coord2")  # coordinator but not the assigned reviewer
    assert demo.transition(path, occ, "accept", expect=403)["code"] == "forbidden"
    demo.as_("coord1")
    r = demo.transition(path, occ, "return", expect=422)
    assert "reason" in r["field_errors"]
    occ = demo.transition(path, occ, "return", reason="Log is missing the supervisor signature")
    assert occ["status"] == "returned"
    demo.as_("po1")
    occ = demo.post(f"{path}/evidence", {"summary": "Signed log attached", "reference": "LOG-2027-01b"}, expect=201)
    demo.as_("coord1")
    occ = demo.transition(path, occ, "accept")
    assert occ["status"] == "accepted" and occ["accepted_on_time"] is True
    assert [e["decision"] for e in occ["evidence"]] == ["returned", "accepted"] or sorted(
        e["decision"] for e in occ["evidence"]
    ) == ["accepted", "returned"]
    # accepted occurrences are terminal
    assert demo.transition(path, occ, "waive", reason="late", expect=409)["code"] == "invalid_transition"
    demo.as_("po1")
    inbox = demo.get("/notifications", page_size=100)["items"]
    assert any("Evidence accepted" in n["title"] for n in inbox)


def test_waived_occurrences_are_excluded_from_acceptance_rate(demo: Demo):
    occ = one_time(demo, "2026-12-14")
    demo.as_("mgr1")
    before = metric(demo.get("/dashboard"), "acceptance_rate")
    r = demo.transition(f"/obligation-occurrences/{occ['id']}", occ, "waive", expect=422)
    assert "reason" in r["field_errors"]
    occ = demo.transition(f"/obligation-occurrences/{occ['id']}", occ, "waive", reason="Site closed for the season")
    assert occ["status"] == "waived"
    after = metric(demo.get("/dashboard"), "acceptance_rate")
    assert after["denominator"] == before["denominator"] - 1
    assert after["numerator"] == before["numerator"]
    assert occ["code"] not in demo.codes("obligation-occurrences", status="overdue")
