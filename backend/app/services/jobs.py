"""Scheduled jobs: recurrence generation, due/overdue reminders and demo workspace cleanup.

All jobs are idempotent: notifications carry dedupe keys and occurrence generation is keyed on
(obligation, sequence/due date). A global advisory lock ensures only one runner executes at a
time; every run is recorded in scheduled_runs (status, counts, error) so failures are observable.
"""

from __future__ import annotations

import logging
import traceback
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.logging import log_event
from app.models import (
    Action,
    DemoSession,
    Document,
    ObligationOccurrence,
    ReviewAssignment,
    ReviewDecision,
    ReviewRequest,
    ScheduledRun,
    Workspace,
)
from app.models.enums import (
    ACTION_TERMINAL,
    OCCURRENCE_TERMINAL,
    REVIEW_OPEN,
    AssignmentKind,
    DocumentStatus,
    JobStatus,
    Priority,
)
from app.services import obligations
from app.services.records import notify, purge_rate_events

log = logging.getLogger("safetypulse.jobs")
GLOBAL_LOCK_KEY = 7_340_021


def run_reminders(db: Session, ws: Workspace) -> int:
    settings = get_settings()
    today = clock.local_today(ws.timezone)
    soon = today + timedelta(days=settings.due_reminder_days)
    created = 0

    occs = db.scalars(
        select(ObligationOccurrence).where(
            ObligationOccurrence.workspace_id == ws.id,
            ObligationOccurrence.status.not_in(list(OCCURRENCE_TERMINAL)),
            ObligationOccurrence.due_date <= soon,
        )
    ).all()
    for o in occs:
        overdue = o.due_date < today
        created += notify(
            db,
            ws.id,
            {o.obligation.owner_id},
            event_type="obligation_overdue" if overdue else "due_reminder",
            title=(
                f"Overdue: {o.code} {o.obligation.title} (due {o.due_date.isoformat()})"
                if overdue
                else f"Due soon: {o.code} {o.obligation.title} (due {o.due_date.isoformat()})"
            ),
            resource_type="obligation_occurrence",
            resource_id=o.id,
            link=f"/app/occurrences/{o.id}",
            priority=Priority.HIGH if overdue else Priority.MEDIUM,
            dedupe_key=f"{'overdue' if overdue else 'due_soon'}:occ:{o.id}:{o.due_date.isoformat()}",
        )

    acts = db.scalars(
        select(Action).where(
            Action.workspace_id == ws.id,
            Action.status.not_in(list(ACTION_TERMINAL)),
            Action.due_date <= soon,
        )
    ).all()
    for a in acts:
        overdue = a.due_date < today
        created += notify(
            db,
            ws.id,
            {a.assignee_id},
            event_type="action_overdue" if overdue else "due_reminder",
            title=(
                f"Overdue action {a.code}: {a.title}" if overdue else f"Action {a.code} due {a.due_date.isoformat()}"
            ),
            resource_type="action",
            resource_id=a.id,
            link=f"/app/actions/{a.id}",
            priority=Priority.HIGH if overdue else Priority.MEDIUM,
            dedupe_key=f"{'overdue' if overdue else 'due_soon'}:action:{a.id}:{a.due_date.isoformat()}",
        )

    offsets = settings.doc_review_reminder_offsets  # e.g. [30, 7]
    if offsets:
        docs = db.scalars(
            select(Document).where(
                Document.workspace_id == ws.id,
                Document.status == DocumentStatus.EFFECTIVE,
                Document.next_review_date <= today + timedelta(days=max(offsets)),
            )
        ).all()
        for d in docs:
            assert d.next_review_date is not None
            days = (d.next_review_date - today).days
            crossed = [off for off in offsets if days <= off]
            threshold = min(crossed) if crossed else None
            if threshold is None:
                continue
            stage = threshold if days >= 0 else "overdue"
            created += notify(
                db,
                ws.id,
                {d.owner_id},
                event_type="document_review_due",
                title=(
                    f"Document review overdue: {d.code} {d.title}"
                    if days < 0
                    else f"Document review due in {days} day(s): {d.code} {d.title}"
                ),
                resource_type="document",
                resource_id=d.id,
                link=f"/app/documents/{d.id}",
                priority=Priority.HIGH if days < 0 else Priority.MEDIUM,
                dedupe_key=f"doc_review:{d.id}:{d.next_review_date.isoformat()}:{stage}",
            )

    pending = db.execute(
        select(ReviewRequest, ReviewAssignment)
        .join(ReviewAssignment, ReviewAssignment.review_id == ReviewRequest.id)
        .where(
            ReviewRequest.workspace_id == ws.id,
            ReviewRequest.status.in_(list(REVIEW_OPEN)),
            ReviewRequest.due_date < today,
            ReviewAssignment.kind != AssignmentKind.CONSULTED,
            ~select(ReviewDecision.id).where(ReviewDecision.assignment_id == ReviewAssignment.id).exists(),
        )
    ).all()
    for review, assignment in pending:
        created += notify(
            db,
            ws.id,
            {assignment.reviewer_id},
            event_type="review_overdue",
            title=f"Review overdue: {review.code} {review.title}",
            resource_type="review_request",
            resource_id=review.id,
            link=f"/app/reviews/{review.id}",
            priority=Priority.HIGH,
            dedupe_key=f"review_overdue:{review.id}:{assignment.id}",
        )
    return created


def cleanup_expired(db: Session) -> int:
    """Delete expired demo workspaces (cascade). Published revisions are deletable only here."""
    now = clock.utcnow()
    expired = db.scalars(select(Workspace.id).where(Workspace.is_demo.is_(True), Workspace.expires_at < now)).all()
    for ws_id in expired:
        db.execute(text("SET LOCAL safetypulse.allow_purge = 'on'"))
        db.execute(delete(Workspace).where(Workspace.id == ws_id))
    db.execute(delete(DemoSession).where(DemoSession.absolute_expires_at < now))
    purge_rate_events(db)
    return len(expired)


def _record(db: Session, job: str, ws: Workspace | None, fn: Any) -> dict[str, Any]:
    started = clock.utcnow()
    run = ScheduledRun(job_name=job, workspace_id=ws.id if ws else None, started_at=started, status=JobStatus.RUNNING)
    try:
        with db.begin_nested():
            result = fn()
        run.status = JobStatus.SUCCEEDED
        run.details = {"result": result}
    except Exception as exc:  # recorded and logged; the runner continues with other workspaces
        run.status = JobStatus.FAILED
        run.error = "".join(traceback.format_exception_only(type(exc), exc))[:2000]
        log_event(
            log,
            "scheduled job failed",
            logging.ERROR,
            job=job,
            workspace_id=str(ws.id) if ws else None,
            error=run.error,
        )
        result = None
    run.finished_at = clock.utcnow()
    db.add(run)
    return {"job": job, "status": run.status.value, "result": result}


def run_all(db: Session, workspace_id: Any = None) -> dict[str, Any]:
    """Run every job once. Returns a summary; skips if another runner holds the lock.

    The lock lives in its own transaction so work can be committed per workspace. Visitors using one
    workspace never wait for the jobs of all the others.
    """
    engine = db.get_bind()
    assert isinstance(engine, Engine)
    with engine.connect() as lock, lock.begin():
        if not lock.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": GLOBAL_LOCK_KEY}):
            return {"skipped": True, "reason": "another scheduler run is in progress"}
        return _run_locked(db, workspace_id)


def _commit(db: Session, summary: dict[str, Any], job: str) -> None:
    """Commit one unit of work. A workspace that was reset or removed meanwhile must not stop the run."""
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        log_event(log, "scheduled job not saved", logging.ERROR, job=job, error=type(exc).__name__)
        summary["runs"].append({"job": job, "status": JobStatus.FAILED.value, "result": None})


def _run_locked(db: Session, workspace_id: Any) -> dict[str, Any]:
    summary: dict[str, Any] = {"skipped": False, "workspaces": 0, "runs": []}
    now = clock.utcnow()
    stmt = select(Workspace).where((Workspace.expires_at.is_(None)) | (Workspace.expires_at > now))
    if workspace_id is not None:
        stmt = stmt.where(Workspace.id == workspace_id)
    for ws in db.scalars(stmt).all():
        summary["workspaces"] += 1
        summary["runs"].append(_record(db, "recurrence", ws, lambda ws=ws: obligations.run_recurrence(db, ws)))
        summary["runs"].append(_record(db, "reminders", ws, lambda ws=ws: run_reminders(db, ws)))
        _commit(db, summary, "workspace")
    if workspace_id is None:
        summary["runs"].append(_record(db, "cleanup", None, lambda: cleanup_expired(db)))
        _commit(db, summary, "cleanup")
    failed = [r for r in summary["runs"] if r["status"] == "failed"]
    log_event(log, "scheduler run complete", workspaces=summary["workspaces"], failed=len(failed))
    return summary
