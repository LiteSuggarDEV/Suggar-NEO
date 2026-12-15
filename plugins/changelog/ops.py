"""更新公告的存取：本地文件落在 localstore 配置目录，内容同步进数据库。"""

from __future__ import annotations

import json
from datetime import datetime

from nonebot import logger
from nonebot_plugin_orm import AsyncSession
from sqlalchemy import select

from suggar_utils.store import CONFIG_DIR

from .content import CHANGELOG_TITLE, DEFAULT_ENTRIES, ChangelogEntry
from .models import ChangelogEntryModel, ChangelogSessionState

CHANGELOG_FILE = CONFIG_DIR / "changelog.json"


def ensure_local_file() -> None:
    """首次运行时把默认公告写进 localstore 配置目录下的 changelog.json。"""
    if CHANGELOG_FILE.exists():
        return
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "title": CHANGELOG_TITLE,
        "entries": [entry.to_dict() for entry in DEFAULT_ENTRIES],
    }
    try:
        CHANGELOG_FILE.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as exc:
        logger.warning(f"写入更新日志文件失败：{exc!r}")


def load_local_title() -> str:
    """读取 localstore 配置目录下更新日志的标题；缺失或异常时用默认标题。"""
    ensure_local_file()
    try:
        raw = json.loads(CHANGELOG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return CHANGELOG_TITLE
    if isinstance(raw, dict):
        title = str(raw.get("title") or "").strip()
        if title:
            return title
    return CHANGELOG_TITLE


def load_local_entries() -> list[ChangelogEntry]:
    """读取 localstore 配置目录下的更新公告；文件缺失时先生成默认内容。"""
    ensure_local_file()
    try:
        raw = json.loads(CHANGELOG_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning(f"读取更新日志文件失败：{exc!r}")
        return []
    if not isinstance(raw, dict):
        logger.warning("更新日志文件根节点不是对象，已忽略")
        return []
    raw_entries = raw.get("entries")
    if raw_entries is None:
        return []
    if not isinstance(raw_entries, list):
        logger.warning("更新日志文件的 entries 不是数组，已忽略")
        return []
    entries: list[ChangelogEntry] = []
    for index, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            logger.warning(f"更新日志第 {index + 1} 条不是对象，已跳过")
            continue
        date = str(item.get("date") or "").strip()
        if not date:
            logger.warning(f"更新日志第 {index + 1} 条缺少 date，已跳过")
            continue
        raw_items = item.get("items")
        if raw_items is None:
            raw_items = []
        if not isinstance(raw_items, list):
            logger.warning(f"更新日志「{date}」的 items 不是数组，已忽略其条目")
            raw_items = []
        lines = [str(line).strip() for line in raw_items]
        entries.append(
            ChangelogEntry(
                date=date,
                title=str(item.get("title") or "").strip(),
                items=[line for line in lines if line],
            )
        )
    return entries


async def sync_entries(
    session: AsyncSession, entries: list[ChangelogEntry]
) -> tuple[int, int]:
    """把本地条目按日期同步进数据库（新增或更新），返回 (新增数, 更新数)。"""
    if not entries:
        return 0, 0
    rows = {
        row.entry_key: row
        for row in (await session.execute(select(ChangelogEntryModel))).scalars()
    }
    added = 0
    updated = 0
    for entry in entries:
        payload = json.dumps(entry.items, ensure_ascii=False)
        row = rows.get(entry.date)
        if row is None:
            session.add(
                ChangelogEntryModel(
                    entry_key=entry.date,
                    date=entry.date,
                    title=entry.title,
                    items=payload,
                )
            )
            added += 1
        elif row.title != entry.title or row.items != payload:
            row.title = entry.title
            row.items = payload
            updated += 1
    if added or updated:
        await session.commit()
    return added, updated


async def get_latest_entry(session: AsyncSession) -> ChangelogEntryModel | None:
    """取数据库里日期最新的一条公告。"""
    stmt = (
        select(ChangelogEntryModel)
        .order_by(ChangelogEntryModel.entry_key.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def get_last_shown(session: AsyncSession, group_id: str, user_id: str) -> str:
    """某去重作用域最后展示过的公告日期；没有记录时为空串。"""
    row = await session.get(ChangelogSessionState, (group_id, user_id))
    return row.last_key if row is not None else ""


async def mark_shown(
    session: AsyncSession, group_id: str, user_id: str, entry_key: str
) -> None:
    """记录某去重作用域已经展示到哪条公告。"""
    row = await session.get(ChangelogSessionState, (group_id, user_id))
    if row is None:
        session.add(
            ChangelogSessionState(
                group_id=group_id,
                user_id=user_id,
                last_key=entry_key,
                updated_at=datetime.now(),
            )
        )
    else:
        row.last_key = entry_key
        row.updated_at = datetime.now()
    await session.commit()


def entry_items(row: ChangelogEntryModel) -> list[str]:
    try:
        raw = json.loads(row.items or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]


def format_entry(row: ChangelogEntryModel) -> str:
    """把一条更新公告拼成给模型/合并转发用的文本。"""
    lines = [f"【{row.date}】{row.title}".strip()]
    lines.extend(f"· {item}" for item in entry_items(row))
    return "\n".join(lines)
