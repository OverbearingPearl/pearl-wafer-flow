"""指标计算 —— 从事件序列推导产能、利用率等关键数字。

所有指标都从 EventLog 推导，不依赖调度器内部状态，
保证"动画里看到的"和"指标里算出的"是同一份数据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from wafer_flow.core.events import EventLog
from wafer_flow.core.model import ToolConfig


@dataclass
class Metrics:
    scheduler: str
    makespan: float  # 最后一片完成时刻
    wafers_done: int
    throughput: float  # 片 / 仿真时间单位
    wph: float  # 若 1 仿真单位 = 1 分钟，则每小时完成片数（标注为假设）
    chamber_utilization: dict[str, float]  # 腔体忙碌时间 / makespan
    chamber_idle_total: float  # 所有腔的空闲时间总和
    robot_busy_ratio: float  # 机械手有动作时间 / makespan（不含等待）
    swap_count: int
    wait_count: int
    done_times: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scheduler": self.scheduler,
            "makespan": self.makespan,
            "wafers_done": self.wafers_done,
            "throughput": self.throughput,
            "wph": self.wph,
            "chamber_utilization": self.chamber_utilization,
            "chamber_idle_total": self.chamber_idle_total,
            "robot_busy_ratio": self.robot_busy_ratio,
            "swap_count": self.swap_count,
            "wait_count": self.wait_count,
            "done_times": self.done_times,
        }


def compute_metrics(log: EventLog, config: ToolConfig, scheduler_name: str) -> Metrics:
    log.sort()
    done = log.done_times()
    makespan = max(done.values(), default=0.0)
    n_done = len(done)

    # 腔体忙碌区间来自 process_start/process_end 配对
    busy: dict[str, float] = {cid: 0.0 for cid in config.chamber_ids}
    open_since: dict[str, float] = {}
    for e in log:
        if e.kind == "process_start":
            open_since[e.actor] = e.t
        elif e.kind == "process_end" and e.actor in open_since:
            busy[e.actor] += e.t - open_since.pop(e.actor)

    util = {cid: (busy[cid] / makespan if makespan > 0 else 0.0) for cid in config.chamber_ids}
    idle_total = sum(max(0.0, makespan - busy[cid]) for cid in config.chamber_ids)

    # 机械手忙碌时间 = 各类动作耗时之和
    action_time = 0.0
    prev_t = 0.0
    for e in log.by_kind("robot_move", "pick", "place", "swap"):
        # 动作事件的 t 记录的是动作完成时刻；这里用 detail 里的 duration
        action_time += float(e.detail.get("duration", 0.0))
        prev_t = e.t  # noqa: F841  保留以便调试

    swap_count = len(log.by_kind("swap"))
    wait_events = log.by_kind("wait")
    throughput = n_done / makespan if makespan > 0 else 0.0

    return Metrics(
        scheduler=scheduler_name,
        makespan=makespan,
        wafers_done=n_done,
        throughput=throughput,
        wph=throughput * 60.0,
        chamber_utilization=util,
        chamber_idle_total=idle_total,
        robot_busy_ratio=action_time / makespan if makespan > 0 else 0.0,
        swap_count=swap_count,
        wait_count=len(wait_events),
        done_times=done,
    )


def compare(a: Metrics, b: Metrics) -> dict[str, float]:
    """对比两个调度器的关键差异（b 相对 a）。"""
    return {
        "makespan_ratio": a.makespan / b.makespan if b.makespan > 0 else 0.0,
        "speedup": a.makespan / b.makespan if b.makespan > 0 else 0.0,
        "throughput_gain": (b.throughput / a.throughput - 1.0) if a.throughput > 0 else 0.0,
        "idle_reduction": (
            1.0 - b.chamber_idle_total / a.chamber_idle_total if a.chamber_idle_total > 0 else 0.0
        ),
        "avg_util_gain": (
            sum(b.chamber_utilization.values()) / len(b.chamber_utilization)
            - sum(a.chamber_utilization.values()) / len(a.chamber_utilization)
        )
        if b.chamber_utilization and a.chamber_utilization
        else 0.0,
    }
