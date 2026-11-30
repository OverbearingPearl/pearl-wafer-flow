"""调度器抽象接口 —— 策略模式。

调度器是"决策者"，引擎是"执行者"：
- 引擎在机械手空闲（上一批动作执行完）时调用 ``scheduler.decide(state)``。
- 调度器返回一批 Action，引擎逐步执行、校验前置条件、产生事件。
- 调度器返回空列表 ⇒ 死锁，引擎抛 DeadlockError。

这样"死锁避免"不是一句口号，而是可以被测试捕获的不变量。

两种调度器硬件完全相同（同双臂、同腔数、同工艺时长），只比算法。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from wafer_flow.core.model import LOAD_LOCK, Chamber, Robot, ToolConfig


class DeadlockError(RuntimeError):
    """调度器无法给出下一个动作，或动作前置条件不满足。"""


@dataclass(frozen=True)
class Action:
    """调度器下达的一个原子指令。

    kind:
      - move        机械手移动到 location
      - pick        用 arm 从 location 取片
      - place       用 arm 把片放到 location
      - swap        在 location：另一臂取旧片，arm 放新片（原子）
      - wait_until  原地等待 location 的腔处理完成
      - wait_idle   原地空闲 duration（用于刻画"浪费"）
    """

    kind: str
    arm: int | None = None
    location: str | None = None
    duration: float | None = None
    note: str = ""  # 调度决策理由（给面试官看的"为什么"）

    def __repr__(self) -> str:
        parts = [self.kind]
        if self.arm is not None:
            parts.append(f"arm{self.arm}")
        if self.location:
            parts.append(self.location)
        if self.duration is not None:
            parts.append(f"{self.duration:g}")
        return "Action(" + ", ".join(parts) + ")"


@dataclass
class ToolState:
    """调度器可见的设备状态快照（只读视图）。"""

    t: float
    config: ToolConfig
    chambers: dict[str, Chamber]
    robot: Robot
    pending: list[str]  # 尚未进入设备、仍在 loadlock 等待的晶圆（有序）
    processed: set[str]  # 已完成工艺、尚未送出 loadlock 的晶圆 id
    done: set[str]  # 已送出 loadlock 的晶圆 id

    # ---- 便捷查询 ----
    def chamber(self, cid: str) -> Chamber:
        """按 id 取腔体运行时状态。"""
        return self.chambers[cid]

    @property
    def busy_chambers(self) -> list[str]:
        """正在处理晶圆的腔 id 列表。"""
        return [cid for cid, c in self.chambers.items() if c.is_processing(self.t)]

    @property
    def done_chambers(self) -> list[str]:
        """腔内持有已完成工艺的片、等待取出。"""
        return [cid for cid, c in self.chambers.items() if c.is_done(self.t)]

    @property
    def empty_chambers(self) -> list[str]:
        """当前空闲的腔 id 列表。"""
        return [cid for cid, c in self.chambers.items() if c.is_empty]

    def earliest_busy(self) -> str | None:
        """最早完成工艺的忙腔 id，没有忙腔返回 None。"""
        busy = [cid for cid, c in self.chambers.items() if c.is_processing(self.t)]
        if not busy:
            return None
        return min(busy, key=lambda cid: self.chambers[cid].busy_until)

    def arm_holding_processed(self) -> int | None:
        """返回持着已镀膜晶圆的臂编号，没有则返回 None。"""
        for i, w in enumerate(self.robot.arms):
            if w is not None and w in self.processed:
                return i
        return None

    def arm_holding_raw(self) -> int | None:
        """返回持着未镀膜晶圆的臂编号，没有则返回 None。"""
        for i, w in enumerate(self.robot.arms):
            if w is not None and w not in self.processed:
                return i
        return None

    @property
    def all_done(self) -> bool:
        """所有晶圆是否都已送出 loadlock。"""
        return len(self.done) >= self.config.num_wafers

    def snapshot(self) -> dict[str, Any]:
        """设备状态的只读快照，供决策追溯。"""
        return {
            "t": self.t,
            "robot_position": self.robot.position,
            "arms": list(self.robot.arms),
            "chambers": {cid: (c.wafer, c.busy_until) for cid, c in self.chambers.items()},
            "pending": list(self.pending),
            "done": sorted(self.done),
        }


class Scheduler(ABC):
    """所有调度策略的基类。"""

    name: str = "base"
    label: str = "基类"
    summary: str = ""
    invariants: tuple[str, ...] = ()  # 该策略维持的关键不变量（面试讲法）

    @abstractmethod
    def decide(self, state: ToolState) -> list[Action]:
        """给定当前状态，返回下一批动作。返回空列表视为死锁。"""

    def describe(self) -> dict[str, Any]:
        """返回调度器的名称、说明与不变量。"""
        return {
            "name": self.name,
            "label": self.label,
            "summary": self.summary,
            "invariants": list(self.invariants),
        }


def move(loc: str, note: str = "") -> Action:
    """构造移动到指定位置的指令。"""
    return Action("move", location=loc, note=note)


def pick(arm: int, loc: str, note: str = "") -> Action:
    """构造用指定臂取片的指令。"""
    return Action("pick", arm=arm, location=loc, note=note)


def place(arm: int, loc: str, note: str = "") -> Action:
    """构造用指定臂放片的指令。"""
    return Action("place", arm=arm, location=loc, note=note)


def swap(arm_new: int, loc: str, note: str = "") -> Action:
    """构造双臂交换指令：一手取旧片、一手放新片。"""
    return Action("swap", arm=arm_new, location=loc, note=note)


def wait_until(loc: str, note: str = "") -> Action:
    """构造原地等待腔完成工艺的指令。"""
    return Action("wait_until", location=loc, note=note)


def wait_idle(duration: float, note: str = "") -> Action:
    """构造原地空闲一段时间的指令。"""
    return Action("wait_idle", duration=duration, note=note)


__all__ = [
    "LOAD_LOCK",
    "Action",
    "DeadlockError",
    "Scheduler",
    "ToolState",
    "move",
    "pick",
    "place",
    "swap",
    "wait_idle",
    "wait_until",
]
