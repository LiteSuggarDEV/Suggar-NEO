"""玩法工具：海龟汤主持与今日鱼查询，全部由模型按需调用。"""

from __future__ import annotations

from amrita_core import (
    FunctionDefinitionSchema,
    FunctionParametersSchema,
    FunctionPropertySchema,
    ToolContext,
    on_tools,
)
from nonebot_plugin_orm import get_session

from suggar_utils.config import config_manager

from .actor import PlayActor, get_current_actor
from .content import SoupCard, pick_soup_card
from .daily_ops import (
    ensure_daily_fish,
    format_collection,
    format_today_result,
    get_collection_counts,
    today_str,
)
from .soup_ops import (
    finish_soup,
    format_soup_end,
    format_soup_start,
    format_soup_status,
    get_active_soup,
    get_recent_finished_soup,
    recent_card_keys,
    start_soup,
)

__all__ = ["daily_fish", "soup_end", "soup_start", "soup_status"]

SOUP_START_TOOL_NAME = "soup_start"
SOUP_STATUS_TOOL_NAME = "soup_status"
SOUP_END_TOOL_NAME = "soup_end"
DAILY_FISH_TOOL_NAME = "daily_fish"

SOUP_START_DEF = FunctionDefinitionSchema(
    name=SOUP_START_TOOL_NAME,
    description=(
        "开始一局海龟汤（情境推理）并担任主持人。群友想玩海龟汤、要猜谜、说「出一题」时调用。\n"
        "默认从内置题库随机抽取；只有用户指定主题或要求原创时，才同时传 surface 和 truth 自拟。\n"
        "同一会话同时只能有一局进行中。汤面、汤底（仅主持人可见，严禁直接说出）与提示只在本次返回值里给出，\n"
        "后续轮次不会重复注入；记不清汤底或提示时调用 soup_status 重新获取。"
    ),
    parameters=FunctionParametersSchema(
        type="object",
        properties={
            "surface": FunctionPropertySchema(
                type="string",
                description="仅在自拟题目时提供：汤面，只给情境与悬念，不能透露真相。",
            ),
            "truth": FunctionPropertySchema(
                type="string",
                description="仅在自拟题目时提供：汤底，完整真相。",
            ),
            "hints": FunctionPropertySchema(
                type="array",
                description="仅在自拟题目时提供：2-3 条由浅到深的提示。",
                items=FunctionPropertySchema(type="string", description="一条提示"),
            ),
        },
        required=[],
    ),
)

SOUP_STATUS_DEF = FunctionDefinitionSchema(
    name=SOUP_STATUS_TOOL_NAME,
    description=(
        "查看当前会话正在进行的海龟汤：汤面、汤底、提示与已进行时长。\n"
        "当上下文被压缩后找不回汤底、提示，或不确定是否还有进行中的一局时调用。"
    ),
    parameters=FunctionParametersSchema(type="object", properties={}, required=[]),
)

SOUP_END_DEF = FunctionDefinitionSchema(
    name=SOUP_END_TOOL_NAME,
    description=(
        "结束当前会话的海龟汤并取得汤底全文。\n"
        "群友说出或基本贴近真相时 outcome=solved；群友放弃、要直接公布答案时 outcome=reveal；"
        "明确不玩了、要换题时 outcome=cancel。"
    ),
    parameters=FunctionParametersSchema(
        type="object",
        properties={
            "outcome": FunctionPropertySchema(
                type="string",
                description="结束方式：solved / reveal / cancel",
                enum=["solved", "reveal", "cancel"],
            ),
        },
        required=["outcome"],
    ),
)

DAILY_FISH_DEF = FunctionDefinitionSchema(
    name=DAILY_FISH_TOOL_NAME,
    description=(
        "查看当前发言用户自己的「今日鱼」，第一次调用时顺手开出当天的这一条（每人每天一条，重复调用结果不变）。\n"
        "重复抽到同一条会累积 EX 等级，连续重复到保底后下一次必出新。\n"
        "view=today 查看今天的鱼与图鉴进度；view=collection 查看按稀有度分组的完整图鉴（含未收集的鱼）。\n"
        "对方问起今日鱼、今日运势、图鉴或收集情况时调用。"
    ),
    parameters=FunctionParametersSchema(
        type="object",
        properties={
            "view": FunctionPropertySchema(
                type="string",
                description="查看内容：today（默认）或 collection",
                enum=["today", "collection"],
            ),
        },
        required=[],
    ),
)


def _play_cfg():
    return config_manager.config.play


def _soup_enabled() -> bool:
    cfg = _play_cfg()
    return cfg.enable and cfg.soup_enable


def _daily_fish_enabled() -> bool:
    cfg = _play_cfg()
    return cfg.enable and cfg.daily_fish_enable


def _str_param(raw: object) -> str:
    return raw.strip() if isinstance(raw, str) else ""


def _hints_param(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(item.strip() for item in raw if isinstance(item, str) and item.strip())


def _session_id(tool_ctx: ToolContext) -> str:
    """取当前会话 ID：优先 ChatObject 上的会话号，取不到时退回发言者快照。"""
    chat_object = tool_ctx.ctx.chat_object
    if chat_object is not None:
        try:
            session_id = str(chat_object.session_id or "")
        except Exception:
            session_id = ""
        if session_id:
            return session_id
    actor = get_current_actor()
    return actor.session_id if actor is not None else ""


def _starter(tool_ctx: ToolContext) -> tuple[str, str]:
    actor: PlayActor | None = get_current_actor()
    if actor is None:
        return "", ""
    return actor.user_key, actor.nickname


@on_tools(
    SOUP_START_DEF,
    custom_run=True,
    enable_if=_soup_enabled,
    concurrency_safe=False,
)
async def soup_start(tool_ctx: ToolContext) -> str:
    session_id = _session_id(tool_ctx)
    if not session_id:
        return "无法确定当前会话，暂时不能开始海龟汤。"
    cfg = _play_cfg()
    surface = _str_param(tool_ctx.data.get("surface"))
    truth = _str_param(tool_ctx.data.get("truth"))
    hints = _hints_param(tool_ctx.data.get("hints"))
    starter_key, starter_name = _starter(tool_ctx)
    async with get_session() as session:
        active = await get_active_soup(
            session, session_id, ttl_minutes=cfg.soup_ttl_minutes
        )
        if active is not None:
            return "当前会话已有一局进行中的海龟汤，先结束它：\n" + format_soup_status(
                active
            )
        if surface and truth:
            card = SoupCard(key="custom", surface=surface, truth=truth, hints=hints)
            card_key, source = "custom", "custom"
        else:
            used = await recent_card_keys(session, session_id)
            card = pick_soup_card(exclude=used)
            card_key, source = card.key, "bank"
        row, created = await start_soup(
            session,
            session_id,
            card=card,
            card_key=card_key,
            source=source,
            starter_key=starter_key,
            starter_name=starter_name,
            ttl_minutes=cfg.soup_ttl_minutes,
        )
    if not created:
        return "当前会话已有一局进行中的海龟汤：\n" + format_soup_status(row)
    return format_soup_start(row)


@on_tools(
    SOUP_STATUS_DEF,
    custom_run=True,
    enable_if=_soup_enabled,
    concurrency_safe=False,
)
async def soup_status(tool_ctx: ToolContext) -> str:
    session_id = _session_id(tool_ctx)
    if not session_id:
        return "无法确定当前会话。"
    cfg = _play_cfg()
    async with get_session() as session:
        row = await get_active_soup(
            session, session_id, ttl_minutes=cfg.soup_ttl_minutes
        )
        if row is not None:
            return format_soup_status(row)
        recent = await get_recent_finished_soup(session, session_id)
    if recent is not None:
        return "当前会话没有进行中的海龟汤，最近一局已结束：\n" + format_soup_end(
            recent
        )
    return "当前会话没有进行中的海龟汤。"


@on_tools(
    SOUP_END_DEF,
    custom_run=True,
    enable_if=_soup_enabled,
    concurrency_safe=False,
)
async def soup_end(tool_ctx: ToolContext) -> str:
    session_id = _session_id(tool_ctx)
    if not session_id:
        return "无法确定当前会话。"
    outcome = (_str_param(tool_ctx.data.get("outcome")) or "reveal").lower()
    cfg = _play_cfg()
    async with get_session() as session:
        row = await get_active_soup(
            session, session_id, ttl_minutes=cfg.soup_ttl_minutes
        )
        if row is None:
            #  已结束的对局窗口内可重取结果：上一轮提交后响应丢了，重试也不至于丢答案
            recent = await get_recent_finished_soup(session, session_id)
            if recent is not None:
                return format_soup_end(recent)
            return "当前会话没有进行中的海龟汤。"
        finished = await finish_soup(session, row, outcome)
    return format_soup_end(finished)


@on_tools(
    DAILY_FISH_DEF,
    custom_run=True,
    enable_if=_daily_fish_enabled,
    concurrency_safe=False,
)
async def daily_fish(tool_ctx: ToolContext) -> str:
    actor = get_current_actor()
    if actor is None:
        return "无法确定当前发言者的身份，暂时不能查看今日鱼。"
    view = (_str_param(tool_ctx.data.get("view")) or "today").lower()
    cfg = _play_cfg()
    async with get_session() as session:
        if view == "collection":
            counts = await get_collection_counts(session, actor.user_key)
            return format_collection(counts)
        result = await ensure_daily_fish(
            session, actor.user_key, today_str(), pity_limit=cfg.daily_fish_pity
        )
    return format_today_result(result)
