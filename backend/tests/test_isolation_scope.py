from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from tests.conftest import Demo

COLLECTIONS = [
    "programs",
    "obligations",
    "obligation-occurrences",
    "documents",
    "reviews",
    "committees",
    "meetings",
    "actions",
    "changes",
    "improvements",
]
AUDIT_TYPES = {
    "programs": "program",
    "obligations": "obligation",
    "obligation-occurrences": "obligation_occurrence",
    "documents": "document",
    "reviews": "review_request",
    "committees": "committee",
    "meetings": "meeting",
    "actions": "action",
    "changes": "change_request",
    "improvements": "improvement",
}


@pytest.fixture
def two(new_demo) -> tuple[Demo, Demo]:
    return new_demo(), new_demo()


def test_workspaces_are_isolated_for_every_core_resource(two):
    a, b = two
    assert a.workspace_id != b.workspace_id
    for coll in COLLECTIONS:
        a_items = a.get(f"/{coll}", page_size=100)["items"]
        b_ids = {i["id"] for i in b.get(f"/{coll}", page_size=100)["items"]}
        assert a_items, coll
        assert not ({i["id"] for i in a_items} & b_ids), coll
        target = a_items[0]["id"]
        r = b.request("GET", f"/{coll}/{target}")
        assert r.status_code == 404, (coll, r.text)
        r = b.request("GET", f"/audit/{AUDIT_TYPES[coll]}/{target}")
        assert r.status_code == 404, (coll, r.text)


def test_cannot_mutate_records_of_another_workspace(two):
    a, b = two
    action = a.get("/actions", page_size=1, status="open")["items"][0]
    r = b.request("POST", f"/actions/{action['id']}/transitions", json={"transition": "start", "expected_version": 1})
    assert r.status_code == 404
    program = a.get("/programs", page_size=1)["items"][0]
    r = b.request("PATCH", f"/programs/{program['id']}", json={"expected_version": program["version"], "name": "x y"})
    assert r.status_code == 404
    # referencing another workspace's department or user in a create is rejected
    r = b.request(
        "POST", "/programs", json={"name": "Cross ref", "category": "other", "department_id": a.depts["FOPS"]}
    )
    assert r.status_code == 422
    r = b.request(
        "POST",
        "/programs",
        json={"name": "Cross ref", "category": "other", "department_id": b.depts["FOPS"], "owner_id": a.ids["po1"]},
    )
    assert r.status_code == 422


def test_exports_search_and_notifications_are_workspace_scoped(two):
    a, b = two
    marker = "Isolation marker program zq"
    a.post("/programs", {"name": marker, "category": "other", "department_id": a.depts["CHSE"]}, expect=201)

    def program_names(demo: Demo) -> set[str]:
        resp = demo.request("GET", "/exports/management-workbook")
        assert resp.status_code == 200
        ws = load_workbook(io.BytesIO(resp.content))["Programs"]
        return {row[1] for row in ws.iter_rows(min_row=2, values_only=True)}

    assert marker in program_names(a)
    assert marker not in program_names(b)
    assert any(r["title"] == marker for r in a.get("/search", q="Isolation marker")["results"])
    assert b.get("/search", q="Isolation marker")["results"] == []
    a_notes = {n["id"] for n in a.get("/notifications", page_size=100)["items"]}
    b_notes = {n["id"] for n in b.get("/notifications", page_size=100)["items"]}
    assert not a_notes & b_notes
    if a_notes:
        r = b.request("POST", f"/notifications/{next(iter(a_notes))}/read")
        assert r.status_code == 404


def test_persona_switch_cannot_target_other_workspace_user(two):
    a, b = two
    r = b.request("POST", "/demo/persona", json={"user_id": a.ids["po1"]})
    assert r.status_code == 404


def test_department_scope_hides_out_of_scope_records(demo: Demo):
    lnd_program = demo.find("programs", "PRG-003")  # Landscaping department, as manager
    lnd_doc = demo.find("documents", "GDL-002")
    demo.as_("po1")  # Field Ops + Corporate HSE only
    assert demo.request("GET", f"/programs/{lnd_program['id']}").status_code == 404
    assert demo.request("GET", f"/documents/{lnd_doc['id']}").status_code == 404
    assert demo.request("GET", f"/audit/program/{lnd_program['id']}").status_code == 404
    depts = {p["department"]["code"] for p in demo.get("/programs", page_size=100)["items"]}
    assert depts <= {"FOPS", "CHSE"}
    assert {a["department"]["code"] for a in demo.get("/actions", page_size=100)["items"]} <= {"FOPS", "CHSE"}
    assert all(r["code"] != "PRG-003" for r in demo.get("/search", q="Orientation")["results"])
    r = demo.request("GET", "/dashboard", params={"department_id": demo.depts["LND"]})
    assert r.status_code == 403
    r = demo.request("GET", "/dashboard", params={"program_id": lnd_program["id"]})
    assert r.status_code == 404
    r = demo.request("GET", "/exports/management-workbook", params={"department_id": demo.depts["LND"]})
    assert r.status_code == 403


def test_out_of_scope_department_rejected_on_create(demo: Demo):
    demo.as_("po1")
    r = demo.request(
        "POST", "/programs", json={"name": "Out of scope", "category": "other", "department_id": demo.depts["LND"]}
    )
    assert r.status_code in (403, 422)


def test_viewer_is_read_only_and_cannot_see_drafts(demo: Demo):
    draft_doc = demo.find("documents", "CHK-002")
    effective_doc = demo.find("documents", "PRC-001")
    draft_program = demo.find("programs", "PRG-007")
    demo.as_("viewer")
    assert demo.request("GET", f"/documents/{draft_doc['id']}").status_code == 404
    assert demo.request("GET", f"/programs/{draft_program['id']}").status_code == 404
    doc = demo.get(f"/documents/{effective_doc['id']}")
    assert all(r["status"] in ("effective", "superseded") for r in doc["revisions"])
    assert demo.request("GET", "/obligations").status_code == 403
    assert demo.request("GET", "/actions").status_code == 403
    assert demo.request("GET", "/exports/management-workbook").status_code == 403
    for path, body in [
        ("/programs", {"name": "Viewer try", "category": "other", "department_id": demo.depts["FOPS"]}),
        ("/notifications/read-all", None),
    ]:
        r = demo.request("POST", path, json=body)
        if path == "/programs":
            assert r.status_code == 403
        else:
            assert r.status_code == 200  # own inbox housekeeping is allowed
    assert demo.get("/dashboard")["metrics"]


def test_reviewer_sees_only_assigned_or_scoped_reviews(demo: Demo):
    demo.as_("rev2")  # LND/ENV/CHSE
    titles = [r["title"] for r in demo.get("/reviews", page_size=100)["items"]]
    assert titles
    assert not any(t.startswith(("PRC-001", "CHK-001")) for t in titles)  # Field Ops documents


def test_admin_endpoints_require_demo_admin(demo: Demo):
    assert demo.request("GET", "/admin/users").status_code == 403
    assert demo.request("POST", "/demo/run-jobs").status_code == 403
    demo.as_("admin")
    users = demo.get("/admin/users")
    assert len(users) == 10
    created = demo.post(
        "/admin/users",
        {
            "display_name": "Alex Sample",
            "job_title": "Site Coordinator",
            "role": "stakeholder_reviewer",
            "department_id": demo.depts["ENV"],
        },
        expect=201,
    )
    assert created["username"] == "alex.sample"
    # the admin cannot demote themselves
    r = demo.request("PATCH", f"/admin/users/{demo.ids['admin']}", json={"role": "viewer"})
    assert r.status_code == 422
    out = demo.post("/demo/run-jobs")
    assert set(out) == {"occurrences_created", "notifications_created"}


def test_audit_search_requires_manager_and_is_scoped(demo: Demo):
    events = demo.get("/audit", page_size=100)
    assert events["total"] > 0
    demo.as_("coord1")
    assert demo.request("GET", "/audit").status_code == 403
