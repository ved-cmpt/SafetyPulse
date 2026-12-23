from __future__ import annotations

import uuid

from sqlalchemy import func, select, text

from app.models import DemoSession, DocumentRevision, Notification, ScheduledRun, Workspace
from app.models.enums import JobStatus
from app.services import jobs
from app.services import obligations as obligation_service
from tests.conftest import Demo, advance_clock


def notification_count(db, workspace_id) -> int:
    return db.scalar(select(func.count()).select_from(Notification).where(Notification.workspace_id == workspace_id))


def test_reminders_are_deduplicated(demo: Demo, db):
    # seeding already ran the reminder job once; it must not have created anything new since
    assert jobs.run_reminders(db, db.get(Workspace, uuid.UUID(demo.workspace_id))) == 0
    db.execute(text("DELETE FROM notifications WHERE workspace_id = :w"), {"w": demo.workspace_id})
    db.commit()
    summary = jobs.run_all(db, workspace_id=uuid.UUID(demo.workspace_id))
    assert summary["skipped"] is False and summary["workspaces"] == 1
    runs = {r["job"]: r for r in summary["runs"]}
    assert runs["reminders"]["status"] == "succeeded" and runs["reminders"]["result"] > 0
    first = notification_count(db, demo.workspace_id)
    again = jobs.run_all(db, workspace_id=uuid.UUID(demo.workspace_id))
    assert {r["job"]: r for r in again["runs"]}["reminders"]["result"] == 0
    assert notification_count(db, demo.workspace_id) == first
    # overdue reminders are addressed to the responsible people
    demo.as_("po1")
    titles = [n["title"] for n in demo.get("/notifications", page_size=100)["items"]]
    assert any("overdue" in t.lower() for t in titles)
    recorded = db.scalars(
        select(ScheduledRun).where(ScheduledRun.workspace_id == demo.workspace_id, ScheduledRun.job_name == "reminders")
    ).all()
    assert len(recorded) == 2 and all(r.status == JobStatus.SUCCEEDED for r in recorded)


def test_job_failure_is_recorded_and_other_jobs_continue(demo: Demo, db, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated recurrence failure")

    monkeypatch.setattr(obligation_service, "run_recurrence", boom)
    summary = jobs.run_all(db, workspace_id=uuid.UUID(demo.workspace_id))
    runs = {r["job"]: r for r in summary["runs"]}
    assert runs["recurrence"]["status"] == "failed"
    assert runs["reminders"]["status"] == "succeeded"
    failed = db.scalar(
        select(ScheduledRun).where(
            ScheduledRun.workspace_id == demo.workspace_id, ScheduledRun.status == JobStatus.FAILED
        )
    )
    assert failed is not None and "simulated recurrence failure" in failed.error
    demo.as_("admin")
    assert any(r["status"] == "failed" for r in demo.get("/admin/scheduler-runs"))


def test_scheduler_lock_prevents_overlapping_runs(demo: Demo, db):
    from app.db.session import session_factory

    with session_factory()() as other:
        assert other.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": jobs.GLOBAL_LOCK_KEY})
        summary = jobs.run_all(db, workspace_id=uuid.UUID(demo.workspace_id))
        assert summary["skipped"] is True
        other.rollback()
    db.rollback()
    assert jobs.run_all(db, workspace_id=uuid.UUID(demo.workspace_id))["skipped"] is False


def test_expired_demo_workspaces_are_purged(new_demo, db, settings):
    victim = new_demo()
    survivor = new_demo()
    ws_id = uuid.UUID(victim.workspace_id)
    published = db.scalar(
        select(func.count()).select_from(DocumentRevision).where(DocumentRevision.workspace_id == ws_id)
    )
    assert published > 0
    advance_clock(minutes=settings.demo_session_ttl - 5)
    survivor.get("/me")  # activity keeps the survivor's workspace alive
    advance_clock(minutes=10)
    removed = jobs.cleanup_expired(db)
    db.commit()
    assert removed >= 1
    assert db.get(Workspace, ws_id) is None
    assert (
        db.scalar(select(func.count()).select_from(DocumentRevision).where(DocumentRevision.workspace_id == ws_id)) == 0
    )
    assert db.scalar(select(func.count()).select_from(DemoSession).where(DemoSession.workspace_id == ws_id)) == 0
    assert db.get(Workspace, uuid.UUID(survivor.workspace_id)) is not None
    assert survivor.request("GET", "/me").status_code == 200
    assert victim.request("GET", "/me").status_code == 401


def test_occurrence_generation_is_idempotent_under_repeat(demo: Demo, db):
    ws = db.get(Workspace, uuid.UUID(demo.workspace_id))
    assert ws is not None
    first = obligation_service.run_recurrence(db, ws, horizon_days=400)
    second = obligation_service.run_recurrence(db, ws, horizon_days=400)
    db.commit()
    assert first > 0 and second == 0
