"""仿真引擎测试：事件生成、前置条件校验、死锁检测。"""

from __future__ import annotations

import pytest

from tests.helpers import assert_well_formed
from wafer_flow import SimulationEngine, ToolConfig, get_scheduler
from wafer_flow.schedulers.base import Action, DeadlockError, Scheduler, ToolState


class AlwaysIdle(Scheduler):
    """永远不动 —— 必须触发死锁。"""

    name = "always_idle"

    def decide(self, state: ToolState) -> list[Action]:
        return []


class PickFromEmpty(Scheduler):
    """从空腔取片 —— 前置条件校验必须拦住。"""

    name = "pick_from_empty"

    def decide(self, state: ToolState) -> list[Action]:
        from wafer_flow.schedulers.base import move, pick

        return [move("chamber:1"), pick(0, "chamber:1")]


class PlaceRawToLoadlock(Scheduler):
    """把未处理的晶圆直接送出 —— 必须被拦（单步工艺不能跳过）。"""

    name = "place_raw"

    def decide(self, state: ToolState) -> list[Action]:
        from wafer_flow.schedulers.base import pick, place

        if state.robot.arms[0] is None and state.pending:
            return [pick(0, "loadlock")]
        return [place(0, "loadlock")]


class DoubleArmSwapViolation(Scheduler):
    """两臂都持片再 swap —— 违反不变量 I1，必须被拦。

    流程：放 A 进腔1 → 回出入口用两臂各取一片 → 去腔1 swap。
    第四轮 decide 时 arm1 非空，引擎必须拒绝。
    """

    name = "double_arm"

    def decide(self, state: ToolState) -> list[Action]:
        from wafer_flow.schedulers.base import move, pick, place, swap, wait_until

        r = state.robot
        c1 = state.chambers["chamber:1"]
        to_ll = [move("loadlock")] if r.position != "loadlock" else []

        if c1.is_empty and r.arms == [None, None] and state.pending:
            return to_ll + [pick(0, "loadlock")]
        if c1.is_empty and r.arms[0] is not None and r.arms[1] is None:
            return [move("chamber:1"), place(0, "chamber:1")]
        if r.arms == [None, None] and len(state.pending) >= 2:
            return to_ll + [pick(0, "loadlock"), pick(1, "loadlock")]
        if r.arms[0] is not None and r.arms[1] is not None:
            return [move("chamber:1"), wait_until("chamber:1"), swap(0, "chamber:1")]
        return []


@pytest.mark.parametrize("cfg", [ToolConfig(), ToolConfig(num_chambers=3, num_wafers=5)])
@pytest.mark.parametrize("name", ["naive", "optimized"])
def test_engines_produce_well_formed_logs(cfg: ToolConfig, name: str) -> None:
    result = SimulationEngine(cfg, get_scheduler(name)).run()
    assert_well_formed(result, cfg)


def test_no_action_is_deadlock() -> None:
    result = SimulationEngine(ToolConfig(num_wafers=2), AlwaysIdle()).run()
    assert result.deadlock
    assert "无动作" in (result.error or "")


def test_pick_from_empty_chamber_is_rejected() -> None:
    result = SimulationEngine(ToolConfig(num_wafers=2), PickFromEmpty()).run()
    assert result.deadlock
    assert "前置条件不满足" in (result.error or "")


def test_raw_wafer_cannot_exit() -> None:
    result = SimulationEngine(ToolConfig(num_wafers=2), PlaceRawToLoadlock()).run()
    assert result.deadlock
    assert "未完成工艺" in (result.error or "")


def test_swap_with_both_arms_loaded_is_rejected() -> None:
    """不变量 I1：swap 需要一臂空。违反它正是真实设备死锁的典型成因。"""
    result = SimulationEngine(ToolConfig(num_wafers=4), DoubleArmSwapViolation()).run()
    assert result.deadlock
    assert "一臂空" in (result.error or "")


def test_events_carry_both_caption_and_detail() -> None:
    """双层叙事：动作事件既有外行旁白，也有技术细节。"""
    result = SimulationEngine(ToolConfig(), get_scheduler("optimized")).run()
    moves = result.log.by_kind("robot_move")
    assert moves
    for e in moves:
        assert e.caption
        assert "duration" in e.detail
    swaps = result.log.by_kind("swap")
    assert swaps
    for e in swaps:
        assert "wafer_out" in e.detail and "wafer_in" in e.detail


def test_decisions_trace_records_scheduler_reasoning() -> None:
    result = SimulationEngine(ToolConfig(), get_scheduler("optimized")).run()
    assert result.decisions
    assert all("note" in d and "actions" in d for d in result.decisions)
    # 至少有一次决策明确写了 swap 的理由
    assert any("swap" in d["note"] for d in result.decisions)


def test_deadlock_error_is_importable_from_package_root() -> None:
    from wafer_flow.schedulers import DeadlockError as DE

    assert DE is DeadlockError


def test_wait_caption_distinguishes_proactive_from_passive() -> None:
    """同样是 wait，Optimized 是"拿着新片守着"（前瞻），Naive 是"空手干等"（被动）。
    旁白不能把两者混为一谈 —— 这是外行理解算法差异的关键线索。"""
    cfg = ToolConfig()
    naive = SimulationEngine(cfg, get_scheduler("naive")).run()
    opt = SimulationEngine(cfg, get_scheduler("optimized")).run()
    n_waits = naive.log.by_kind("wait")
    o_waits = opt.log.by_kind("wait")
    # Naive 永远空手等
    assert n_waits and all("空手" in e.caption for e in n_waits)
    assert all(e.detail["holding_raw"] is False for e in n_waits)
    # Optimized 主循环里是拿着新片等（前瞻）；收尾阶段等最后一片时才空手
    assert any("拿着新片" in e.caption for e in o_waits)
    assert any(e.detail["holding_raw"] is True for e in o_waits)
    # 文案与 detail 永远一致
    for e in n_waits + o_waits:
        assert ("拿着新片" in e.caption) == e.detail["holding_raw"]


def test_engine_can_run_twice_and_returns_fresh_results() -> None:
    """同一引擎重复 run 应重新仿真，而不是静默返回第一次的旧结果。"""
    eng = SimulationEngine(ToolConfig(), get_scheduler("naive"))
    r1 = eng.run()
    r2 = eng.run()
    assert r1.metrics.makespan == r2.metrics.makespan
    assert len(r1.log) == len(r2.log)
    assert [e.t for e in r1.log] == [e.t for e in r2.log]
    assert r1.log is not r2.log


def test_result_to_dict_includes_decisions() -> None:
    """UI 缓存链路依赖 decisions；漏掉会让第三层「决策追溯」变成空表。"""
    r = SimulationEngine(ToolConfig(), get_scheduler("naive")).run()
    d = r.to_dict()
    assert "decisions" in d
    assert len(d["decisions"]) == len(r.decisions) > 0
