"""海龟汤对局的状态存取与文本拼装。

所有读写都显式接收 ``AsyncSession``，调用方负责开启会话与处理异常；同一会话
的读改写用进程内锁串行化，超时/结束都用条件更新落库，避免并发时互相覆盖。
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timedelta

from nonebot_plugin_orm import AsyncSession
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from .content import SoupCard
from .models import (
    STATUS_ACTIVE,
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_REVEALED,
    STATUS_SOLVED,
    SoupSession,
)

__all__ = [
    "RETRY_WINDOW_MINUTES",
    "finish_soup",
    "format_soup_end",
    "format_soup_start",
    "format_soup_status",
    "get_active_soup",
    "get_recent_finished_soup",
    "hints_of",
    "recent_card_keys",
    "start_soup",
]

RETRY_WINDOW_MINUTES = 10
"""一局结束后这段时间内，soup_end / soup_status 仍能取回本局结果（幂等重试）。"""

_OUTCOME_TO_STATUS = {
    "solved": STATUS_SOLVED,
    "reveal": STATUS_REVEALED,
    "cancel": STATUS_CANCELLED,
}

_START_ATTEMPTS = 3

_SESSION_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _lock_for(session_id: str) -> asyncio.Lock:
    return _SESSION_LOCKS[session_id]


def _ttl(ttl_minutes: int) -> timedelta:
    #  配置被改成 0 或负数时按最短 1 分钟算，避免新开的局下一轮就过期
    return timedelta(minutes=max(ttl_minutes, 1))


def hints_of(row: SoupSession) -> list[str]:
    """解析提示列表；历史脏数据解析失败时按无提示处理。"""
    try:
        raw = json.loads(row.hints or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]


def _elapsed_text(started_at: datetime, now: datetime) -> str:
    minutes = max(int((now - started_at).total_seconds() // 60), 0)
    if minutes < 60:
        return f"{minutes} 分钟"
    return f"{minutes // 60} 小时 {minutes % 60} 分钟"


async def _find_active(
    session: AsyncSession,
    session_id: str,
    *,
    ttl_minutes: int,
    now: datetime,
) -> SoupSession | None:
    """不加锁的内部版本：查进行中的一局，超时的用条件更新标成过期。"""
    stmt = (
        select(SoupSession)
        .where(
            SoupSession.session_id == session_id,
            SoupSession.status == STATUS_ACTIVE,
        )
        .order_by(SoupSession.id.desc())
        .limit(1)
    )
    row = (await session.execute(stmt)).scalars().first()
    if row is None:
        return None
    if now - row.started_at > _ttl(ttl_minutes):
        await session.execute(
            update(SoupSession)
            .where(SoupSession.id == row.id, SoupSession.status == STATUS_ACTIVE)
            .values(status=STATUS_EXPIRED, ended_at=now, active_key=None)
        )
        await session.commit()
        return None
    return row


async def get_active_soup(
    session: AsyncSession,
    session_id: str,
    *,
    ttl_minutes: int = 120,
    now: datetime | None = None,
) -> SoupSession | None:
    """返回会话里进行中的一局；超过 TTL 的会被标记过期并视为没有。"""
    moment = now or datetime.now()
    async with _lock_for(session_id):
        return await _find_active(
            session, session_id, ttl_minutes=ttl_minutes, now=moment
        )


async def get_recent_finished_soup(
    session: AsyncSession,
    session_id: str,
    *,
    window_minutes: int = RETRY_WINDOW_MINUTES,
    now: datetime | None = None,
) -> SoupSession | None:
    """取最近一场在窗口内结束的对局，供 soup_end / soup_status 幂等重试。"""
    moment = now or datetime.now()
    stmt = (
        select(SoupSession)
        .where(
            SoupSession.session_id == session_id,
            SoupSession.ended_at.is_not(None),
        )
        .order_by(SoupSession.ended_at.desc(), SoupSession.id.desc())
        .limit(1)
    )
    row = (await session.execute(stmt)).scalars().first()
    if row is None or row.ended_at is None:
        return None
    if moment - row.ended_at > timedelta(minutes=max(window_minutes, 1)):
        return None
    return row


async def recent_card_keys(
    session: AsyncSession, session_id: str, *, limit: int = 5
) -> list[str]:
    """取本会话最近几局用过的题库 key，抽题时避开。"""
    stmt = (
        select(SoupSession.card_key)
        .where(
            SoupSession.session_id == session_id,
            SoupSession.source == "bank",
            SoupSession.card_key != "",
        )
        .order_by(SoupSession.id.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def start_soup(
    session: AsyncSession,
    session_id: str,
    *,
    card: SoupCard,
    card_key: str,
    source: str,
    starter_key: str = "",
    starter_name: str = "",
    ttl_minutes: int = 120,
    now: datetime | None = None,
) -> tuple[SoupSession, bool]:
    """开始一局；已有进行中的一局时不覆盖，返回 ``(已有对局, False)``。"""
    moment = now or datetime.now()
    async with _lock_for(session_id):
        for attempt in range(_START_ATTEMPTS):
            active = await _find_active(
                session, session_id, ttl_minutes=ttl_minutes, now=moment
            )
            if active is not None:
                return active, False
            row = SoupSession(
                session_id=session_id,
                card_key=card_key,
                source=source,
                surface=card.surface,
                truth=card.truth,
                hints=json.dumps(list(card.hints), ensure_ascii=False),
                status=STATUS_ACTIVE,
                active_key=session_id,
                started_by=starter_key,
                started_by_name=starter_name,
                started_at=moment,
            )
            session.add(row)
            try:
                await session.commit()
            except IntegrityError:
                #  别的进程抢先开了一局：返回已有的那条；若没有 active 却仍冲突，
                #  说明 active_key 被已结束的旧行占着（旧版 worker 不会清 key），清掉再重试
                await session.rollback()
                active = await _find_active(
                    session, session_id, ttl_minutes=ttl_minutes, now=moment
                )
                if active is not None:
                    return active, False
                await session.execute(
                    update(SoupSession)
                    .where(
                        SoupSession.active_key == session_id,
                        SoupSession.status != STATUS_ACTIVE,
                    )
                    .values(active_key=None)
                )
                await session.commit()
                continue
            except OperationalError:
                #  SQLite 并发写（SQLITE_BUSY / SQLITE_BUSY_SNAPSHOT）：回滚后稍等重试
                await session.rollback()
                if attempt == _START_ATTEMPTS - 1:
                    raise
                await asyncio.sleep(0.05 * (attempt + 1))
                continue
            await session.refresh(row)
            return row, True
        raise RuntimeError("海龟汤开局多次冲突，请稍后再试")


async def finish_soup(
    session: AsyncSession,
    row: SoupSession,
    outcome: str,
    *,
    now: datetime | None = None,
) -> SoupSession:
    """结束一局：只改写仍处于 active 的记录，重复或并发调用不覆盖首次结果。"""
    moment = now or datetime.now()
    status = _OUTCOME_TO_STATUS.get(outcome, STATUS_REVEALED)
    async with _lock_for(row.session_id):
        await session.execute(
            update(SoupSession)
            .where(SoupSession.id == row.id, SoupSession.status == STATUS_ACTIVE)
            .values(status=status, ended_at=moment, active_key=None)
        )
        await session.commit()
        await session.refresh(row)
        return row


def _hints_lines(row: SoupSession) -> str:
    hints = hints_of(row)
    if not hints:
        return "（无预设提示，可自行按汤底给方向性提示）"
    return "\n".join(f"{index + 1}. {hint}" for index, hint in enumerate(hints))


def format_soup_start(row: SoupSession) -> str:
    """soup_start 工具返回：给模型的开局信息，可直接转述汤面。"""
    return (
        "海龟汤已开局，由你担任主持人。\n"
        f"汤面：{row.surface}\n"
        f"汤底（仅你可见，严禁直接说出、复述或翻译原文）：{row.truth}\n"
        f"提示（按顺序、一次一条，给过的不重复）：\n{_hints_lines(row)}\n"
        "规则：每次只回答「是」「不是」「无关」或「是也不是」；"
        "有人说出真相时调用 soup_end（outcome=solved），有人放弃时调用 soup_end（outcome=reveal）。"
    )


def format_soup_status(row: SoupSession, *, now: datetime | None = None) -> str:
    """soup_status 工具返回：给模型的当前对局摘要。"""
    moment = now or datetime.now()
    return (
        f"海龟汤进行中（已进行 {_elapsed_text(row.started_at, moment)}）：\n"
        f"汤面：{row.surface}\n"
        f"汤底（仅你可见）：{row.truth}\n"
        f"提示：\n{_hints_lines(row)}"
    )


def format_soup_end(row: SoupSession) -> str:
    """soup_end 工具返回：仅已猜出/已公布时给出汤底；取消的局不泄露答案。"""
    moment = row.ended_at or datetime.now()
    if row.status == STATUS_CANCELLED:
        return (
            f"本局已取消（用时 {_elapsed_text(row.started_at, moment)}）。\n"
            f"汤面：{row.surface}\n"
            "这局不再公布汤底，也不需要继续主持；想玩的话可以重新开一局。"
        )
    label = {
        STATUS_SOLVED: "已猜出",
        STATUS_REVEALED: "已公布",
    }.get(row.status, "已结束")
    return (
        f"本局{label}（用时 {_elapsed_text(row.started_at, moment)}）。\n"
        f"汤面：{row.surface}\n"
        f"汤底：{row.truth}\n"
        "请用你自己的话把汤底公布给群友，别直接照搬这段提示。"
    )
