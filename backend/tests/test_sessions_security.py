from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.models import Program, Workspace
from tests.conftest import Demo, advance_clock


def test_health_endpoints(app):
    c = TestClient(app)
    assert c.get("/api/v1/health/live").json() == {"status": "ok"}
    ready = c.get("/api/v1/health/ready").json()
    assert ready["status"] == "ok"
    from alembic.script import ScriptDirectory

    from tests.conftest import _alembic_config

    assert ready["schema_version"] == ScriptDirectory.from_config(_alembic_config()).get_current_head()


def test_new_session_sets_hardened_cookies_and_headers(app):
    c = TestClient(app)
    r = c.post("/api/v1/demo/sessions", headers={"X-Request-ID": "trace-123"})
    assert r.status_code == 201
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(h for h in cookies if h.startswith("sp_session="))
    csrf_cookie = next(h for h in cookies if h.startswith("sp_csrf="))
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie and "Path=/" in session_cookie
    assert "HttpOnly" not in csrf_cookie
    assert r.headers["X-Request-ID"] == "trace-123"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
    # the token itself never appears in a response body
    token = c.cookies.get("sp_session")
    assert token and token not in r.text


def test_requests_without_session_are_rejected(app):
    c = TestClient(app)
    r = c.get("/api/v1/me")
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "no_session" and body["request_id"]
    assert c.get("/api/v1/programs").status_code == 401
    assert c.get("/api/v1/exports/management-workbook").status_code == 401


def test_csrf_required_for_writes(demo: Demo):
    r = demo.request("POST", "/notifications/read-all", csrf=False)
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"
    r = demo.client.post("/api/v1/notifications/read-all", headers={"X-CSRF-Token": "0" * 64})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"
    assert demo.request("POST", "/notifications/read-all").status_code == 200


def test_me_exposes_persona_scope_and_capabilities(demo: Demo):
    me = demo.get("/me")
    assert me["user"]["username"] == "morgan.hale"
    assert "programs.activate" in me["capabilities"]
    assert {d["code"] for d in me["scope"]} == {"CHSE", "FOPS", "LND", "ENV"}
    demo.as_("viewer")
    me = demo.get("/me")
    assert me["user"]["role"] == "viewer"
    assert "programs.create" not in me["capabilities"]
    assert {d["code"] for d in me["scope"]} == {"CHSE", "FOPS"}


def test_inactivity_expiry(demo: Demo, settings):
    demo.get("/me")
    advance_clock(minutes=settings.demo_session_ttl + 1)
    r = demo.request("GET", "/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_activity_extends_session_until_absolute_limit(demo: Demo, settings):
    step = settings.demo_session_ttl - 10
    elapsed = 0
    while elapsed + step < settings.demo_session_absolute_hours * 60:
        advance_clock(minutes=step)
        elapsed += step
        assert demo.request("GET", "/me").status_code == 200
    advance_clock(minutes=step)
    r = demo.request("GET", "/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_logout_invalidates_session(demo: Demo):
    demo.post("/logout")
    assert demo.request("GET", "/me").status_code == 401


def test_reset_replaces_only_own_workspace(demo: Demo, new_demo, db):
    other = new_demo()
    created = demo.as_("po1").post(
        "/programs",
        {"name": "Reset probe program", "category": "other", "department_id": demo.depts["FOPS"]},
        expect=201,
    )
    old_ws = demo.workspace_id
    out = demo.post("/demo/reset", {"confirm": True})
    assert out["workspace_id"] != old_ws
    # session persona survives as the default manager in the fresh workspace; probe record is gone
    assert demo.request("GET", f"/programs/{created['id']}").status_code == 404
    assert "Reset probe program" not in {p["name"] for p in demo.get("/programs", page_size=100)["items"]}
    assert db.get(Workspace, old_ws) is None
    assert db.scalar(select(Program.id).where(Program.id == created["id"])) is None
    # the other visitor is untouched
    assert other.get("/me")["workspace"]["id"] == other.workspace_id
    # the reset itself is audited in the new workspace; the persona carries over
    demo._load_people()
    assert demo.get("/me")["user"]["username"] == "sam.okafor"
    demo.who = "po1"
    demo.as_("mgr1")
    assert demo.get("/audit", action="reset")["total"] == 1


def test_reset_requires_confirmation(demo: Demo):
    r = demo.request("POST", "/demo/reset", json={"confirm": False})
    assert r.status_code == 422


def test_demo_session_creation_is_rate_limited(app, settings, monkeypatch):
    monkeypatch.setattr(settings, "demo_sessions_per_ip_per_hour", 0)
    r = TestClient(app).post("/api/v1/demo/sessions")
    assert r.status_code == 429 and r.json()["code"] == "rate_limited"


def test_record_quota_blocks_further_creation(demo: Demo, settings, monkeypatch):
    monkeypatch.setattr(settings, "demo_max_records", 1)
    body = {"name": "Quota one", "category": "other", "department_id": demo.depts["CHSE"]}
    demo.post("/programs", body, expect=201)
    r = demo.request("POST", "/programs", json={**body, "name": "Quota two"})
    assert r.status_code == 429 and r.json()["code"] == "quota_exceeded"


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_secret": "change-me"},
        {"session_secret": "short"},
        {"public_base_url": "http://demo.example.test"},
        {"secure_cookies": False},
        {"database_url": "postgresql+psycopg://safetypulse:safetypulse_local_only@db:5432/safetypulse"},
    ],
)
def test_production_rejects_unsafe_configuration(overrides):
    base = {
        "app_env": "production",
        "session_secret": "x" * 48,
        "public_base_url": "https://demo.example.test",
        "database_url": "postgresql+psycopg://app:strong-password-value@db.internal:5432/safetypulse",
    }
    good = Settings(**base)
    good.validate_for_runtime()
    with pytest.raises(RuntimeError):
        Settings(**{**base, **overrides}).validate_for_runtime()


def test_production_rejects_fixed_clock():
    from datetime import UTC, datetime

    s = Settings(
        app_env="production",
        session_secret="x" * 48,
        public_base_url="https://demo.example.test",
        database_url="postgresql+psycopg://app:strong-password-value@db.internal:5432/safetypulse",
        fixed_now=datetime(2026, 1, 1, tzinfo=UTC),
    )
    with pytest.raises(RuntimeError):
        s.validate_for_runtime()


def test_validation_errors_have_consistent_shape(demo: Demo):
    r = demo.request("POST", "/programs", json={"name": "", "category": "not-a-category", "department_id": "nope"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert {"name", "category", "department_id"} <= set(body["field_errors"])
    assert body["request_id"]


def test_pagination_bounds_and_totals(demo: Demo):
    assert demo.request("GET", "/actions", params={"page_size": 101}).status_code == 422
    assert demo.request("GET", "/actions", params={"page": 0}).status_code == 422
    first = demo.get("/actions", page_size=5, page=1)
    second = demo.get("/actions", page_size=5, page=2)
    everything = demo.get("/actions", page_size=100)
    assert first["total"] == second["total"] == everything["total"] == len(everything["items"])
    assert not {a["id"] for a in first["items"]} & {a["id"] for a in second["items"]}
    assert [a["id"] for a in everything["items"][:10]] == [a["id"] for a in first["items"] + second["items"]]


def test_unknown_api_route_is_json_404(demo: Demo):
    r = demo.request("GET", "/definitely-not-a-route")
    assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_text_length_limits_are_enforced(demo: Demo):
    r = demo.request(
        "POST", "/programs", json={"name": "x" * 500, "category": "other", "department_id": demo.depts["CHSE"]}
    )
    assert r.status_code == 422 and "name" in r.json()["field_errors"]
