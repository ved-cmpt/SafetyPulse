"""Single-container hosting: settings, start-up, in-process jobs and site-wide limits."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import start
from app.core.config import Settings, normalize_database_url
from app.jobs.background import JobThread
from app.models import RateEvent, ScheduledRun
from app.services import jobs


def _url(scheme: str, host: str, query: str = "?sslmode=require") -> str:
    credentials = ":".join(("app", "p%40ss"))
    return f"{scheme}://{credentials}@{host}/db{query}"


@pytest.mark.parametrize(
    ("given", "expected_host"),
    [
        (_url("postgresql", "ep-cool-1234.us-west-2.aws.neon.tech"), "ep-cool-1234.us-west-2.aws.neon.tech"),
        (_url("postgres", "ep-cool-1234-pooler.us-west-2.aws.neon.tech"), "ep-cool-1234.us-west-2.aws.neon.tech"),
        (_url("postgresql+psycopg", "my-pooler.example.test"), "my-pooler.example.test"),
    ],
)
def test_database_url_accepts_host_format(given, expected_host):
    assert normalize_database_url(f" '{given}' ") == _url("postgresql+psycopg", expected_host)


def test_database_url_keeps_every_parameter():
    query = "?sslmode=require&channel_binding=require"
    assert normalize_database_url(_url("postgresql", "db.example.test", query)).endswith(query)


def _production(**overrides) -> Settings:
    base = {
        "app_env": "production",
        "session_secret": "x" * 44,
        "database_url": "postgresql://app:strong-password-value@db.example.test/safetypulse?sslmode=require",
        "public_base_url": "",
        "render_external_url": "https://safetypulse.example.test",
    }
    return Settings(**{**base, **overrides})


def test_public_url_falls_back_to_the_host_address():
    s = _production()
    s.validate_for_runtime()
    assert s.public_base_url == "https://safetypulse.example.test"
    assert _production(public_base_url="https://own.example.test").public_base_url == "https://own.example.test"
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        _production(render_external_url="").validate_for_runtime()


@pytest.mark.parametrize("url", ["", "not a url", "postgresql://app:change-me@db.example.test/safetypulse"])
def test_production_rejects_missing_or_placeholder_database_url(url):
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        _production(database_url=url).validate_for_runtime()


def test_start_migrates_before_serving_and_stops_on_failure(settings, monkeypatch):
    calls: list[str] = []
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setattr(settings, "run_migrations_on_start", True)
    monkeypatch.setattr(start, "wait_for_database", lambda _url: calls.append("wait"))
    monkeypatch.setattr(start.command, "upgrade", lambda _cfg, revision: calls.append(revision))
    monkeypatch.setattr(start.uvicorn, "run", lambda _app, **kw: calls.append(str(kw["port"])))
    monkeypatch.setattr(start, "configure_logging", lambda _level: None)
    start.main()
    assert calls == ["wait", "head", "10000"]

    def fail(_cfg, _revision):
        raise RuntimeError("simulated migration failure")

    calls.clear()
    monkeypatch.setattr(start.command, "upgrade", fail)
    with pytest.raises(RuntimeError, match="simulated"):
        start.main()
    assert calls == ["wait"]


def _wait(condition, seconds: float = 15.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_web_process_runs_jobs_at_once_and_after_a_pause(demo, db, monkeypatch):
    before = db.scalar(select(func.count()).select_from(ScheduledRun))
    thread = JobThread(interval=900, poll=0.05)
    offset = 0.0
    real_time = time.time
    monkeypatch.setattr("app.jobs.background.time.time", lambda: real_time() + offset)
    thread.start()
    try:
        _wait(lambda: thread.runs == 1)
        time.sleep(0.3)
        assert thread.runs == 1  # not due again yet
        offset = 3600.0  # the host suspended the process for an hour
        _wait(lambda: thread.runs == 2)
    finally:
        thread.stop()
    assert not thread._thread.is_alive()
    db.rollback()
    assert db.scalar(select(func.count()).select_from(ScheduledRun)) > before


def test_job_crash_does_not_stop_the_thread(monkeypatch):
    def boom(_db):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr("app.jobs.background.run_all", boom)
    thread = JobThread(interval=0.05, poll=0.05)
    thread.start()
    try:
        _wait(lambda: thread.runs >= 2)
    finally:
        thread.stop()


def test_jobs_only_run_in_web_when_enabled(app, settings, monkeypatch):
    started: list[bool] = []
    monkeypatch.setattr(JobThread, "start", lambda self: started.append(True))
    monkeypatch.setattr(JobThread, "stop", lambda self: None)
    with TestClient(app):
        assert started == []
    monkeypatch.setattr(settings, "run_jobs_in_web", True)
    with TestClient(app) as client:
        assert started == [True]
        assert client.get("/api/v1/health/live").status_code == 200


def test_one_workspace_failing_to_save_does_not_stop_the_run(demo, new_demo, db, monkeypatch):
    new_demo()
    real_commit = db.commit
    state = {"failed": False}

    def commit():
        if not state["failed"]:
            state["failed"] = True
            raise save_error()
        real_commit()

    def save_error():
        from sqlalchemy.exc import OperationalError

        return OperationalError("simulated", None, Exception("gone"))

    monkeypatch.setattr(db, "commit", commit)
    summary = jobs.run_all(db)
    assert summary["workspaces"] >= 2
    assert any(r["job"] == "cleanup" and r["status"] == "succeeded" for r in summary["runs"])


def test_active_workspace_cap(app, settings, monkeypatch):
    monkeypatch.setattr(settings, "demo_max_active_workspaces", 0)
    r = TestClient(app).post("/api/v1/demo/sessions")
    assert r.status_code == 429 and "busy" in r.json()["message"]


def test_session_limit_is_per_visitor_behind_the_host_edge(app, settings, db, monkeypatch):
    monkeypatch.setattr(settings, "client_ip_header", "CF-Connecting-IP")
    monkeypatch.setattr(settings, "demo_sessions_per_ip_per_hour", 1)

    def begin(ip: str) -> int:
        return TestClient(app).post("/api/v1/demo/sessions", headers={"CF-Connecting-IP": ip}).status_code

    assert begin("203.0.113.10") == 201
    assert begin("203.0.113.10") == 429
    assert begin("203.0.113.11") == 201
    buckets = db.scalars(select(RateEvent.bucket)).all()
    assert not any("203.0.113" in b for b in buckets)  # addresses are stored hashed
