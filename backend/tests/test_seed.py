from __future__ import annotations

import re
from pathlib import Path

from app.seed import content
from app.seed.builder import create_seeded_workspace
from tests.conftest import Demo

EXPECTED_MINIMUMS = {
    "departments": 4,
    "users": 10,
    "programs": 8,
    "obligations": 20,
    "documents": 10,
    "committees": 3,
    "meetings": 6,
    "actions": 25,
    "change_requests": 6,
    "improvements": 5,
}


def test_seed_is_deterministic_for_a_fixed_clock(db):
    _, first = create_seeded_workspace(db, name="Seed check A", is_demo=True, timezone="America/Edmonton")
    _, second = create_seeded_workspace(db, name="Seed check B", is_demo=True, timezone="America/Edmonton")
    db.rollback()
    assert first == second
    for key, minimum in EXPECTED_MINIMUMS.items():
        assert first[key] >= minimum, key


def test_seeded_codes_match_between_visitors(new_demo):
    a, b = new_demo(), new_demo()
    for coll in ("programs", "documents", "changes", "improvements", "meetings"):
        assert a.codes(coll) == b.codes(coll), coll


def test_seed_content_is_fictional_and_unbranded():
    seed_dir = Path(content.__file__).parent
    text = "\n".join(p.read_text(encoding="utf-8") for p in seed_dir.glob("*.py"))
    assert "FICTIONAL" in text.upper()
    assert not re.search(r"\bPCL\b", text)
    assert not re.search(r"@(?!example\.)[a-z0-9-]+\.(com|ca|org)\b", text)  # no real-looking e-mail domains


def test_demo_guide_records_exist(demo: Demo):
    # records referenced by the guided demo script
    assert demo.find("programs", "PRG-007")["status"] == "draft"
    assert demo.find("documents", "PRC-003")["status"] == "effective"
    assert demo.find("meetings", "MTG-004")["status"] == "held"
    assert demo.find("changes", "CHG-001")["status"] == "submitted"
    assert demo.find("changes", "CHG-004")["status"] == "effectiveness_review"
