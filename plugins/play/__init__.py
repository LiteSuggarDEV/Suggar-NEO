"""Suggar-NEO 玩法插件：海龟汤（AI 主持）与今日鱼（每日一抽 + 图鉴）。

两个玩法都不设指令，状态与内容全部走工具：海龟汤用 ``soup_start`` /
``soup_status`` / ``soup_end`` 开局、回查与收尾；今日鱼用 ``daily_fish``
按需开出当天的一条并查看图鉴。聊天钩子只负责记录发言者身份，并往
system prompt 追加一段静态玩法教程。
"""

from nonebot.plugin import PluginMetadata, require

require("nonebot_plugin_orm")
require("nonebot_plugin_localstore")
require("nonebot_plugin_value")
require("amrita.plugins.chat")

from . import hooks, models, tools

__plugin_meta__ = PluginMetadata(
    name="猫猫玩法",
    description="海龟汤（AI 主持）与今日鱼（每日一抽 + 图鉴）",
    usage="无需指令，直接对话即可触发；工具由模型按需调用。",
    type="application",
)

__all__ = ["hooks", "models", "tools"]
