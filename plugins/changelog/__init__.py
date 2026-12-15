"""更新日志指令：把最近的更新公告以合并转发发出，支持指定条数与日期范围。

公告内容以 localstore 配置目录下的 changelog.json 为编辑入口，同步后存进数据库；
/changelog（含别名）不需要 @ 也能触发，每次调用都会返回符合条件的公告。
"""

from __future__ import annotations

from datetime import date

from amrita import get_amrita_config
from amrita.plugins.menu.models import MatcherData
from amrita.plugins.perm.API.admin import is_lp_admin_for
from amrita.utils.send import send_forward_msg
from nonebot import get_driver, logger, on_command, require
from nonebot.adapters.onebot.v11 import (
    Bot,
    MessageEvent,
    MessageSegment,
)
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule

require("nonebot_plugin_orm")
require("nonebot_plugin_localstore")
require("amrita.plugins.perm")
require("menu")

from nonebot_plugin_orm import get_session

from .content import ChangelogEntry
from .ops import (
    count_entries,
    ensure_local_file,
    format_entry,
    get_latest_entry,
    is_valid_date,
    load_local_entries,
    query_entries,
    set_local_entry,
    sync_from_local,
)

__plugin_meta__ = PluginMetadata(
    type="application",
    name="更新日志",
    description="查看与发布最近的更新公告",
    usage="/changelog [条数] [起始日期~结束日期]（或 /更新日志）",
)

__all__ = ["load_local_entries"]

MAX_QUERY_ENTRIES = 20
_QUERY_USAGE = (
    "用法：/changelog [条数] [起始日期~结束日期]\n"
    "例如 /changelog 3、/changelog 2026-12-01~2026-12-15、/changelog 5 2026-12-01"
)


@get_driver().on_startup
async def prepare_changelog_file() -> None:
    """启动时就在 localstore 配置目录下准备好 changelog.json，方便提前编辑。"""
    ensure_local_file()


def _command_rest(event: MessageEvent) -> str:
    """取 /changelog 命令之后的部分（含别名，大小写不敏感）。"""
    text = event.get_plaintext().strip()
    for prefix in get_driver().config.command_start:
        for name in ("changelog", "更新日志", "更新公告"):
            head = f"{prefix}{name}"
            if text[: len(head)].lower() == head.lower():
                return text[len(head) :].strip()
    return ""


def _parse_query(raw: str) -> tuple[int | None, str | None, str | None, bool] | None:
    """解析查询参数，返回 (条数, 起始日期, 结束日期, 是否显式带参数)；非法时返回 None。

    支持：条数、`起始~结束`（也认 `..`）、单个日期（从该日起至今）、两个空格分隔的日期；
    条数与日期条件可以同时出现。
    """
    raw = raw.strip()
    if not raw:
        return None, None, None, False
    limit: int | None = None
    start: str | None = None
    end: str | None = None
    dates: list[str] = []
    for token in raw.split():
        if "~" in token or ".." in token:
            sep = "~" if "~" in token else ".."
            parts = token.split(sep)
            if (
                len(parts) != 2
                or not all(is_valid_date(part) for part in parts)
                or start is not None
                or end is not None
            ):
                return None
            start, end = sorted(parts)
        elif token.isascii() and token.isdigit():
            if limit is not None:
                return None
            limit = max(1, min(int(token), MAX_QUERY_ENTRIES))
        elif is_valid_date(token):
            dates.append(token)
        else:
            return None
    if dates:
        if start is not None or end is not None or len(dates) > 2:
            return None
        if len(dates) == 1:
            start = dates[0]
            #  单个日期表示从该日起至今，不把未来日期的公告算进来
            end = date.today().isoformat()
        else:
            start, end = sorted(dates)
    return limit, start, end, True


@on_command(
    "changelog",
    aliases={"更新日志", "更新公告"},
    block=True,
    priority=5,
    state=dict(
        MatcherData(
            name="更新日志",
            description="查看最近的更新公告，可指定条数与日期范围",
            usage="/changelog [条数] [起始日期~结束日期]",
        )
    ),
).handle()
async def _(bot: Bot, event: MessageEvent, matcher: Matcher):
    parsed = _parse_query(_command_rest(event))
    if parsed is None:
        await matcher.finish(_QUERY_USAGE)
        return
    limit, start_date, end_date, explicit = parsed
    async with get_session() as session:
        snapshot, _, _, _ = await sync_from_local(session)
        if not snapshot.ok:
            if explicit:
                await matcher.finish("changelog.json 无法解析，暂时看不到更新日志。")
            else:
                await matcher.finish()
            return
        if explicit:
            rows = await query_entries(
                session,
                limit=limit if limit is not None else MAX_QUERY_ENTRIES,
                start_date=start_date,
                end_date=end_date,
            )
            title = snapshot.title
            texts = [format_entry(row) for row in rows]
        else:
            latest = await get_latest_entry(session)
            if latest is None:
                await matcher.finish("暂无更新日志。")
                return
            title = snapshot.title
            texts = [format_entry(latest)]

    if not texts:
        await matcher.finish("该条件下没有更新日志。")
        return
    try:
        await send_forward_msg(
            bot,
            event,
            get_amrita_config().bot_name,
            str(event.self_id),
            [MessageSegment.text(title)]
            + [MessageSegment.text(text) for text in texts],
        )
    except Exception as exc:
        logger.warning(f"更新日志合并转发失败：{exc!r}")


async def _is_publish(event: MessageEvent) -> bool:
    """判断消息是不是 /changelog publish（含命令别名，取命令后的首个词判断）。"""
    rest = _command_rest(event)
    parts = rest.split(None, 1)
    return bool(parts) and parts[0].lower() == "publish"


@on_command(
    "changelog",
    aliases={"更新日志", "更新公告"},
    rule=Rule(_is_publish),
    block=True,
    priority=4,
    state=dict(
        MatcherData(
            name="发布更新日志",
            description="管理员发布更新日志：可带正文（首行为标题，其余行作条目）或同步本地 changelog.json",
            usage="/changelog publish [正文]",
            related="更新日志",
            show_if="lp.admin",
        )
    ),
).handle()
async def _(event: MessageEvent, matcher: Matcher):
    await _publish(event, matcher)


async def _publish(event: MessageEvent, matcher: Matcher) -> None:
    """管理员发布公告：带正文时先写入今天的公告，再同步 changelog.json 进数据库。"""
    if not await is_lp_admin_for(event):
        #  非管理员静默忽略，不回复
        return
    parts = _command_rest(event).split(None, 1)
    content = parts[1].strip() if len(parts) > 1 else ""
    if content:
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        title = lines[0][:255]
        items = lines[1:]
        source_id = getattr(event, "message_id", None)
        source_time = getattr(event, "time", None)
        try:
            updated = set_local_entry(
                ChangelogEntry(date=date.today().isoformat(), title=title, items=items),
                source_id=source_id if isinstance(source_id, int) else None,
                source_time=source_time if isinstance(source_time, int) else None,
            )
        except Exception as exc:
            logger.warning(f"写入更新日志文件失败：{exc!r}")
            await matcher.finish("changelog.json 无法解析，未发布任何内容。")
            return
        if not updated:
            await matcher.finish("检测到较旧的发布请求，已忽略。")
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
        await matcher.finish(
            "没有可发布的更新日志，请写入 changelog.json 或使用 /changelog publish <正文>。"
        )
        return
    await matcher.finish(
        f"更新日志已发布（新增 {added} 条，更新 {updated} 条，删除 {removed} 条，共 {total} 条）。\n"
        f"当前最新：\n{latest_text}"
    )
