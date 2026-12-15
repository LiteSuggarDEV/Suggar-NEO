"""更新日志的数据结构与首次运行写入本地文件的默认内容。"""

from __future__ import annotations

from dataclasses import dataclass, field

CHANGELOG_TITLE = "Suggar-NEO 更新日志"


@dataclass(slots=True)
class ChangelogEntry:
    date: str
    title: str
    items: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {"date": self.date, "title": self.title, "items": list(self.items)}


DEFAULT_ENTRIES: list[ChangelogEntry] = [
    ChangelogEntry(
        date="2026-12-15",
        title="玩法更新：海龟汤与今日鱼",
        items=[
            "新增海龟汤玩法：AI 担任主持人，零指令对局",
            "新增今日鱼：每日一抽、EX 累积与完整图鉴",
            "权限校验适配新版 Amrita，依赖改为 amrita>=1.22.4",
        ],
    ),
    ChangelogEntry(
        date="2025-12-05",
        title="钓鱼与余额调整",
        items=[
            "钓鱼支持一次性卖掉所有鱼",
            "余额操作使用用户级锁，签到函数签名同步调整",
        ],
    ),
    ChangelogEntry(
        date="2025-08-27",
        title="指令修复",
        items=["补回被误删除的指令"],
    ),
]
