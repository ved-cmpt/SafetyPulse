"""Seed commands.

    python -m app.seed            # create a non-expiring local "sample" workspace and print record counts
    python -m app.seed --check    # seed into a transaction, print counts, roll back (verifies the fixture)

Demo visitors never share this workspace: every "Try Demo" session gets its own freshly seeded copy.
"""

from __future__ import annotations

import json
import sys

from app.core.config import get_settings
from app.db.session import session_factory
from app.seed.builder import create_seeded_workspace


def main(argv: list[str]) -> int:
    check = "--check" in argv
    with session_factory()() as db:
        ws, counts = create_seeded_workspace(
            db,
            name="Northbridge Construction Group (Local sample)",
            is_demo=False,
            timezone=get_settings().workspace_timezone,
        )
        if check:
            db.rollback()
        else:
            db.commit()
    print(json.dumps({"workspace_id": str(ws.id), "committed": not check, "counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
