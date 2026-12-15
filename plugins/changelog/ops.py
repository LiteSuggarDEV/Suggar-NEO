"""更新公告的存取：本地文件落在 localstore 配置目录，内容同步进数据库。"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date as _date

from nonebot import logger
from nonebot_plugin_orm import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from suggar_utils.store import CONFIG_DIR

from .content import CHANGELOG_TITLE, ChangelogEntry
from .models import ChangelogEntryModel

CHANGELOG_FILE = CONFIG_DIR / "changelog.json"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#  同进程内所有读文件 + 落库的动作串行化，避免旧快照覆盖刚发布的新内容
_SYNC_LOCK = asyncio.Lock()


@dataclass(slots=True)
class LocalSnapshot:
    """一次本地文件读取的结果；ok=False 表示文件不可解析，此时不应改动数据库。"""

    ok: bool
    title: str
    entries: list[ChangelogEntry] = field(default_factory=list)
    fresh: bool = False


def ensure_local_file() -> bool:
    """首次运行时在 localstore 配置目录下生成空的 changelog.json（公告不跟仓库走）。

    返回 True 表示这次调用新建了文件。用独占创建（"x"）避免并发启动时覆盖
    另一个进程已经写入的内容。
    """
    if CHANGELOG_FILE.exists():
        return False
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"title": CHANGELOG_TITLE, "entries": []}
    try:
        with open(CHANGELOG_FILE, "x", encoding="utf-8") as fp:
            fp.write(json.dumps(payload, ensure_ascii=False, indent=2))
    except FileExistsError:
        return False
    except Exception as exc:
        logger.warning(f"写入更新日志文件失败：{exc!r}")
        return False
    return True


def is_valid_date(text: str) -> bool:
    """检查是否是合法的 YYYY-MM-DD 日期字符串。"""
    return _valid_date(text)


@contextmanager
def _local_file_lock() -> Iterator[None]:
    """跨进程串行化 changelog.json 的读-改-写。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_DIR / ".changelog.lock", "a+", encoding="utf-8") as fp:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)


def _write_local_file(payload: dict) -> None:
    """原子替换 changelog.json：先写临时文件再 os.replace，避免半截内容。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".changelog.", suffix=".tmp", dir=str(CONFIG_DIR)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
            fp.flush()
            os.fsync(fp.fileno())
        try:
            st = CHANGELOG_FILE.stat()
            os.chown(tmp_name, st.st_uid, st.st_gid)
            os.chmod(tmp_name, st.st_mode & 0o777)
        except OSError:
            pass
        os.replace(tmp_name, CHANGELOG_FILE)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def set_local_entry(
    entry: ChangelogEntry,
    *,
    source_id: int | None = None,
    source_time: int | None = None,
) -> bool:
    """把一条公告写入本地 changelog.json（同日期覆盖），其余条目保持不变。

    保留 Read 时跳过的格式错误条目与其他顶层字段；source_time 早于已记录的同日期
    公告版本、或同一消息被重复投递时不覆盖并返回 False。整个过程在文件锁内完成，
    写入采用原子替换。
    """
    with _local_file_lock():
        snapshot = read_local_snapshot()
        if not snapshot.ok:
            raise ValueError("changelog.json 无法解析")
        raw = json.loads(CHANGELOG_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("changelog.json 根节点不是对象")
        raw_entries = raw.get("entries")
        if raw_entries is None:
            raw_entries = []
        if not isinstance(raw_entries, list):
            raise ValueError("changelog.json 的 entries 不是数组")
        payload_entry = entry.to_dict()
        if source_id is not None:
            payload_entry["_source_message_id"] = source_id
        if source_time is not None:
            payload_entry["_source_time"] = source_time
        new_entries: list[object] = []
        replaced = False
        for item in raw_entries:
            item_date = (
                str(item.get("date") or "").strip() if isinstance(item, dict) else None
            )
            if item_date == entry.date:
                existing_id = (
                    item.get("_source_message_id") if isinstance(item, dict) else None
                )
                existing_time = (
                    item.get("_source_time") if isinstance(item, dict) else None
                )
                if (
                    source_time is not None
                    and isinstance(existing_time, int)
                    and existing_time > source_time
                ):
                    return False
                if (
                    source_id is not None
                    and source_id == existing_id
                    and source_time == existing_time
                ):
                    return False
                if not replaced:
                    new_entries.append(payload_entry)
                    replaced = True
            else:
                new_entries.append(item)
        if not replaced:
            new_entries.append(payload_entry)
        raw["entries"] = new_entries
        _write_local_file(raw)
        return True


def _valid_date(text: str) -> bool:
    if not _DATE_RE.match(text):
        return False
    try:
        _date.fromisoformat(text)
    except ValueError:
        return False
    return True


def read_local_snapshot() -> LocalSnapshot:
    """读取并校验 localstore 配置目录下的更新公告。"""
    created = ensure_local_file()
    try:
        raw_text = CHANGELOG_FILE.read_text(encoding="utf-8")
    except Exception as exc:
        logger.warning(f"读取更新日志文件失败：{exc!r}")
        return LocalSnapshot(False, CHANGELOG_TITLE)
    try:
        raw = json.loads(raw_text)
    except Exception as exc:
        logger.warning(f"解析更新日志文件失败：{exc!r}")
        return LocalSnapshot(False, CHANGELOG_TITLE)
    if not isinstance(raw, dict):
        logger.warning("更新日志文件根节点不是对象，已忽略")
        return LocalSnapshot(False, CHANGELOG_TITLE)

    raw_title = raw.get("title")
    title = (
        raw_title.strip()
        if isinstance(raw_title, str) and raw_title.strip()
        else CHANGELOG_TITLE
    )

    raw_entries = raw.get("entries")
    if raw_entries is None:
        raw_entries = []
    if not isinstance(raw_entries, list):
        logger.warning("更新日志文件的 entries 不是数组，已忽略")
        return LocalSnapshot(False, title)

    entries_by_date: dict[str, ChangelogEntry] = {}
    for index, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            logger.warning(f"更新日志第 {index + 1} 条不是对象，已跳过")
            continue
        date = str(item.get("date") or "").strip()
        if not _valid_date(date):
            logger.warning(
                f"更新日志第 {index + 1} 条日期格式无效（需要 YYYY-MM-DD）：{date!r}，已跳过"
            )
            continue
        raw_items = item.get("items")
        if raw_items is None:
            raw_items = []
        if not isinstance(raw_items, list):
            logger.warning(f"更新日志「{date}」的 items 不是数组，已忽略其条目")
            raw_items = []
        lines = [str(line).strip() for line in raw_items if str(line).strip()]
        title_text = str(item.get("title") or "").strip()
        if not title_text and not lines:
            logger.warning(f"更新日志「{date}」既没有标题也没有条目，已跳过")
            continue
        if date in entries_by_date:
            logger.warning(f"更新日志日期 {date} 重复，以最后一条为准")
        entries_by_date[date] = ChangelogEntry(date=date, title=title_text, items=lines)
    return LocalSnapshot(
        True,
        title,
        [entries_by_date[key] for key in sorted(entries_by_date)],
        fresh=created,
    )


def load_local_title() -> str:
    """读取 localstore 配置目录下更新日志的标题；缺失或异常时用默认标题。"""
    return read_local_snapshot().title


def load_local_entries() -> list[ChangelogEntry]:
    """读取 localstore 配置目录下的更新公告列表。"""
    return read_local_snapshot().entries


def _snapshot_digest(entries: list[ChangelogEntry]) -> str:
    payload = json.dumps(
        [[entry.date, entry.title, entry.items] for entry in entries],
        ensure_ascii=False,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


async def _apply_changes(
    session: AsyncSession, entries: list[ChangelogEntry], *, prune: bool
) -> tuple[int, int, int]:
    rows = {
        row.entry_key: row
        for row in (await session.execute(select(ChangelogEntryModel))).scalars()
    }
    added = 0
    updated = 0
    removed = 0
    present = {entry.date for entry in entries}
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
    if prune:
        for key, row in rows.items():
            if key not in present:
                await session.delete(row)
                removed += 1
    return added, updated, removed


async def sync_entries(
    session: AsyncSession, entries: list[ChangelogEntry], *, prune: bool = True
) -> tuple[int, int, int]:
    """把本地条目按日期同步进数据库（新增或更新），返回 (新增数, 更新数, 删除数)。

    prune=True 时会删除本地文件里已经不存在的公告。多进程并发插入同一日期撞唯一约束时，
    回滚并按最新库状态重试一次。
    """
    if not entries and not prune:
        return 0, 0, 0
    try:
        counts = await _apply_changes(session, entries, prune=prune)
    except IntegrityError:
        await session.rollback()
        counts = await _apply_changes(session, entries, prune=prune)
    if any(counts):
        await session.commit()
    return counts


async def sync_from_local(
    session: AsyncSession,
) -> tuple[LocalSnapshot, int, int, int]:
    """读本地文件并同步进库；文件不可解析时不动数据库。

    进程内用 _SYNC_LOCK 串行；提交前会再核对一次文件内容，多进程场景下如果
    文件在加载后被改过（或被别的进程发布过），丢弃这份快照并重读，避免旧内容覆盖新公告。
    """
    async with _SYNC_LOCK:
        for _ in range(3):
            snapshot = read_local_snapshot()
            if not snapshot.ok:
                return snapshot, 0, 0, 0
            if snapshot.fresh:
                #  刚新建的空文件不代表“清空公告”，跳过同步以免删掉库里已有的公告
                return snapshot, 0, 0, 0
            try:
                counts = await _apply_changes(session, snapshot.entries, prune=True)
            except IntegrityError:
                await session.rollback()
                continue
            check = read_local_snapshot()
            if not check.ok or _snapshot_digest(check.entries) != _snapshot_digest(
                snapshot.entries
            ):
                #  文件在同步期间变动：回滚这次写入，用新内容重来
                await session.rollback()
                continue
            if any(counts):
                try:
                    await session.commit()
                except IntegrityError:
                    await session.rollback()
                    continue
            return snapshot, *counts
        logger.warning("更新日志文件在同步期间持续变动，本次跳过同步")
        return LocalSnapshot(False, CHANGELOG_TITLE), 0, 0, 0


async def get_latest_entry(session: AsyncSession) -> ChangelogEntryModel | None:
    """取数据库里日期最新的一条公告。"""
    stmt = (
        select(ChangelogEntryModel)
        .order_by(ChangelogEntryModel.entry_key.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def query_entries(
    session: AsyncSession,
    *,
    limit: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[ChangelogEntryModel]:
    """按日期范围与条数取公告，按日期从新到旧排列。"""
    stmt = select(ChangelogEntryModel)
    if start_date is not None:
        stmt = stmt.where(ChangelogEntryModel.entry_key >= start_date)
    if end_date is not None:
        stmt = stmt.where(ChangelogEntryModel.entry_key <= end_date)
    stmt = stmt.order_by(ChangelogEntryModel.entry_key.desc())
    if limit is not None:
        stmt = stmt.limit(limit)
    return list((await session.execute(stmt)).scalars().all())


async def count_entries(session: AsyncSession) -> int:
    rows = (await session.execute(select(ChangelogEntryModel))).scalars().all()
    return len(rows)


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
