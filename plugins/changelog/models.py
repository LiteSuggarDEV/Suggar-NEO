"""更新公告与会话已展示游标的 ORM 模型。"""

from __future__ import annotations

from datetime import datetime

from nonebot_plugin_orm import Model
from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import MappedColumn, mapped_column


class ChangelogEntryModel(Model):
    """一条更新公告；entry_key 取日期，同日期的条目视为同一条。"""

    __tablename__ = "suggar_changelog_entry"

    id: MappedColumn[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_key: MappedColumn[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    date: MappedColumn[str] = mapped_column(String(32), default="", nullable=False)
    title: MappedColumn[str] = mapped_column(String(255), default="", nullable=False)
    items: MappedColumn[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: MappedColumn[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False
    )


class ChangelogSessionState(Model):
    """某个会话最后展示过的更新公告。"""

    __tablename__ = "suggar_changelog_state"

    session_id: MappedColumn[str] = mapped_column(String(255), primary_key=True)
    last_key: MappedColumn[str] = mapped_column(String(64), default="", nullable=False)
    updated_at: MappedColumn[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False
    )
