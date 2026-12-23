"""Declarative base and helpers for workspace-owned tables.

Every workspace-owned table:
* has a UUID primary key, workspace_id, created_at, updated_at;
* exposes UNIQUE (workspace_id, id) so other tables can reference it with a *composite*
  foreign key (workspace_id, x_id) -> (workspace_id, id). This makes cross-workspace links
  impossible at the database level, in addition to service-level checks.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core import clock

NAMING = {
    "ix": "ix_%(column_0_N_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class WorkspaceOwned:
    """Columns shared by all workspace-owned tables."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Application clock (app.core.clock) is the single time source; the server default is only a fallback
    # for rows inserted outside the ORM.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=clock.utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=clock.utcnow, server_default=func.now(), onupdate=clock.utcnow, nullable=False
    )


def ws_args(*extra: Any, fks: dict[str, str] | None = None, alter_fks: dict[str, str] | None = None) -> tuple[Any, ...]:
    """Build __table_args__: (workspace_id, id) uniqueness + composite same-workspace FKs.

    ``alter_fks`` are created after both tables exist (used to break reference cycles).
    """
    args: list[Any] = [UniqueConstraint("workspace_id", "id")]
    for column, target in (fks or {}).items():
        args.append(
            ForeignKeyConstraint(
                ["workspace_id", column],
                [f"{target}.workspace_id", f"{target}.id"],
            )
        )
    for column, target in (alter_fks or {}).items():
        args.append(
            ForeignKeyConstraint(
                ["workspace_id", column],
                [f"{target}.workspace_id", f"{target}.id"],
                use_alter=True,
                name=f"fk_{column}_{target}_alter",
            )
        )
    args.extend(extra)
    return tuple(args)
