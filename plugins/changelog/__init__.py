"""更新日志指令：被 @ / 回复 / 私聊时把最近的更新公告以合并转发发出。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from amrita import get_amrita_config
from amrita.plugins.menu.models import MatcherData
from amrita.utils.send import send_forward_msg
from nonebot import logger, on_command, require
from nonebot.adapters.onebot.v11 import Bot, MessageEvent, MessageSegment
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata
from nonebot.rule import to_me

require("menu")

__plugin_meta__ = PluginMetadata(
    type="application",
    name="更新日志",
    description="查看最近的更新公告",
    usage="/changelog（或 /更新日志）",
)

__all__ = ["load_changelog"]

_DATA_FILE = Path(__file__).with_name("changelog.json")
_MAX_ENTRIES = 5


@dataclass(slots=True)
class ChangelogEntry:
    date: str
    title: str
    items: list[str]


def load_changelog() -> tuple[str, list[ChangelogEntry]]:
    """读取仓库随附的 changelog.json；文件缺失或格式不对时返回空列表。"""
    try:
        raw = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning(f"读取更新日志失败：{exc!r}")
        return "Suggar-NEO 更新日志", []
    title = str(raw.get("title") or "Suggar-NEO 更新日志")
    entries: list[ChangelogEntry] = []
    for item in raw.get("entries") or []:
        if not isinstance(item, dict):
            continue
        lines = [str(line) for line in item.get("items") or [] if str(line).strip()]
        if not lines:
            continue
        entries.append(
            ChangelogEntry(
                date=str(item.get("date") or ""),
                title=str(item.get("title") or ""),
                items=lines,
            )
        )
    return title, entries


def _render_entries(entries: list[ChangelogEntry]) -> list[MessageSegment]:
    nodes: list[MessageSegment] = []
    for entry in entries:
        lines = [f"【{entry.date}】{entry.title}".strip()]
        lines.extend(f"· {line}" for line in entry.items)
        nodes.append(MessageSegment.text("\n".join(lines)))
    return nodes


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
    title, entries = load_changelog()
    if not entries:
        await matcher.finish("暂时没有更新日志。")
    shown = entries[:_MAX_ENTRIES]
    nodes = _render_entries(shown)
    plain = "\n\n".join(str(seg.data.get("text", "")) for seg in nodes)
    try:
        await send_forward_msg(
            bot,
            event,
            get_amrita_config().bot_name,
            str(event.self_id),
            nodes,
        )
    except Exception as exc:
        logger.warning(f"更新日志合并转发失败，降级为纯文本：{exc!r}")
        await matcher.finish(f"{title}\n\n{plain}")
