"""wafer_flow.schedulers —— 可插拔调度策略。"""

from wafer_flow.schedulers.base import (
    Action,
    DeadlockError,
    Scheduler,
    ToolState,
    move,
    pick,
    place,
    swap,
    wait_idle,
    wait_until,
)
from wafer_flow.schedulers.naive import NaiveScheduler
from wafer_flow.schedulers.optimized import OptimizedScheduler

REGISTRY: dict[str, type[Scheduler]] = {
    NaiveScheduler.name: NaiveScheduler,
    OptimizedScheduler.name: OptimizedScheduler,
}


def get_scheduler(name: str) -> Scheduler:
    """按名字创建调度器，未知名字报错。"""
    try:
        return REGISTRY[name]()
    except KeyError as exc:
        raise ValueError(f"未知调度器 {name!r}，可选：{sorted(REGISTRY)}") from exc


__all__ = [
    "REGISTRY",
    "Action",
    "DeadlockError",
    "NaiveScheduler",
    "OptimizedScheduler",
    "Scheduler",
    "ToolState",
    "get_scheduler",
    "move",
    "pick",
    "place",
    "swap",
    "wait_idle",
    "wait_until",
]
