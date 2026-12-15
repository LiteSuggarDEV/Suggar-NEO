"""play

迁移 ID: 8c2e7f4a1b90
父迁移: 1a9f061420dc
创建时间: 2026-12-14 20:35:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c2e7f4a1b90"
down_revision: str | Sequence[str] | None = "1a9f061420dc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade(name: str = "") -> None:
    if name:
        return
    op.create_table(
        "suggar_play_soup_session",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("card_key", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("surface", sa.Text(), nullable=False),
        sa.Column("truth", sa.Text(), nullable=False),
        sa.Column("hints", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_by", sa.String(length=64), nullable=False),
        sa.Column("started_by_name", sa.String(length=128), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggar_play_soup_session")),
        info={"bind_key": ""},
    )
    with op.batch_alter_table("suggar_play_soup_session", schema=None) as batch_op:
        batch_op.create_index(
            "idx_suggar_play_soup_session_uni_status",
            ["session_id", "status"],
            unique=False,
        )

    op.create_table(
        "suggar_play_daily_fish",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_key", sa.String(length=64), nullable=False),
        sa.Column("draw_date", sa.String(length=10), nullable=False),
        sa.Column("fish_id", sa.String(length=64), nullable=False),
        sa.Column("is_new", sa.Boolean(), nullable=False),
        sa.Column("pity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggar_play_daily_fish")),
        sa.UniqueConstraint(
            "user_key", "draw_date", name="uq_suggar_play_daily_fish_user_date"
        ),
        info={"bind_key": ""},
    )
    with op.batch_alter_table("suggar_play_daily_fish", schema=None) as batch_op:
        batch_op.create_index(
            "idx_suggar_play_daily_fish_user", ["user_key"], unique=False
        )


def downgrade(name: str = "") -> None:
    if name:
        return
    with op.batch_alter_table("suggar_play_daily_fish", schema=None) as batch_op:
        batch_op.drop_index("idx_suggar_play_daily_fish_user")

    op.drop_table("suggar_play_daily_fish")

    with op.batch_alter_table("suggar_play_soup_session", schema=None) as batch_op:
        batch_op.drop_index("idx_suggar_play_soup_session_uni_status")

    op.drop_table("suggar_play_soup_session")
