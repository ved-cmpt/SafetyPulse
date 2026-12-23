"""Write the example documents: python -m app.exports.examples OUTPUT_FOLDER

A demo workspace is created in one transaction, read through the same code as the downloads, and rolled back.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.exports import content
from app.exports.docx import render_docx
from app.exports.pdf import render_deck_pdf, render_pdf
from app.exports.pptx import render_pptx
from app.exports.workbook import build_workbook
from app.models import ImprovementCase, User
from app.seed.builder import create_seeded_workspace
from app.services.context import build_ctx
from app.services.metrics import Filters

PERSONA = "casey.brooks"


def write(out: Path) -> list[Path]:
    done: list[Path] = []

    def save(name: str, data: bytes) -> None:
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        done.append(path)

    with Session(get_engine()) as db:
        try:
            ws, _ = create_seeded_workspace(db)
            user = db.scalars(select(User).where(User.workspace_id == ws.id, User.username == PERSONA)).one()
            ctx = build_ctx(db, ws, user)
            save("SafetyPulse_Management.xlsx", build_workbook(ctx, Filters())[0])
            for case in db.scalars(select(ImprovementCase).where(ImprovementCase.workspace_id == ws.id)):
                assert case.meeting_id and case.change_id
                folder = "" if case.kind.value == "starting" else "completed-case/"
                proposal = content.proposal(ctx, case.program_id)
                packet = content.packet(ctx, case.meeting_id)
                deck = content.briefing(ctx, case.change_id)
                save(f"{folder}SafetyPulse_Program.docx", render_docx(proposal))
                save(f"{folder}SafetyPulse_Program.pdf", render_pdf(proposal))
                save(f"{folder}SafetyPulse_Committee.docx", render_docx(packet))
                save(f"{folder}SafetyPulse_Committee.pdf", render_pdf(packet))
                save(f"{folder}SafetyPulse_Briefing.pptx", render_pptx(deck))
                save(f"{folder}SafetyPulse_Briefing.pdf", render_deck_pdf(deck))
            for name, title in (("meeting-minutes", "Agenda_and_Minutes"), ("inspection-record", "Inspection_Record")):
                blank = content.template(ctx, name)
                save(f"templates/SafetyPulse_{title}.docx", render_docx(blank))
                save(f"templates/SafetyPulse_{title}.pdf", render_pdf(blank))
        finally:
            db.rollback()
    return done


if __name__ == "__main__":
    for written in write(Path(sys.argv[1])):
        print(written)
