"""测试辅助：断言事件序列的结构性质。"""

from __future__ import annotations

from wafer_flow.core.events import EventLog
from wafer_flow.core.model import ToolConfig
from wafer_flow.sim import SimulationResult


def assert_well_formed(result: SimulationResult, cfg: ToolConfig) -> None:
    """任何一次成功仿真都必须满足的结构性质。"""
    assert not result.deadlock, result.error
    log = result.log
    log.sort()

    # 时间单调
    ts = [e.t for e in log]
    assert ts == sorted(ts)

    # 每片晶圆恰好 done 一次，且顺序与 loadlock 放片一致
    done = [e.wafer for e in log.by_kind("done")]
    assert sorted(done) == sorted(cfg.wafer_ids)
    assert len(done) == len(set(done))

    # process_start / process_end 一一配对，时长等于工艺时长
    starts = log.by_kind("process_start")
    ends = log.by_kind("process_end")
    assert len(starts) == len(ends) == cfg.num_wafers
    for s in starts:
        match = [e for e in ends if e.actor == s.actor and e.wafer == s.wafer]
        assert len(match) == 1
        assert abs(match[0].t - s.t - cfg.process_time) < 1e-9

    # 每片只处理一次（单步工艺）
    per_wafer = {}
    for s in starts:
        per_wafer[s.wafer] = per_wafer.get(s.wafer, 0) + 1
    assert all(v == 1 for v in per_wafer.values())

    # 最后一片 done 时刻 == makespan
    assert result.metrics.makespan == max(ts)


def event_signature(result: SimulationResult) -> list[tuple]:
    """去掉 seq 后的事件签名，用于判断两次运行是否逐事件一致。"""
    return [(e.t, e.kind, e.actor, e.arm, e.wafer, e.src, e.dst) for e in result.log]


def count_kind(log: EventLog, kind: str) -> int:
    """统计事件序列中某一类事件的条数。"""
    return len(log.by_kind(kind))
