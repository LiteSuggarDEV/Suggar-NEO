"""更新日志的数据结构。"""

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
