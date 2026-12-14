"""当前请求的发言者身份。

工具的入参只有模型给的结构化数据，拿不到原始消息事件；聊天入口的
``ChatRequestEvent`` 钩子把发言者写进 ``ContextVar``，同一请求内的工具调用
即可取回身份。
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass

from nonebot.adapters.onebot.v11 import MessageEvent
from nonebot_plugin_value.uuid_lib import to_uuid

__all__ = [
    "PlayActor",
    "get_current_actor",
    "resolve_actor",
    "set_current_actor",
]


@dataclass(frozen=True, slots=True)
class PlayActor:
    """一次请求的发言者快照。"""

    user_key: str
    user_id: str
    nickname: str
    session_id: str


_current_actor: ContextVar[PlayActor | None] = ContextVar(
    "suggar_play_actor", default=None
)


def set_current_actor(actor: PlayActor | None) -> None:
    _current_actor.set(actor)


def get_current_actor() -> PlayActor | None:
    return _current_actor.get()


def resolve_actor(nb_event: MessageEvent, session_id: str) -> PlayActor | None:
    """从原始消息事件解析发言者；拿不到用户 ID 时返回 None。"""
    user_id = str(getattr(nb_event, "user_id", "") or "")
    if not user_id:
        return None
    sender = getattr(nb_event, "sender", None)
    nickname = str(getattr(sender, "nickname", "") or "") or user_id
    return PlayActor(
        user_key=to_uuid(user_id),
        user_id=user_id,
        nickname=nickname,
        session_id=session_id,
    )
