"""今日鱼：每日一抽、保底与图鉴统计。

每人每天一条记录，按北京时间切日；重复抽到同一条只累积 EX 等级，
连续重复达到阈值后下一次保底抽中未收集的鱼。同一用户的读改写用进程内锁
串行化，并由 (user_key, draw_date) 唯一约束兜底。
"""

from __future__ import annotations

import asyncio
import random
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from nonebot_plugin_orm import AsyncSession
from pytz import timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .content import FISH_BY_ID, FISH_CARDS, RARITY_ORDER, FishCard
from .models import DailyFishDraw

__all__ = [
    "DailyFishResult",
    "ensure_daily_fish",
    "format_collection",
    "format_today_result",
    "get_collection_counts",
    "get_draw_for_date",
    "list_draws",
    "pick_fish",
    "today_str",
]

_SHANGHAI = timezone("Asia/Shanghai")
_RNG = random.Random()
_USER_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _lock_for(user_key: str) -> asyncio.Lock:
    return _USER_LOCKS[user_key]


@dataclass(slots=True)
class DailyFishResult:
    """一次今日鱼结果（新抽或回看当天已有的记录）。"""

    draw: DailyFishDraw
    card: FishCard
    created: bool
    is_new: bool
    ex_level: int
    collected: int
    total: int


def today_str() -> str:
    """按北京时间取今天的日期字符串。"""
    return datetime.now(_SHANGHAI).strftime("%Y-%m-%d")


def pick_fish(
    counts: Mapping[str, int],
    pity: int,
    *,
    pity_limit: int = 5,
    rng: random.Random | None = None,
) -> tuple[FishCard, bool, int]:
    """按稀有度权重抽一张鱼，返回 ``(卡片, 是否新收集, 抽后的连续重复计数)``。"""
    chooser = rng if rng is not None else _RNG
    uncollected = [card for card in FISH_CARDS if card.id not in counts]
    if pity_limit > 0 and pity >= pity_limit and uncollected:
        pool = uncollected
    else:
        pool = list(FISH_CARDS)
    card = chooser.choices(pool, weights=[item.weight for item in pool], k=1)[0]
    is_new = card.id not in counts
    return card, is_new, 0 if is_new else pity + 1


def _result_from(
    row: DailyFishDraw, history: list[DailyFishDraw], *, created: bool
) -> DailyFishResult:
    card = FISH_BY_ID.get(row.fish_id)
    if card is None:
        #  题库删过条目时用 id 兜底，保证旧记录仍能展示
        card = FishCard(
            row.fish_id, row.fish_id, "未知", 0.0, "这条鱼已经不在图鉴里了。"
        )
    ex_level = sum(
        1
        for item in history
        if item.fish_id == row.fish_id and item.draw_date < row.draw_date
    )
    #  只统计当前图鉴里仍存在的鱼，避免已退役的 id 让进度超过 100%
    collected = len({item.fish_id for item in history if item.fish_id in FISH_BY_ID})
    return DailyFishResult(
        draw=row,
        card=card,
        created=created,
        is_new=row.is_new,
        ex_level=ex_level,
        collected=collected,
        total=len(FISH_CARDS),
    )


async def list_draws(session: AsyncSession, user_key: str) -> list[DailyFishDraw]:
    """按日期正序取某用户的全部抽取记录。"""
    stmt = (
        select(DailyFishDraw)
        .where(DailyFishDraw.user_key == user_key)
        .order_by(DailyFishDraw.draw_date)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_draw_for_date(
    session: AsyncSession, user_key: str, date: str
) -> DailyFishDraw | None:
    """查某用户某天有没有抽过。"""
    stmt = select(DailyFishDraw).where(
        DailyFishDraw.user_key == user_key,
        DailyFishDraw.draw_date == date,
    )
    return (await session.execute(stmt)).scalars().first()


async def get_collection_counts(session: AsyncSession, user_key: str) -> dict[str, int]:
    """某用户每条鱼抽到过几次（只统计仍在图鉴里的鱼）。"""
    draws = await list_draws(session, user_key)
    return {
        fish_id: count
        for fish_id, count in Counter(item.fish_id for item in draws).items()
        if fish_id in FISH_BY_ID
    }


async def ensure_daily_fish(
    session: AsyncSession,
    user_key: str,
    date: str,
    *,
    pity_limit: int = 5,
    rng: random.Random | None = None,
) -> DailyFishResult:
    """返回今天的今日鱼；当天还没有记录时抽一条并落到库里。

    同一用户的检查、抽取与插入在进程内串行执行；万一被别的连接抢先写入，
    唯一约束冲突时回滚并返回已经存在的那条记录。
    """
    async with _lock_for(user_key):
        history = await list_draws(session, user_key)
        for item in history:
            if item.draw_date == date:
                return _result_from(item, history, created=False)
        counts = Counter(item.fish_id for item in history)
        last_pity = history[-1].pity if history else 0
        card, is_new, pity_after = pick_fish(
            counts, last_pity, pity_limit=pity_limit, rng=rng
        )
        #  commit 会让已加载的行过期，提交后再读 history 属性会触发同步懒加载
        #  （异步会话下直接抛 MissingGreenlet），先把结果要用的统计量算好
        ex_level = sum(
            1
            for item in history
            if item.fish_id == card.id and item.draw_date < date
        )
        collected_ids = {
            item.fish_id for item in history if item.fish_id in FISH_BY_ID
        }
        if card.id in FISH_BY_ID:
            collected_ids.add(card.id)
        row = DailyFishDraw(
            user_key=user_key,
            draw_date=date,
            fish_id=card.id,
            is_new=is_new,
            pity=pity_after,
            created_at=datetime.now(),
        )
        session.add(row)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            history = await list_draws(session, user_key)
            for item in history:
                if item.draw_date == date:
                    return _result_from(item, history, created=False)
            raise
        await session.refresh(row)
        return DailyFishResult(
            draw=row,
            card=card,
            created=True,
            is_new=is_new,
            ex_level=ex_level,
            collected=len(collected_ids),
            total=len(FISH_CARDS),
        )


def _status_tag(result: DailyFishResult) -> str:
    if result.is_new:
        return "新收集"
    return f"重复，EX Lv.{result.ex_level}"


def format_today_result(result: DailyFishResult) -> str:
    """daily_fish（today）工具返回。"""
    card = result.card
    return (
        f"今日鱼（{result.draw.draw_date}）：{card.name}【{card.rarity}】{_status_tag(result)}\n"
        f"评语：{card.comment}\n"
        f"图鉴进度：{result.collected}/{result.total}"
    )


def format_collection(counts: Mapping[str, int]) -> str:
    """daily_fish（collection）工具返回：按稀有度分组的完整图鉴（含未收集的鱼）。"""
    collected = sum(
        1 for fish_id, count in counts.items() if fish_id in FISH_BY_ID and count > 0
    )
    lines = [f"今日鱼图鉴（已收集 {collected}/{len(FISH_CARDS)}）："]
    for rarity in RARITY_ORDER:
        cards = [card for card in FISH_CARDS if card.rarity == rarity]
        parts: list[str] = []
        for card in cards:
            count = counts.get(card.id, 0)
            if count <= 0:
                parts.append(f"{card.name}（未收集）")
            elif count == 1:
                parts.append(card.name)
            else:
                parts.append(f"{card.name}×{count}")
        lines.append(f"· {rarity}：" + "、".join(parts))
    return "\n".join(lines)
