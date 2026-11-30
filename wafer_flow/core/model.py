"""领域模型 —— 一台多腔薄膜沉积设备（cluster tool）的最小抽象。

对标拓荆 PECVD/ALD 平台的结构：Load Lock（晶圆进出）+ N 个反应腔 + 双臂机械手。
刻意保持最小：单步工艺、腔容量 1、无真空/温度等物理细节，
目的是把"调度"这个变量隔离出来——硬件相同，只比算法。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

LOAD_LOCK = "loadlock"


@dataclass(frozen=True)
class ToolConfig:
    """设备与工艺参数（不可变，运行期不被修改）。"""

    num_chambers: int = 2
    num_wafers: int = 6
    process_time: float = 6.0
    move_time: float = 1.0
    pick_time: float = 0.5
    place_time: float = 0.5
    swap_time: float = 1.0
    arms: int = 2

    def __post_init__(self) -> None:
        if self.num_chambers < 1:
            raise ValueError("num_chambers must be >= 1")
        if self.num_wafers < 1:
            raise ValueError("num_wafers must be >= 1")
        if self.arms != 2:
            raise ValueError("WaferFlow 目前只建模双臂机械手（arms == 2）")
        for name in ("process_time", "move_time", "pick_time", "place_time", "swap_time"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")

    @property
    def chamber_ids(self) -> list[str]:
        """反应腔的逻辑 id 列表。"""
        return [f"chamber:{i + 1}" for i in range(self.num_chambers)]

    @property
    def wafer_ids(self) -> list[str]:
        """按 A、B … Z、AA … 的顺序生成晶圆 id。"""
        # A, B, C ... Z, 然后 AA, AB ...
        out: list[str] = []
        n = self.num_wafers
        i = 0
        while len(out) < n:
            s = ""
            x = i
            while True:
                s = chr(ord("A") + x % 26) + s
                x = x // 26 - 1
                if x < 0:
                    break
            out.append(s)
            i += 1
        return out

    def to_dict(self) -> dict[str, Any]:
        """把设备配置转成字典。"""
        return {
            "num_chambers": self.num_chambers,
            "num_wafers": self.num_wafers,
            "process_time": self.process_time,
            "move_time": self.move_time,
            "pick_time": self.pick_time,
            "place_time": self.place_time,
            "swap_time": self.swap_time,
            "arms": self.arms,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ToolConfig:
        """从字典构造设备配置，遇到未知项报错。"""
        unknown = set(d) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(
                f"未知配置项 {sorted(unknown)}；可用项：{sorted(cls.__dataclass_fields__)}"
            )
        return cls(**d)

    @classmethod
    def load_yaml(cls, path: str | Path) -> ToolConfig:
        """从 YAML 文件的 tool 段读取设备配置。"""
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return cls.from_dict(data.get("tool", {}))


@dataclass
class Chamber:
    """反应腔运行时状态。"""

    id: str
    wafer: str | None = None
    busy_until: float = 0.0

    @property
    def is_empty(self) -> bool:
        """腔内没有晶圆。"""
        return self.wafer is None

    @property
    def is_busy(self) -> bool:
        """腔内持有晶圆且仍在处理。"""
        return self.wafer is not None and self.busy_until > 0

    def is_done(self, t: float) -> bool:
        """腔内晶圆已到完成时刻、等待取片。"""
        return self.wafer is not None and t >= self.busy_until

    def is_processing(self, t: float) -> bool:
        """腔内晶圆仍在工艺中。"""
        return self.wafer is not None and t < self.busy_until


@dataclass
class Robot:
    """双臂机械手运行时状态。"""

    position: str = LOAD_LOCK
    arms: list[str | None] = field(default_factory=lambda: [None, None])

    def empty_arm(self) -> int | None:
        """返回第一个空臂的编号，没有则返回 None。"""
        for i, w in enumerate(self.arms):
            if w is None:
                return i
        return None
