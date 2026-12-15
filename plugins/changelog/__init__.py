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
from amrita.plugins.perm.API.admin import is_lp_admin_for
from amrita.utils.send import send_forward_msg
from nonebot import get_driver, logger, on_command, require
from nonebot.adapters.onebot.v11 import (
    Bot,
    GroupMessageEvent,
    MessageEvent,
    MessageSegment,
    PrivateMessageEvent,
)
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule, to_me

require("nonebot_plugin_orm")
require("nonebot_plugin_localstore")
require("amrita.plugins.perm")
require("menu")

from nonebot_plugin_orm import get_session

from .ops import (
    claim_shown,
    count_entries,
    ensure_local_file,
    format_entry,
    get_cursor,
    get_latest_entry,
    load_local_entries,
    revert_shown,
    row_digest,
    sync_from_local,
)

__plugin_meta__ = PluginMetadata(
    type="application",
    name="更新日志",
    description="查看与发布最近的更新公告",
    usage="/changelog（或 /更新日志）",
)

__all__ = ["dedup_scope", "load_local_entries"]

_SESSION_LOCKS: defaultdict[tuple[str, str], asyncio.Lock] = defaultdict(asyncio.Lock)


@get_driver().on_startup
async def prepare_changelog_file() -> None:
    """启动时就在 localstore 配置目录下准备好 changelog.json，方便提前编辑。"""
    ensure_local_file()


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
        async with get_session() as session:
            snapshot, _, _, _ = await sync_from_local(session)
            if not snapshot.ok:
                await matcher.finish()
                return
            latest = await get_latest_entry(session)
            if latest is None:
                await matcher.finish()
                return
            digest = row_digest(latest)
            cursor = await get_cursor(session, group_id, user_id)
            if (
                cursor.exists
                and cursor.last_key == latest.entry_key
                and cursor.last_digest == digest
            ):
                await matcher.finish()
                return
            entry_key = latest.entry_key
            text = format_entry(latest)
            title = snapshot.title
            claimed = await claim_shown(
                session, group_id, user_id, entry_key, digest, cursor
            )
            if not claimed:
                #  其它进程已经认领了这次展示，避免重复发送
                await matcher.finish()
                return

        try:
            await send_forward_msg(
                bot,
                event,
                get_amrita_config().bot_name,
                str(event.self_id),
                [MessageSegment.text(title), MessageSegment.text(text)],
            )
        except Exception as exc:
            #  转发可能已经送达、只是回执超时，这里不再补发纯文本，避免重复；
            #  退回已认领的游标，下一次触发会重试
            logger.warning(f"更新日志合并转发失败，已退回游标：{exc!r}")
            async with get_session() as session:
                await revert_shown(
                    session, group_id, user_id, entry_key, digest, cursor
                )
            return


async def _is_publish(event: MessageEvent) -> bool:
    """判断消息是不是 /changelog publish（含命令别名，大小写不敏感）。"""
    text = event.get_plaintext().strip()
    for prefix in get_driver().config.command_start:
        for name in ("changelog", "更新日志", "更新公告"):
            head = f"{prefix}{name}"
            if text[: len(head)].lower() == head.lower():
                return text[len(head) :].strip().lower() == "publish"
    return False


@on_command(
    "changelog",
    aliases={"更新日志", "更新公告"},
    rule=to_me() & Rule(_is_publish),
    block=True,
    priority=4,
    state=dict(
        MatcherData(
            name="发布更新日志",
            description="管理员把本地 changelog.json 同步发布进数据库",
            usage="/changelog publish",
            related="更新日志",
            show_if="lp.admin",
        )
    ),
).handle()
async def _(event: MessageEvent, matcher: Matcher):
    await _publish(event, matcher)


async def _publish(event: MessageEvent, matcher: Matcher) -> None:
    """管理员把 localstore 配置目录下的 changelog.json 同步发布进数据库。"""
    if not await is_lp_admin_for(event):
        #  非管理员静默忽略，不回复
        return
    async with get_session() as session:
        snapshot, added, updated, removed = await sync_from_local(session)
        if not snapshot.ok:
            await matcher.finish("changelog.json 无法解析，未发布任何内容。")
            return
        latest = await get_latest_entry(session)
        total = await count_entries(session)
        latest_text = format_entry(latest) if latest is not None else ""
    if latest is None:
        await matcher.finish("没有可发布的更新日志，请检查 changelog.json。")
        return
    await matcher.finish(
        f"更新日志已发布（新增 {added} 条，更新 {updated} 条，删除 {removed} 条，共 {total} 条）。\n"
        f"当前最新：\n{latest_text}"
    )
