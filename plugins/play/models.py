"""玩法数据模型：海龟汤对局与今日鱼抽取记录。"""

from __future__ import annotations

from datetime import datetime

from nonebot_plugin_orm import Model
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

__all__ = ["DailyFishDraw", "SoupSession"]

STATUS_ACTIVE = "active"
STATUS_SOLVED = "solved"
STATUS_REVEALED = "revealed"
STATUS_CANCELLED = "cancelled"
STATUS_EXPIRED = "expired"


class SoupSession(Model):
    """一局海龟汤；同一会话同时只允许一条 ``active``。"""

    __tablename__ = "suggar_play_soup_session"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    #  会话主键：group_{群号} / user_{QQ号}，与聊天插件的 session_id 一致
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    #  题库条目 key；模型自拟的题统一记 "custom"
    card_key: Mapped[str] = mapped_column(String(64), default="")
    #  bank = 内置题库；custom = 模型自拟
    source: Mapped[str] = mapped_column(String(16), default="bank")
    surface: Mapped[str] = mapped_column(Text, nullable=False)
    truth: Mapped[str] = mapped_column(Text, nullable=False)
    #  JSON 数组文本，元素为提示文本
    hints: Mapped[str] = mapped_column(Text, default="[]")
    #  active / solved / revealed / cancelled / expired
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    #  active 时等于 session_id，其余状态为 NULL；配合唯一约束保证同一会话只有一条 active
    active_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None
    )
    started_by: Mapped[str] = mapped_column(String(64), default="")
    started_by_name: Mapped[str] = mapped_column(String(128), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_suggar_play_soup_session_uni_status", "session_id", "status"),
        UniqueConstraint(
            "active_key", name="uq_suggar_play_soup_session_active_key"
        ),
        CheckConstraint(
            "(status = 'active' AND active_key IS NOT NULL "
            "AND active_key = session_id) "
            "OR (status != 'active' AND active_key IS NULL)",
            name="ck_suggar_play_soup_session_active_key",
        ),
    )


class DailyFishDraw(Model):
    """每位用户每天的今日鱼抽取记录（一人一天一条）。"""

    __tablename__ = "suggar_play_daily_fish"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    #  用户主键：to_uuid(QQ号) 的 32 位 hex，与 value/UserModel 口径一致
    user_key: Mapped[str] = mapped_column(String(64), nullable=False)
    #  抽卡日期（北京时间 YYYY-MM-DD）
    draw_date: Mapped[str] = mapped_column(String(10), nullable=False)
    fish_id: Mapped[str] = mapped_column(String(64), nullable=False)
    is_new: Mapped[bool] = mapped_column(Boolean, default=False)
    #  抽完之后连续重复的次数；达到保底阈值后下一次必出未收集
    pity: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    __table_args__ = (
        UniqueConstraint(
            "user_key", "draw_date", name="uq_suggar_play_daily_fish_user_date"
        ),
        Index("idx_suggar_play_daily_fish_user", "user_key"),
    )
