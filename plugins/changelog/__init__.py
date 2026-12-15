"""更新日志指令：被 @ / 回复 / 私聊时把最新一条更新公告以合并转发发出。

公告内容以 localstore 配置目录下的 changelog.json 为编辑入口，同步后存进数据库；
数据库里按去重作用域（群聊按群号、私聊按 QQ 号）记录最后展示过的公告，
已展示过或公告为空时静默不回复。
"""

from __future__ import annotations

import asyncio
from collections import defaultdict

from amrita import get_amrita_config
from amrita.plugins.menu.models import MatcherData
from amrita.utils.send import send_forward_msg
from nonebot import logger, on_command, require
from nonebot.adapters.onebot.v11 import (
    Bot,
    GroupMessageEvent,
    MessageEvent,
    MessageSegment,
    PrivateMessageEvent,
)
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata
from nonebot.rule import to_me

require("nonebot_plugin_orm")
require("nonebot_plugin_localstore")
require("menu")

from nonebot_plugin_orm import get_session

from .ops import (
    format_entry,
    get_last_shown,
    get_latest_entry,
    load_local_entries,
    mark_shown,
    sync_entries,
)

__plugin_meta__ = PluginMetadata(
    type="application",
    name="更新日志",
    description="查看最近的更新公告",
    usage="/changelog（或 /更新日志）",
)

__all__ = ["dedup_scope", "load_local_entries"]

_SESSION_LOCKS: defaultdict[tuple[str, str], asyncio.Lock] = defaultdict(asyncio.Lock)


def dedup_scope(event: MessageEvent) -> tuple[str, str]:
    """公告去重作用域：群聊只按群（纯群号），私聊只按人（纯 QQ 号）。

    两条作用域落在同一行表的不同主键形态上：
    群聊 (群号, "")，私聊 ("", QQ 号)，互不冲突。
    """
    if isinstance(event, GroupMessageEvent):
        return str(event.group_id), ""
    if isinstance(event, PrivateMessageEvent):
        return "", str(event.user_id)
    return "", str(event.get_user_id())


@on_command(
    "changelog",
    aliases={"更新日志", "更新公告"},
    rule=to_me(),
    block=True,
    priority=5,
    state=dict(
        MatcherData(
            name="更新日志",
            description="查看最近的更新公告",
            usage="/changelog",
        )
    ),
).handle()
async def _(bot: Bot, event: MessageEvent, matcher: Matcher):
    group_id, user_id = dedup_scope(event)
    async with _SESSION_LOCKS[(group_id, user_id)]:
        entries = load_local_entries()
        async with get_session() as session:
            await sync_entries(session, entries)
            latest = await get_latest_entry(session)
            if latest is None:
                await matcher.finish()
                return
            if await get_last_shown(session, group_id, user_id) == latest.entry_key:
                await matcher.finish()
                return
            entry_key = latest.entry_key
            text = format_entry(latest)

        try:
            await send_forward_msg(
                bot,
                event,
                get_amrita_config().bot_name,
                str(event.self_id),
                [MessageSegment.text(text)],
            )
        except Exception as exc:
            logger.warning(f"更新日志合并转发失败，降级为纯文本：{exc!r}")
            try:
                await bot.send(event, text)
            except Exception as exc2:
                logger.error(f"更新日志发送失败：{exc2!r}")
                return

        async with get_session() as session:
            await mark_shown(session, group_id, user_id, entry_key)
