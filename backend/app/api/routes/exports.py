"""Word, PDF and PowerPoint downloads. Files are built in memory, so nothing is left on disk to clean up."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query, Response

from app.api.deps import CtxDep
from app.core.config import get_settings
from app.exports import content
from app.exports.model import DeckModel, DocumentModel
from app.services import access
from app.services.context import Ctx
from app.services.records import audit, rate_limit

router = APIRouter(tags=["exports"])

OFFICE = "application/vnd.openxmlformats-officedocument."
TYPES = {
    "docx": OFFICE + "wordprocessingml.document",
    "pptx": OFFICE + "presentationml.presentation",
    "pdf": "application/pdf",
}
FILE: dict[int | str, dict[str, Any]] = {
    200: {"content": {t: {} for t in TYPES.values()}, "description": "The generated file"}
}
Revision = Query(default=None, ge=1, description="Revision number. The latest one is used when it is left out.")


def limit_exports(ctx: Ctx) -> None:
    s = get_settings()
    rate_limit(
        ctx.db,
        f"exports:{ctx.ws_id}",
        s.demo_max_exports_per_hour,
        timedelta(hours=1),
        f"Export limit reached ({s.demo_max_exports_per_hour} per hour). Try again later.",
    )


def _file(ctx: Ctx, name: str, model: DocumentModel | DeckModel, fmt: str) -> Response:
    # The document libraries load on first use, which keeps start-up fast and small on the free host.
    if isinstance(model, DeckModel) and fmt == "pptx":
        from app.exports.pptx import render_pptx

        body = render_pptx(model)
    elif isinstance(model, DeckModel):
        from app.exports.pdf import render_deck_pdf

        body = render_deck_pdf(model)
    elif fmt == "docx":
        from app.exports.docx import render_docx

        body = render_docx(model)
    else:
        from app.exports.pdf import render_pdf

        body = render_pdf(model)
    audit(ctx, "export", "workspace", ctx.workspace, after={"file": name, "record": model.code, "format": fmt})
    filename = f"safetypulse-{name}-{model.code.lower()}-{ctx.today().isoformat()}.{fmt}"
    return Response(
        body,
        media_type=TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/programs/{program_id}/proposal", responses=FILE, response_class=Response)
def program_proposal(ctx: CtxDep, program_id: uuid.UUID, format: Literal["docx", "pdf"] = "docx"):
    """Program improvement proposal with the procedure, comparison, forms and draft messages attached."""
    access.require(ctx, "exports.workbook")
    limit_exports(ctx)
    return _file(ctx, "program", content.proposal(ctx, program_id), format)


@router.get("/meetings/{meeting_id}/packet", responses=FILE, response_class=Response)
def meeting_packet(
    ctx: CtxDep, meeting_id: uuid.UUID, format: Literal["docx", "pdf"] = "docx", revision: int | None = Revision
):
    """Agenda, minutes up to the chosen revision, amendments, and the current state of each follow-up action."""
    limit_exports(ctx)
    return _file(ctx, "committee", content.packet(ctx, meeting_id, revision), format)


@router.get("/changes/{change_id}/briefing", responses=FILE, response_class=Response)
def change_briefing(
    ctx: CtxDep, change_id: uuid.UUID, format: Literal["pptx", "pdf"] = "pptx", revision: int | None = Revision
):
    """Four slides for the committee, with speaker notes in the PowerPoint file."""
    limit_exports(ctx)
    return _file(ctx, "briefing", content.briefing(ctx, change_id, revision), format)


@router.get("/templates/{name}", responses=FILE, response_class=Response)
def blank_template(
    ctx: CtxDep, name: Literal["meeting-minutes", "inspection-record"], format: Literal["docx", "pdf"] = "docx"
):
    """Blank forms with no record content."""
    limit_exports(ctx)
    return _file(ctx, name, content.template(ctx, name), format)
