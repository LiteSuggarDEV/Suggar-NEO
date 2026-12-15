"""聊天请求钩子：记录发言者身份，并把静态玩法教程拼进 system prompt。

只往 system prompt 追加固定文本（工具教程，按开关拼装，不随轮次变化），
动态状态一律走工具返回值；用户消息属于不可信源，不做任何改动。
"""

from __future__ import annotations

from amrita.plugins.chat.events import ChatRequestEvent, on_chat_request
from nonebot import logger

from suggar_utils.config import config_manager

from .actor import resolve_actor, set_current_actor
from .content import build_play_guide

__all__ = ["inject_play_guide"]


@on_chat_request(priority=10, block=False).handle()
async def inject_play_guide(event: ChatRequestEvent) -> None:
    """消息合成完成、构建 ChatObject 前记下发言者，并补上静态玩法教程。"""
    try:
        set_current_actor(resolve_actor(event.event, event.session_id))
    except Exception as exc:
        logger.warning(f"play 插件解析发言者失败，本次跳过：{exc!r}")
        set_current_actor(None)
    cfg = config_manager.config.play
    if not cfg.enable:
        return
    guide = build_play_guide(
        soup_enabled=cfg.soup_enable, daily_enabled=cfg.daily_fish_enable
    )
    if not guide:
        return
    content = event.train.get("content")
    if isinstance(content, str) and content:
        event.train["content"] = f"{content}\n{guide}"
    else:
        event.train["content"] = guide
