from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import Demo

IMPACTS = {
    "impact_people": "Supervisors and crews in Field Operations.",
    "impact_processes": "Pre-task briefing record moves to a tablet form.",
    "impact_documentation": "PRC-001 needs a revision.",
    "impact_training": "15-minute toolbox talk for supervisors.",
    "impact_safety_environment": "No new hazards; improves record completeness.",
    "risk_summary": "Tablet availability on remote sites.",
    "implementation_plan": "Pilot at two sites, then roll out.",
    "success_criteria": "95% of briefings recorded on the day.",
    "effectiveness_review_plan": "Compare completion rates after 60 days.",
}


def create_change(demo: Demo) -> dict:
    prc = demo.find("documents", "PRC-001")
    demo.as_("po1")
    return demo.post(
        "/changes",
        {
            "title": "Digital ladder inspection log",
            "owner_id": demo.ids["po1"],
            "department_id": demo.depts["FOPS"],
            "reason": "Paper logs are often incomplete.",
            "current_state": "Paper log kept in site trailer.",
            "proposed_state": "Tablet-based log with required fields.",
            "affected_document_ids": [prc["id"]],
            "documents_requiring_revision": [prc["id"]],
            "affected_department_ids": [demo.depts["FOPS"]],
        },
        expect=201,
    )


def review_of_change(demo: Demo, change_id: str) -> dict:
    detail = demo.get(f"/changes/{change_id}")
    latest = max(detail["reviews"], key=lambda r: r["round_number"])
    return demo.get(f"/reviews/{latest['id']}")


def test_change_lifecycle_with_closure_gates(demo: Demo, db):
    change = create_change(demo)
    cid = change["id"]
    assert change["status"] == "draft" and change["code"].startswith("CHG-")
    assert change["versions"][0]["affected_documents"][0]["requires_revision"] is True
    change = demo.transition(f"/changes/{cid}", change, "submit")
    assert change["status"] == "submitted"
    # proposers cannot assess their own change
    assert demo.transition(f"/changes/{cid}", change, "begin_assessment", expect=403)["code"] == "forbidden"

    demo.as_("coord1")
    change = demo.transition(f"/changes/{cid}", change, "begin_assessment")
    r = demo.transition(
        f"/changes/{cid}",
        change,
        "send_for_review",
        final_approver_id=demo.ids["mgr1"],
        reviewer_ids=[demo.ids["rev1"]],
        expect=422,
    )
    assert {"impact_people", "success_criteria"} <= set(r["field_errors"])
    change = demo.patch(f"/changes/{cid}", {"expected_version": change["version"], **IMPACTS})
    r = demo.transition(
        f"/changes/{cid}",
        change,
        "send_for_review",
        final_approver_id=demo.ids["po1"],
        reviewer_ids=[demo.ids["rev1"]],
        expect=403,
    )
    assert r["code"] == "self_approval_forbidden"
    change = demo.transition(
        f"/changes/{cid}",
        change,
        "send_for_review",
        final_approver_id=demo.ids["mgr1"],
        reviewer_ids=[demo.ids["rev1"]],
    )
    assert change["status"] == "stakeholder_review"
    frozen = change["versions"][0]
    assert frozen["frozen_at"]
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE change_versions SET reason = 'tampered' WHERE id = :id"), {"id": frozen["id"]})
    db.rollback()
    r = demo.request("PATCH", f"/changes/{cid}", json={"expected_version": change["version"], "reason": "late edit"})
    assert r.status_code == 409

    review_id = review_of_change(demo, cid)["id"]
    demo.as_("rev1")  # stakeholder reviewers see the proposal through their review assignment
    assert demo.request("GET", f"/changes/{cid}").status_code in (403, 404)
    review = demo.get(f"/reviews/{review_id}")
    assert review["change_version"]["impact_people"] == IMPACTS["impact_people"]
    demo.post(
        f"/reviews/{review['id']}/decisions", {"decision": "approve", "content_hash": review["target_content_hash"]}
    )
    demo.as_("mgr1")
    demo.post(
        f"/reviews/{review['id']}/decisions", {"decision": "approve", "content_hash": review["target_content_hash"]}
    )
    change = demo.get(f"/changes/{cid}")
    assert change["status"] == "approved" and change["approved_at"]

    demo.as_("po1")
    r = demo.transition(f"/changes/{cid}", change, "start_implementation", expect=422)
    assert "actions" in r["field_errors"]
    change = demo.transition(
        f"/changes/{cid}",
        change,
        "start_implementation",
        actions=[
            {
                "title": "Configure tablet form",
                "assignee_id": demo.ids["po1"],
                "due_date": "2027-01-22",
                "completion_criteria": "Form live on pilot tablets",
            }
        ],
    )
    assert change["status"] == "implementation" and len(change["actions"]) == 1
    linked = change["versions"][0]["affected_documents"][0]
    assert linked["linked_revision_status"] == "draft"
    change = demo.transition(
        f"/changes/{cid}", change, "begin_effectiveness_review", effectiveness_due_date="2027-03-01"
    )

    demo.as_("mgr1")
    r = demo.transition(f"/changes/{cid}", change, "close", expect=409)
    assert r["code"] == "closure_blocked"
    blockers = " ".join(r["details"]["blockers"])
    assert "Effectiveness" in blockers and "must be verified" in blockers and "document revision" in blockers

    demo.as_("po1")
    r = demo.transition(
        f"/changes/{cid}", change, "record_effectiveness", effectiveness_result="Completion up", expect=422
    )
    assert "effectiveness_outcome" in r["field_errors"]
    change = demo.transition(
        f"/changes/{cid}",
        change,
        "record_effectiveness",
        effectiveness_result="Pilot sites recorded 97% of briefings on the day (fictional).",
        effectiveness_outcome="effective",
    )
    assert demo.transition(f"/changes/{cid}", change, "close", expect=403)["code"] == "forbidden"

    # complete the implementation action with independent verification
    action = demo.get(f"/actions/{change['actions'][0]['id']}")
    action = demo.transition(
        f"/actions/{action['id']}",
        action,
        "submit",
        completion_summary="Form configured",
        evidence_reference="DMS-1 (fictional)",
    )
    demo.as_("coord1")
    demo.transition(f"/actions/{action['id']}", action, "verify")

    demo.as_("mgr1")
    change = demo.get(f"/changes/{cid}")
    assert change["closure"]["required_actions_verified"] == 1
    r = demo.transition(f"/changes/{cid}", change, "close", expect=409)
    assert r["details"]["blockers"] == [b for b in r["details"]["blockers"] if "document revision" in b]
    change = demo.transition(
        f"/changes/{cid}",
        change,
        "close",
        closure_exception_rationale="PRC-001 revision deferred to the annual review cycle; tracked separately.",
    )
    assert change["status"] == "closed" and change["closed_at"]
    actions = [e["action"] for e in demo.get(f"/audit/change_request/{cid}")]
    assert "transition:close" in actions or "closure" in actions


def test_seeded_change_is_blocked_by_incomplete_action(demo: Demo):
    change = demo.find("changes", "CHG-005")
    assert change["status"] == "effectiveness_review"
    assert change["closure"]["ready"] is False
    demo.as_("mgr2")
    r = demo.transition(f"/changes/{change['id']}", change, "close", expect=409)
    assert r["code"] == "closure_blocked"
    assert any("must be verified" in b for b in r["details"]["blockers"])


def test_change_submit_requires_core_fields_and_reject_requires_manager(demo: Demo):
    demo.as_("po1")
    change = demo.post(
        "/changes",
        {"title": "Empty proposal", "owner_id": demo.ids["po1"], "department_id": demo.depts["FOPS"]},
        expect=201,
    )
    r = demo.transition(f"/changes/{change['id']}", change, "submit", expect=422)
    assert {"reason", "current_state", "proposed_state"} <= set(r["field_errors"])
    seeded = demo.find("changes", "CHG-002")
    demo.as_("coord1")
    seeded = demo.transition(f"/changes/{seeded['id']}", seeded, "begin_assessment")
    assert demo.transition(f"/changes/{seeded['id']}", seeded, "reject", reason="No", expect=403)["code"] == "forbidden"
    demo.as_("mgr1")
    rejected = demo.transition(f"/changes/{seeded['id']}", seeded, "reject", reason="Duplicate of CHG-003")
    assert rejected["status"] == "rejected"


# ---- improvements -----------------------------------------------------------------------------------
def create_improvement(demo: Demo) -> dict:
    demo.as_("po1")
    return demo.post(
        "/improvements",
        {
            "title": "Reduce incomplete ladder logs",
            "problem_statement": "Many logs miss the inspector signature (fictional).",
            "department_id": demo.depts["FOPS"],
            "owner_id": demo.ids["po1"],
            "metric_name": "Complete ladder logs",
            "metric_definition": "Logs with all required fields / logs reviewed",
            "baseline_value": "62.5",
            "unit": "% of logs",
            "baseline_period_start": "2026-07-01",
            "baseline_period_end": "2026-09-30",
            "target_value": "90",
            "target_unit": "% of logs",
            "intervention": "Digital log with required fields",
            "target_review_date": "2027-03-31",
        },
        expect=201,
    )


def test_improvement_measurement_consistency_and_completion(demo: Demo):
    imp = create_improvement(demo)
    iid = imp["id"]
    assert demo.transition(f"/improvements/{iid}", imp, "approve", expect=403)["code"] == "forbidden"
    demo.as_("mgr2")
    imp = demo.transition(f"/improvements/{iid}", imp, "approve")
    demo.as_("po1")
    imp = demo.transition(f"/improvements/{iid}", imp, "start")
    assert imp["status"] == "implementing"
    good = {
        "value": "84",
        "unit": "% of logs",
        "period_start": "2026-10-01",
        "period_end": "2026-12-31",
        "evidence": "Log audit sample",
    }
    r = demo.request("POST", f"/improvements/{iid}/measurements", json={**good, "unit": "logs"})
    assert r.status_code == 422 and "unit" in r.json()["field_errors"]
    r = demo.request("POST", f"/improvements/{iid}/measurements", json={**good, "period_end": "2026-10-31"})
    assert r.status_code == 422 and "period_end" in r.json()["field_errors"]
    r = demo.request("POST", f"/improvements/{iid}/measurements", json={**good, "period_start": "2026-09-15"})
    assert r.status_code == 422
    r = demo.transition(f"/improvements/{iid}", imp, "begin_effectiveness_review", expect=422)
    assert "measurements" in r["field_errors"]
    imp = demo.post(f"/improvements/{iid}/measurements", {**good, "unit": "% OF LOGS"}, expect=201)
    assert imp["measurements"][0]["unit"] == "% of logs"
    imp = demo.transition(f"/improvements/{iid}", imp, "begin_effectiveness_review")
    demo.as_("mgr2")
    r = demo.transition(f"/improvements/{iid}", imp, "complete", expect=422)
    assert "lessons_learned" in r["field_errors"]
    imp = demo.transition(
        f"/improvements/{iid}", imp, "complete", lessons_learned="Required fields drove completeness."
    )
    assert imp["status"] == "completed"
    r = demo.request("PATCH", f"/improvements/{iid}", json={"expected_version": imp["version"], "title": "Edit done"})
    assert r.status_code == 409


def test_improvement_completion_blocked_by_open_required_action(demo: Demo):
    imp = create_improvement(demo)
    iid = imp["id"]
    demo.as_("mgr2")
    imp = demo.transition(f"/improvements/{iid}", imp, "approve")
    demo.as_("po1")
    imp = demo.transition(f"/improvements/{iid}", imp, "start")
    demo.post(
        "/actions",
        {
            "title": "Train crews on the digital log",
            "source_type": "improvement",
            "source_id": iid,
            "assignee_id": demo.ids["po1"],
            "due_date": "2027-01-30",
            "completion_criteria": "All crews trained",
        },
        expect=201,
    )
    imp = demo.post(
        f"/improvements/{iid}/measurements",
        {
            "value": "80",
            "unit": "% of logs",
            "period_start": "2026-10-01",
            "period_end": "2026-12-31",
            "evidence": "Audit",
        },
        expect=201,
    )
    imp = demo.transition(f"/improvements/{iid}", imp, "begin_effectiveness_review")
    demo.as_("mgr1")
    r = demo.transition(f"/improvements/{iid}", imp, "complete", lessons_learned="n/a", expect=409)
    assert r["code"] == "closure_blocked"
