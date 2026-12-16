"""play soup active key

迁移 ID: b7d1e4a9c2f0
父迁移: c3f8b1a4d6e2
创建时间: 2026-12-16 09:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d1e4a9c2f0"
down_revision: str | Sequence[str] | None = "c3f8b1a4d6e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade(name: str = "") -> None:
    if name:
        return
    conn = op.get_bind()
    active_rows = conn.execute(
        sa.text(
            "SELECT id, session_id FROM suggar_play_soup_session "
            "WHERE status = 'active' ORDER BY id"
        )
    ).fetchall()
    #  旧数据里并发 bug 可能已留下多条 active，只保留每会话最新一条，其余标成过期
    keep: dict[str, int] = {}
    for row_id, session_id in active_rows:
        keep[session_id] = max(keep.get(session_id, 0), row_id)
    for row_id, session_id in active_rows:
        if row_id != keep[session_id]:
            conn.execute(
                sa.text(
                    "UPDATE suggar_play_soup_session SET status = 'expired', "
                    "ended_at = COALESCE(ended_at, CURRENT_TIMESTAMP) WHERE id = :id"
                ),
                {"id": row_id},
            )

    with op.batch_alter_table("suggar_play_soup_session", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("active_key", sa.String(length=64), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_suggar_play_soup_session_active_key", ["active_key"]
        )

    conn.execute(
        sa.text(
            "UPDATE suggar_play_soup_session SET active_key = session_id "
            "WHERE status = 'active'"
        )
    )


def downgrade(name: str = "") -> None:
    if name:
        return
    with op.batch_alter_table("suggar_play_soup_session", schema=None) as batch_op:
        batch_op.drop_constraint(
            "uq_suggar_play_soup_session_active_key", type_="unique"
        )
        batch_op.drop_column("active_key")
