"""changelog

迁移 ID: 9d2a4c7e1f03
父迁移: 8c2e7f4a1b90
创建时间: 2026-12-15 11:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d2a4c7e1f03"
down_revision: str | Sequence[str] | None = "8c2e7f4a1b90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade(name: str = "") -> None:
    if name:
        return
    op.create_table(
        "suggar_changelog_entry",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("entry_key", sa.String(length=64), nullable=False),
        sa.Column("date", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("items", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggar_changelog_entry")),
        sa.UniqueConstraint("entry_key", name="uq_suggar_changelog_entry_key"),
        info={"bind_key": ""},
    )
    op.create_table(
        "suggar_changelog_state",
        sa.Column("group_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("last_key", sa.String(length=64), nullable=False),
        sa.Column("last_digest", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint(
            "group_id", "user_id", name=op.f("pk_suggar_changelog_state")
        ),
        info={"bind_key": ""},
    )


def downgrade(name: str = "") -> None:
    if name:
        return
    op.drop_table("suggar_changelog_state")
    op.drop_table("suggar_changelog_entry")
