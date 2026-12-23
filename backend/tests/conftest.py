"""PostgreSQL integration test fixtures.

Tests run against a separate database (TEST_DATABASE_URL, default safetypulse_test on the compose
Postgres) that is rebuilt from an empty schema at the start of the session through the real Alembic
migrations (upgrade -> downgrade -> upgrade). Each test gets its own freshly seeded demo workspace
through the public API, which also exercises workspace isolation.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://safetypulse:safetypulse_local_only@localhost:5433/safetypulse_test",
)
os.environ.setdefault("SESSION_SECRET", "test-session-secret-not-for-production-use")
os.environ["DEMO_SESSIONS_PER_IP_PER_HOUR"] = "100000"
os.environ["DEMO_MAX_WRITES_PER_HOUR"] = "100000"
os.environ.pop("FIXED_NOW", None)

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.db.session import get_engine, reset_engine, session_factory

# Tuesday 2026-12-15, late morning in America/Edmonton
FIXED_NOW = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)

PERSONAS = {
    "mgr1": "morgan.hale",
    "mgr2": "jordan.avery",
    "coord1": "casey.brooks",
    "coord2": "taylor.quinn",
    "po1": "sam.okafor",
    "po2": "jamie.lindqvist",
    "rev1": "robin.marsh",
    "rev2": "avery.kim",
    "viewer": "parker.lee",
    "admin": "demo.admin",
}
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _alembic_config() -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    get_settings.cache_clear()
    reset_engine()
    engine = get_engine()
    assert engine.url.database and engine.url.database.endswith("_test"), "refusing to run tests on a non-test DB"
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")  # migrations are reversible
    command.upgrade(cfg, "head")
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def fixed_clock() -> Iterator[None]:
    clock.set_fixed_now(FIXED_NOW)
    yield
    clock.set_fixed_now(None)


def advance_clock(**delta: float) -> datetime:
    now = clock.utcnow() + timedelta(**delta)
    clock.set_fixed_now(now)
    return now


@pytest.fixture
def settings():
    return get_settings()


@pytest.fixture
def db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture(scope="session")
def app():
    from app.main import app as fastapi_app

    return fastapi_app


class ApiError(AssertionError):
    pass


class Demo:
    """One visitor: a TestClient with its own cookies and demo workspace."""

    def __init__(self, app: Any):
        self.client = TestClient(app)
        r = self.client.post("/api/v1/demo/sessions")
        assert r.status_code == 201, r.text
        self.csrf = r.json()["csrf_token"]
        self.workspace_id = r.json()["workspace_id"]
        self._load_people()
        self.who = "mgr1"

    def _load_people(self) -> None:
        people = self.get("/demo/personas")
        by_username = {p["username"]: p for p in people}
        self.ids = {alias: by_username[u]["id"] for alias, u in PERSONAS.items()}
        self.depts = {d["code"]: d["id"] for d in self.get("/departments")}

    # -- persona -----------------------------------------------------------------------------------
    def as_(self, alias: str) -> Demo:
        if alias != self.who:
            self.post("/demo/persona", {"user_id": self.ids[alias]})
            self.who = alias
        return self

    # -- HTTP --------------------------------------------------------------------------------------
    def request(self, method: str, path: str, json: Any = None, params: dict | None = None, csrf: bool = True):
        headers = {"X-CSRF-Token": self.csrf} if csrf and method != "GET" else {}
        return self.client.request(method, "/api/v1" + path, json=json, params=params, headers=headers)

    def _check(self, r, expect: int):
        if r.status_code != expect:
            raise ApiError(f"{r.request.method} {r.request.url} -> {r.status_code} (expected {expect}): {r.text[:800]}")
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else r

    def get(self, path: str, expect: int = 200, **params: Any) -> Any:
        params = {k.rstrip("_"): v for k, v in params.items() if v is not None}
        return self._check(self.request("GET", path, params=params), expect)

    def post(self, path: str, json: Any = None, expect: int = 200) -> Any:
        return self._check(self.request("POST", path, json=json if json is not None else {}), expect)

    def patch(self, path: str, json: Any, expect: int = 200) -> Any:
        return self._check(self.request("PATCH", path, json=json), expect)

    # -- lookups -----------------------------------------------------------------------------------
    def find(self, collection: str, code: str) -> dict:
        items = self.get(f"/{collection}", page_size=100)["items"]
        for item in items:
            if item["code"] == code:
                return self.get(f"/{collection}/{item['id']}")
        raise AssertionError(f"{code} not found in {collection} for {self.who}")

    def codes(self, collection: str, **params: Any) -> set[str]:
        return {i["code"] for i in self.get(f"/{collection}", page_size=100, **params)["items"]}

    def transition(self, path: str, record: dict, transition: str, expect: int = 200, **extra: Any) -> Any:
        body = {"transition": transition, "expected_version": record["version"], **extra}
        return self.post(f"{path}/transitions", body, expect=expect)


@pytest.fixture
def demo(app) -> Demo:
    return Demo(app)


@pytest.fixture
def long_demo(app, settings, monkeypatch) -> Demo:
    """A session that survives large clock jumps (for recurrence / overdue tests)."""
    monkeypatch.setattr(settings, "demo_session_ttl", 10**7)
    monkeypatch.setattr(settings, "demo_session_absolute_hours", 10**6)
    return Demo(app)


@pytest.fixture
def new_demo(app):
    return lambda: Demo(app)


def error_code(resp_json: dict) -> str:
    return resp_json["code"]
