from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import Demo


def held_meeting(demo: Demo) -> dict:
    meeting = demo.find("meetings", "MTG-005")
    assert meeting["status"] == "held"
    return meeting


def test_committee_decision_action_and_minutes_lifecycle(demo: Demo, db):
    demo.as_("coord1")
    meeting = held_meeting(demo)
    mid = meeting["id"]
    meeting = demo.patch(
        f"/meetings/{mid}",
        {
            "expected_version": meeting["version"],
            "attendance": [{"user_id": a["user"]["id"], "status": "present"} for a in meeting["attendees"]],
        },
    )
    assert all(a["status"] == "present" for a in meeting["attendees"])
    meeting = demo.post(f"/meetings/{mid}/minutes", {"body_markdown": "## Minutes\n\nFictional discussion notes."})
    assert meeting["status"] == "minutes_draft"
    meeting = demo.post(
        f"/meetings/{mid}/decisions",
        {
            "decision_text": "Add ladder checks to the weekly walkthrough.",
            "actions": [
                {
                    "title": "Update walkthrough checklist with ladder checks",
                    "assignee_id": demo.ids["po1"],
                    "due_date": "2027-01-20",
                    "completion_criteria": "Checklist revision published to crews",
                }
            ],
        },
        expect=201,
    )
    decision = meeting["decisions"][-1]
    assert decision["actions"], "decision should create a linked action"
    action_id = decision["actions"][0]["id"]
    action = demo.get(f"/actions/{action_id}")
    assert action["source_type"] == "meeting_decision" and action["status"] == "open"

    # the minutes author cannot review their own minutes
    r = demo.transition(f"/meetings/{mid}", meeting, "review", approve=True, expect=403)
    assert r["code"] == "self_approval_forbidden"
    demo.as_("mgr1")
    meeting = demo.get(f"/meetings/{mid}")
    r = demo.transition(f"/meetings/{mid}", meeting, "finalize", expect=409)  # must be reviewed first
    assert r["code"] == "invalid_transition"
    meeting = demo.transition(f"/meetings/{mid}", meeting, "review", approve=True)
    assert meeting["status"] == "reviewed"
    meeting = demo.transition(f"/meetings/{mid}", meeting, "finalize")
    assert meeting["status"] == "finalized" and meeting["finalized_by"]["id"] == demo.ids["mgr1"]
    minutes_id = meeting["minutes"][0]["id"]
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE minutes_revisions SET body_markdown = 'tampered' WHERE id = :id"), {"id": minutes_id})
    db.rollback()

    # finalized minutes can only change through a reasoned amendment that keeps history
    demo.as_("coord1")
    r = demo.request("POST", f"/meetings/{mid}/minutes", json={"body_markdown": "## Minutes\n\nCorrected."})
    assert r.status_code == 422 and "amendment_reason" in r.json()["field_errors"]
    meeting = demo.post(
        f"/meetings/{mid}/minutes",
        {"body_markdown": "## Minutes\n\nCorrected attendance note.", "amendment_reason": "Attendance correction"},
    )
    assert meeting["status"] == "minutes_draft"
    demo.as_("mgr1")
    meeting = demo.transition(f"/meetings/{mid}", demo.get(f"/meetings/{mid}"), "review", approve=True)
    meeting = demo.transition(f"/meetings/{mid}", meeting, "finalize")
    statuses = {m["revision_number"]: m["status"] for m in meeting["minutes"]}
    assert statuses == {1: "superseded", 2: "finalized"}
    assert meeting["minutes"][0]["amendment_reason"] == "Attendance correction"
    assert "minutes_amendment" in [e["action"] for e in demo.get(f"/audit/meeting/{mid}")]

    # follow-up action: assignee completes, an independent verifier closes it
    demo.as_("po1")
    action = demo.transition(f"/actions/{action_id}", action, "start")
    r = demo.transition(f"/actions/{action_id}", action, "submit", expect=422)
    assert "completion_summary" in r["field_errors"]
    action = demo.transition(
        f"/actions/{action_id}",
        action,
        "submit",
        completion_summary="Checklist v3 issued",
        evidence_reference="DMS-1 (fictional)",
    )
    assert action["status"] == "submitted"
    assert demo.transition(f"/actions/{action_id}", action, "verify", expect=403)["code"] in (
        "forbidden",
        "self_approval_forbidden",
    )
    demo.as_("coord1")
    r = demo.transition(f"/actions/{action_id}", action, "reject", expect=422)
    assert "reason" in r["field_errors"]
    action = demo.transition(f"/actions/{action_id}", action, "reject", reason="Attach the crew sign-off sheet")
    assert action["status"] == "in_progress"
    demo.as_("po1")
    action = demo.transition(
        f"/actions/{action_id}",
        action,
        "submit",
        completion_summary="Sign-off sheet attached",
        evidence_reference="DMS-1 (fictional)",
    )
    demo.as_("coord1")
    action = demo.transition(f"/actions/{action_id}", action, "verify")
    assert action["status"] == "verified" and action["verified_by"]["id"] == demo.ids["coord1"]
    kinds = [e["to_status"] for e in action["events"] if e.get("to_status")]
    assert kinds[-1] == "verified" and "in_progress" in kinds
    r = demo.patch(
        f"/actions/{action_id}", {"expected_version": action["version"], "title": "Edit after verify"}, expect=409
    )
    assert r["code"] == "read_only"
    report = demo.get("/reports/committee-follow-up")
    assert any(row["action"].startswith(action["code"]) for row in report["rows"])


def test_meeting_cannot_be_held_before_start_and_cancel_needs_reason(demo: Demo):
    demo.as_("coord1")
    committee = demo.find("committees", "COM-02")
    meeting = demo.post(
        "/meetings",
        {
            "committee_id": committee["id"],
            "title": "Field Operations Safety Committee - special session",
            "scheduled_start": "2027-01-12T16:00:00Z",
            "scheduled_end": "2027-01-12T17:00:00Z",
            "agenda": [{"title": "Ladder incidents trend (fictional)"}],
        },
        expect=201,
    )
    assert meeting["status"] == "planned" and len(meeting["agenda"]) == 1
    r = demo.transition(f"/meetings/{meeting['id']}", meeting, "mark_held", expect=409)
    assert r["code"] == "invalid_transition"
    r = demo.request("POST", f"/meetings/{meeting['id']}/minutes", json={"body_markdown": "too early"})
    assert r.status_code == 409
    r = demo.transition(f"/meetings/{meeting['id']}", meeting, "cancel", expect=422)
    assert "reason" in r["field_errors"]
    meeting = demo.transition(f"/meetings/{meeting['id']}", meeting, "cancel", reason="Rescheduled")
    assert meeting["status"] == "canceled"
    r = demo.request(
        "PATCH", f"/meetings/{meeting['id']}", json={"expected_version": meeting["version"], "title": "x y z"}
    )
    assert r.status_code == 409


def test_meeting_end_must_follow_start(demo: Demo):
    demo.as_("coord1")
    committee = demo.find("committees", "COM-02")
    r = demo.request(
        "POST",
        "/meetings",
        json={
            "committee_id": committee["id"],
            "title": "Backwards meeting",
            "scheduled_start": "2027-01-12T17:00:00Z",
            "scheduled_end": "2027-01-12T16:00:00Z",
        },
    )
    assert r.status_code == 422


def test_action_rules(demo: Demo):
    program = demo.find("programs", "PRG-001")
    occurrences = demo.get("/obligation-occurrences", program_id=program["id"], page_size=1)["items"]
    demo.as_("coord1")
    base = {
        "title": "Replace damaged ladder feet",
        "source_type": "obligation_occurrence",
        "source_id": occurrences[0]["id"],
        "assignee_id": demo.ids["po1"],
        "verifier_id": demo.ids["coord2"],
        "due_date": "2027-01-15",
        "completion_criteria": "Feet replaced and logged",
    }
    r = demo.request("POST", "/actions", json={**base, "verifier_id": demo.ids["po1"]})
    assert r.status_code == 422  # verifier must be independent of the assignee
    r = demo.request("POST", "/actions", json={**base, "due_date": "2026-12-01"})
    assert r.status_code == 422  # due date in the past
    r = demo.request("POST", "/actions", json={**base, "completion_criteria": "  "})
    assert r.status_code == 422
    action = demo.post("/actions", base, expect=201)
    assert action["code"].startswith("ACT-") and action["source"]["code"] == occurrences[0]["code"]
    aid = action["id"]
    r = demo.patch(f"/actions/{aid}", {"expected_version": action["version"], "due_date": "2027-02-15"}, expect=422)
    assert "change_reason" in r["field_errors"]
    action = demo.patch(
        f"/actions/{aid}",
        {"expected_version": action["version"], "due_date": "2027-02-15", "change_reason": "Supplier delay"},
    )
    assert action["due_date"] == "2027-02-15"
    assert any("Supplier delay" in (e["note"] or "") + str(e["details"] or "") for e in action["events"])
    # named verifier: another coordinator cannot verify; only the named verifier (or a manager)
    demo.as_("po1")
    action = demo.transition(
        f"/actions/{aid}", action, "submit", completion_summary="Done", evidence_reference="DMS-1 (fictional)"
    )
    demo.as_("coord1")
    assert demo.transition(f"/actions/{aid}", action, "verify", expect=403)["code"] == "forbidden"
    demo.as_("coord2")
    assert demo.transition(f"/actions/{aid}", action, "verify")["status"] == "verified"


def test_action_cancel_requires_manager_and_reason(demo: Demo):
    demo.as_("coord1")
    action = demo.get("/actions", status="open", page_size=1)["items"][0]
    assert demo.transition(f"/actions/{action['id']}", action, "cancel", reason="x", expect=403)["code"] == "forbidden"
    demo.as_("mgr2")
    r = demo.transition(f"/actions/{action['id']}", action, "cancel", expect=422)
    assert "reason" in r["field_errors"]
    action = demo.transition(f"/actions/{action['id']}", action, "cancel", reason="Duplicate of another action")
    assert action["status"] == "canceled"


def test_overdue_action_filter(demo: Demo):
    overdue = demo.get("/actions", status="overdue", page_size=100)["items"]
    assert overdue and all(a["is_overdue"] for a in overdue)
    dash = demo.get("/dashboard")
    m = next(x for x in dash["metrics"] if x["key"] == "actions_overdue")
    assert m["value"] == len(overdue)
