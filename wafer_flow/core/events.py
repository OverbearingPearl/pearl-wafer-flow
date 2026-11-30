"""事件序列 —— WaferFlow 的唯一数据源。

三层叙事（导览动画 / 镀膜机仿真 / 调度分析）都消费同一种 Event 序列。
动画里机械手的每一个动作、甘特图里的每一段色块、指标里的每一个数字，
都能追溯到这里的一条事件。

设计原则：
- Event 字段不可重新赋值（frozen dataclass）；detail 保留为普通 dict，便于直接序列化到 JSON。
- caption 是给外行看的大白话旁白；detail 是给面试官看的技术细节。
  两层信息叠在同一条事件上，是"双层叙事"的实现基础。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Event:
    """一条带时间戳的仿真事件。"""

    t: float
    kind: str  # robot_move | pick | place | swap | process_start | process_end | wait | idle | narrate | done
    actor: str  # 'robot' | 'chamber:1' | 'wafer:A'
    arm: int | None = None
    wafer: str | None = None
    src: str | None = None  # 起点位置 id
    dst: str | None = None  # 终点位置 id
    caption: str = ""  # 大白话旁白（外行看）
    detail: dict[str, Any] = field(default_factory=dict)  # 技术细节（面试官看）
    seq: int = 0  # 同一时刻的稳定排序号

    def to_dict(self) -> dict[str, Any]:
        """把事件转成可直接序列化的字典。"""
        return asdict(self)


class EventLog:
    """有序事件集合，支持按类型筛选与序列化。"""

    def __init__(self) -> None:
        self._events: list[Event] = []

    def append(self, event: Event) -> None:
        """追加一条事件到日志尾部。"""
        self._events.append(event)

    def sort(self) -> None:
        """按 (时间, 序号) 稳定排序，保证 process_end 等延迟事件位置正确。"""
        self._events.sort(key=lambda e: (e.t, e.seq))

    def __iter__(self) -> Iterator[Event]:
        return iter(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def by_kind(self, *kinds: str) -> list[Event]:
        """返回属于给定类型的全部事件。"""
        return [e for e in self._events if e.kind in kinds]

    def by_wafer(self, wafer: str) -> list[Event]:
        """返回涉及指定晶圆的全部事件。"""
        return [e for e in self._events if e.wafer == wafer]

    @property
    def end_time(self) -> float:
        """最后一条事件的时间，空日志返回 0。"""
        return max((e.t for e in self._events), default=0.0)

    def done_times(self) -> dict[str, float]:
        """每片晶圆的完成时刻。"""
        return {e.wafer: e.t for e in self._events if e.kind == "done"}

    def to_list(self) -> list[dict[str, Any]]:
        """把事件日志转成字典列表。"""
        return [e.to_dict() for e in self._events]

    def to_json(self) -> str:
        """把事件日志序列化为 JSON 字符串。"""
        return json.dumps(self.to_list(), ensure_ascii=False)

    def summary(self) -> dict[str, int]:
        """按事件类型统计条数。"""
        counts: dict[str, int] = {}
        for e in self._events:
            counts[e.kind] = counts.get(e.kind, 0) + 1
        return counts
