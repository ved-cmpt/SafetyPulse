"""Validation of referenced records: same workspace, active, in scope, right role."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select

from app.core.errors import ValidationFailed
from app.models import Department, Document, Program, User
from app.models.enums import ProgramStatus, Role
from app.services.context import Ctx


def user_ref(
    ctx: Ctx,
    user_id: uuid.UUID | None,
    field: str,
    *,
    roles: Iterable[Role] | None = None,
    department_id: uuid.UUID | None = None,
    required: bool = True,
) -> User | None:
    if user_id is None:
        if required:
            raise ValidationFailed(f"{field} is required", field_errors={field: "Required"})
        return None
    user = ctx.db.scalar(
        select(User).where(User.id == user_id, User.workspace_id == ctx.ws_id, User.is_active.is_(True))
    )
    if user is None:
        raise ValidationFailed(f"Unknown user for {field}", field_errors={field: "Unknown or inactive user"})
    if roles is not None and user.role not in set(roles):
        allowed = ", ".join(r.value for r in roles)
        raise ValidationFailed(
            f"{user.display_name} cannot be assigned as {field}",
            field_errors={field: f"Must have one of the roles: {allowed}"},
        )
    if department_id is not None and department_id not in {m.department_id for m in user.memberships}:
        raise ValidationFailed(
            f"{user.display_name} is not a member of that department",
            field_errors={field: "User is outside the record's department scope"},
        )
    return user


def department_ref(ctx: Ctx, department_id: uuid.UUID | None, field: str = "department_id") -> Department:
    dept = None
    if department_id is not None:
        dept = ctx.db.scalar(
            select(Department).where(Department.id == department_id, Department.workspace_id == ctx.ws_id)
        )
    if dept is None:
        raise ValidationFailed("Unknown department", field_errors={field: "Unknown department"})
    if dept.id not in ctx.scope:
        raise ValidationFailed(
            "That department is outside your scope", field_errors={field: "Outside your department scope"}
        )
    return dept


def program_ref(
    ctx: Ctx, program_id: uuid.UUID | None, field: str = "program_id", *, allow_archived: bool = False
) -> Program | None:
    if program_id is None:
        return None
    program = ctx.db.scalar(select(Program).where(Program.id == program_id, Program.workspace_id == ctx.ws_id))
    if program is None or program.department_id not in ctx.scope:
        raise ValidationFailed("Unknown program", field_errors={field: "Unknown program or outside scope"})
    if not allow_archived and program.status == ProgramStatus.ARCHIVED:
        raise ValidationFailed("Program is archived", field_errors={field: "Program is archived"})
    return program


def document_ref(ctx: Ctx, document_id: uuid.UUID, field: str = "document_id") -> Document:
    doc = ctx.db.scalar(select(Document).where(Document.id == document_id, Document.workspace_id == ctx.ws_id))
    if doc is None or doc.department_id not in ctx.scope:
        raise ValidationFailed("Unknown document", field_errors={field: "Unknown document or outside scope"})
    return doc


def require_text(value: str | None, field: str, label: str | None = None) -> str:
    if value is None or not value.strip():
        raise ValidationFailed(f"{label or field} is required", field_errors={field: "Required"})
    return value.strip()
