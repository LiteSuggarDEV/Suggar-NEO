"""drop changelog state

迁移 ID: c3f8b1a4d6e2
父迁移: 9d2a4c7e1f03
创建时间: 2026-12-15 17:50:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3f8b1a4d6e2"
down_revision: str | Sequence[str] | None = "9d2a4c7e1f03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade(name: str = "") -> None:
    if name:
        return
    op.drop_table("suggar_changelog_state")


def downgrade(name: str = "") -> None:
    if name:
        return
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
