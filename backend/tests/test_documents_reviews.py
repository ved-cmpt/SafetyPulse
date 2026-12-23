from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import DocumentRevision
from app.models.enums import RevisionStatus
from tests.conftest import Demo

BODY_V1 = "# Ladder Use Procedure\n\nFICTIONAL DEMO CONTENT.\n\n1. Inspect the ladder.\n2. Set up on firm ground.\n"
BODY_V2 = "# Ladder Use Procedure\n\nFICTIONAL DEMO CONTENT.\n\n1. Inspect the ladder before each use.\n2. Set up on firm ground.\n3. Maintain three points of contact.\n"


def create_doc(demo: Demo) -> dict:
    demo.as_("po1")
    return demo.post(
        "/documents",
        {
            "title": "Ladder Use Procedure",
            "doc_type": "procedure",
            "department_id": demo.depts["FOPS"],
            "owner_id": demo.ids["po1"],
            "body_markdown": BODY_V1,
        },
        expect=201,
    )


def submit(demo: Demo, rev: dict, **extra) -> dict:
    body = {"reviewer_ids": [demo.ids["rev1"]], "final_approver_id": demo.ids["mgr1"], "due_date": "2027-01-08"}
    return demo.transition(f"/document-revisions/{rev['id']}", rev, "submit", **{**body, **extra})


def review_for(demo: Demo, rev_id: str) -> dict:
    items = demo.get("/reviews", page_size=100)["items"]
    matches = [r for r in items if r["document_revision_id"] == rev_id]
    latest = max(matches, key=lambda r: r["round_number"])
    return demo.get(f"/reviews/{latest['id']}")


def decide(demo: Demo, review: dict, decision: str, *, content_hash: str | None = None, expect: int = 200, **kw):
    body = {"decision": decision, "content_hash": content_hash or review["target_content_hash"], **kw}
    return demo.post(f"/reviews/{review['id']}/decisions", body, expect=expect)


def approve_and_publish(demo: Demo, rev: dict) -> dict:
    rev = submit(demo, rev)
    demo.as_("rev1")
    decide(demo, review_for(demo, rev["id"]), "approve")
    demo.as_("mgr1")
    decide(demo, review_for(demo, rev["id"]), "approve")
    demo.as_("coord1")
    rev = demo.get(f"/document-revisions/{rev['id']}")
    assert rev["status"] == "approved"
    return demo.transition(f"/document-revisions/{rev['id']}", rev, "publish")


def test_revision_rejection_resubmission_and_publication(demo: Demo, db):
    doc = create_doc(demo)
    assert doc["status"] == "draft" and doc["code"].startswith("PRC-")
    rev = demo.get(f"/document-revisions/{doc['open_revision']['id']}")
    assert rev["status"] == "draft" and rev["version_label"]
    # the author cannot be their own reviewer
    r = demo.request(
        "POST",
        f"/document-revisions/{rev['id']}/transitions",
        json={
            "transition": "submit",
            "expected_version": rev["version"],
            "reviewer_ids": [demo.ids["po1"]],
            "final_approver_id": demo.ids["mgr1"],
        },
    )
    assert r.status_code in (403, 422)
    rev = submit(demo, rev)
    assert rev["status"] == "in_review"
    # drafts in review are immutable
    r = demo.request(
        "PATCH", f"/document-revisions/{rev['id']}", json={"expected_version": rev["version"], "body_markdown": "x"}
    )
    assert r.status_code == 409 and r.json()["code"] == "read_only"

    demo.as_("rev1")
    review = review_for(demo, rev["id"])
    assert review["awaiting_me"] is True and review["document_revision"]["body_markdown"] == BODY_V1
    assert any(r["id"] == review["id"] for r in demo.get("/reviews", status="awaiting_me")["items"])
    r = decide(demo, review, "request_changes", expect=422)
    assert "comment" in r["field_errors"]
    decide(demo, review, "request_changes", comment="Add the three points of contact rule.")
    r = decide(demo, review, "approve", expect=409)
    assert r["code"] in ("review_closed", "already_decided")
    round1_hash = review["target_content_hash"]

    demo.as_("po1")
    rev = demo.get(f"/document-revisions/{rev['id']}")
    assert rev["status"] == "changes_requested"
    rev = demo.patch(f"/document-revisions/{rev['id']}", {"expected_version": rev["version"], "body_markdown": BODY_V2})
    assert rev["content_hash"] != round1_hash
    rev = submit(demo, rev)

    demo.as_("rev1")
    review2 = review_for(demo, rev["id"])
    assert review2["round_number"] == 2 and len(review2["previous_rounds"]) == 1
    # an approval recorded against the old content is rejected
    r = decide(demo, review2, "approve", content_hash=round1_hash, expect=409)
    assert r["code"] == "stale_version"

    demo.as_("mgr1")
    r = decide(demo, review2, "approve", expect=409)
    assert r["code"] == "final_approval_blocked"
    demo.as_("rev1")
    decide(demo, review2, "approve", comment="Looks good")
    demo.as_("mgr1")
    review2 = decide(demo, review2, "approve")
    assert review2["status"] == "approved"

    demo.as_("po1")
    rev = demo.get(f"/document-revisions/{rev['id']}")
    assert rev["status"] == "approved"
    assert demo.transition(f"/document-revisions/{rev['id']}", rev, "publish", expect=403)["code"] == "forbidden"
    demo.as_("coord1")
    published = demo.transition(f"/document-revisions/{rev['id']}", rev, "publish")
    assert published["status"] == "effective" and published["effective_date"] == "2026-12-15"
    doc = demo.get(f"/documents/{doc['id']}")
    assert doc["status"] == "effective" and doc["effective_revision"]["id"] == rev["id"]
    actions = [e["action"] for e in demo.get(f"/audit/document/{doc['id']}")]
    assert "publication" in actions and "changes_requested" in [
        e["action"] for e in demo.get(f"/audit/review_request/{review['id']}")
    ]
    # published content is immutable through the API ...
    r = demo.request(
        "PATCH",
        f"/document-revisions/{rev['id']}",
        json={"expected_version": published["version"], "body_markdown": "x"},
    )
    assert r.status_code == 409
    # ... and in the database
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE document_revisions SET body_markdown = 'tampered' WHERE id = :id"), {"id": rev["id"]})
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM document_revisions WHERE id = :id"), {"id": rev["id"]})
    db.rollback()


def test_new_revision_supersedes_previous_and_diff(demo: Demo, db):
    doc = create_doc(demo)
    rev1 = approve_and_publish(demo, demo.get(f"/document-revisions/{doc['open_revision']['id']}"))
    demo.as_("po1")
    rev2 = demo.post(
        f"/documents/{doc['id']}/revisions",
        {"change_summary": "Add contact rule", "body_markdown": BODY_V2},
        expect=201,
    )
    assert rev2["revision_number"] == 2 and rev2["supersedes_id"] == rev1["id"]
    r = demo.request("POST", f"/documents/{doc['id']}/revisions", json={"change_summary": "Another"})
    assert r.status_code == 409 and r.json()["code"] == "open_revision_exists"
    # the effective revision stays effective while revision 2 is drafted
    assert demo.get(f"/documents/{doc['id']}")["effective_revision"]["id"] == rev1["id"]
    rev2 = approve_and_publish(demo, rev2)
    assert rev2["status"] == "effective"
    assert demo.get(f"/document-revisions/{rev1['id']}")["status"] == "superseded"
    effective = db.scalar(
        select(func.count())
        .select_from(DocumentRevision)
        .where(DocumentRevision.document_id == doc["id"], DocumentRevision.status == RevisionStatus.EFFECTIVE)
    )
    assert effective == 1
    v1 = demo.get(f"/documents/{doc['id']}/versions/1")
    assert v1["body_markdown"] == BODY_V1
    diff = demo.get(f"/documents/{doc['id']}/diff", from_version=1, to_version=2)
    kinds = {line["kind"] for line in diff["lines"]}
    assert {"insert", "delete", "equal"} <= kinds
    inserted = [line["text"] for line in diff["lines"] if line["kind"] == "insert"]
    assert "3. Maintain three points of contact." in inserted
    # the database refuses a second effective revision for one document
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE document_revisions SET status = 'effective' WHERE id = :id"), {"id": rev1["id"]})
        db.flush()
    db.rollback()


def test_concurrent_publication_only_succeeds_once(demo: Demo, app):
    doc = create_doc(demo)
    rev = demo.get(f"/document-revisions/{doc['open_revision']['id']}")
    rev = submit(demo, rev)
    demo.as_("rev1")
    decide(demo, review_for(demo, rev["id"]), "approve")
    demo.as_("mgr1")
    decide(demo, review_for(demo, rev["id"]), "approve")
    demo.as_("coord1")
    rev = demo.get(f"/document-revisions/{rev['id']}")
    results: list[int] = []
    barrier = threading.Barrier(2)

    def publish() -> None:
        client = TestClient(app)
        client.cookies.update(demo.client.cookies)
        barrier.wait()
        resp = client.post(
            f"/api/v1/document-revisions/{rev['id']}/transitions",
            json={"transition": "publish", "expected_version": rev["version"]},
            headers={"X-CSRF-Token": demo.csrf},
        )
        results.append(resp.status_code)

    threads = [threading.Thread(target=publish) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409]
    doc = demo.get(f"/documents/{doc['id']}")
    assert doc["status"] == "effective"
    pubs = [
        e
        for e in demo.get(f"/audit/document/{doc['id']}")
        if e["action"] == "publication" and e["resource_type"] == "document_revision"
    ]
    assert len(pubs) == 1


def test_withdraw_requires_reason_and_cancels_open_review(demo: Demo):
    doc = create_doc(demo)
    rev = submit(demo, demo.get(f"/document-revisions/{doc['open_revision']['id']}"))
    r = demo.transition(f"/document-revisions/{rev['id']}", rev, "withdraw", expect=422)
    assert "reason" in r["field_errors"]
    rev = demo.transition(f"/document-revisions/{rev['id']}", rev, "withdraw", reason="Superseded by a new approach")
    assert rev["status"] == "withdrawn"
    demo.as_("rev1")
    review = review_for(demo, rev["id"])
    assert review["status"] == "canceled"
    assert decide(demo, review, "approve", expect=409)["code"] == "review_closed"


def test_consulted_reviewer_can_comment_but_not_decide(demo: Demo):
    doc = create_doc(demo)
    rev = submit(
        demo,
        demo.get(f"/document-revisions/{doc['open_revision']['id']}"),
        consulted_ids=[demo.ids["coord2"]],
    )
    demo.as_("coord2")
    review = review_for(demo, rev["id"])
    demo.post(f"/reviews/{review['id']}/comments", {"body": "Consider adding a diagram."}, expect=201)
    assert decide(demo, review, "approve", expect=403)["code"] == "forbidden"
    demo.as_("rev2")  # not assigned
    r = demo.request(
        "POST",
        f"/reviews/{review['id']}/decisions",
        json={"decision": "approve", "content_hash": review["target_content_hash"]},
    )
    assert r.status_code in (403, 404)


def test_document_review_notifications_are_sent_to_reviewers(demo: Demo):
    doc = create_doc(demo)
    submit(demo, demo.get(f"/document-revisions/{doc['open_revision']['id']}"))
    demo.as_("rev1")
    titles = [n["title"] for n in demo.get("/notifications", unread=True, page_size=100)["items"]]
    assert any("Ladder Use Procedure" in t for t in titles)
    note = demo.get("/notifications", unread=True, page_size=1)["items"][0]
    demo.post(f"/notifications/{note['id']}/read")
    assert demo.get("/notifications", page_size=100, unread=True)["total"] < len(titles)
