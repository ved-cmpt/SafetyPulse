from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import Role

T = TypeVar("T")

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
OptShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
LongText = Annotated[str, StringConstraints(max_length=20000)]
RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=20000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserRef(ORM):
    id: uuid.UUID
    display_name: str
    role: Role
    job_title: str


class DeptRef(ORM):
    id: uuid.UUID
    code: str
    name: str


class ProgramRef(ORM):
    id: uuid.UUID
    code: str
    name: str


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class TransitionBase(BaseModel):
    transition: str = Field(min_length=1, max_length=40)
    expected_version: int | None = Field(
        default=None, description="Version the client last saw; mismatches return 409."
    )
    reason: str | None = Field(default=None, max_length=2000)


class AuditEventOut(ORM):
    id: uuid.UUID
    action: str
    resource_type: str
    resource_id: uuid.UUID
    resource_code: str | None
    actor: UserRef | None
    before: dict | None
    after: dict | None
    note: str | None
    request_id: str | None
    created_at: datetime


class ErrorOut(BaseModel):
    code: str
    message: str
    field_errors: dict[str, str] = {}
    request_id: str | None = None
    details: dict = {}
