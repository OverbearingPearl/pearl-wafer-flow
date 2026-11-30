"""调度策略测试：正确性、可复现性、不变量、相对优势。"""

from __future__ import annotations

import itertools

import pytest

from tests.helpers import assert_well_formed, event_signature
from wafer_flow import SimulationEngine, ToolConfig, get_scheduler
from wafer_flow.core.metrics import compare
from wafer_flow.schedulers.base import DeadlockError  # noqa: F401


@pytest.mark.parametrize(
    "cfg",
    [
        ToolConfig(),
        ToolConfig(num_chambers=1, num_wafers=3),
        ToolConfig(num_chambers=3, num_wafers=7),
        ToolConfig(num_chambers=5, num_wafers=10),
        ToolConfig(process_time=2.0),  # 工艺极短：机械手成为瓶颈
        ToolConfig(process_time=20.0),  # 工艺极长：腔体空闲占主导
        ToolConfig(swap_time=0.3, pick_time=0.8, place_time=0.8),  # swap 明显划算
        ToolConfig(swap_time=2.0, pick_time=0.2, place_time=0.2),  # swap 反而更慢
    ],
)
@pytest.mark.parametrize("name", ["naive", "optimized"])
def test_completes_without_deadlock_across_parameters(cfg: ToolConfig, name: str) -> None:
    result = SimulationEngine(cfg, get_scheduler(name)).run()
    assert_well_formed(result, cfg)


def test_is_deterministic_and_reproducible() -> None:
    """两次运行逐事件一致 —— 面试官可以现场重跑得到同样的甘特图。"""
    for name in ("naive", "optimized"):
        a = SimulationEngine(ToolConfig(), get_scheduler(name)).run()
        b = SimulationEngine(ToolConfig(), get_scheduler(name)).run()
        assert event_signature(a) == event_signature(b)


def test_optimized_also_reproducible_from_json_roundtrip() -> None:
    import json

    from wafer_flow.core.events import Event, EventLog

    r = SimulationEngine(ToolConfig(), get_scheduler("optimized")).run()
    data = json.loads(r.log.to_json())
    log2 = EventLog()
    for d in data:
        log2.append(Event(**d))
    log2.sort()
    assert event_signature_from_log(log2) == event_signature(r)


def event_signature_from_log(log) -> list[tuple]:
    """去掉 seq 后的日志事件签名，用于比较两次运行是否逐事件一致。"""
    return [(e.t, e.kind, e.actor, e.arm, e.wafer, e.src, e.dst) for e in log]


def test_naive_never_swaps_optimized_does() -> None:
    cfg = ToolConfig()
    naive = SimulationEngine(cfg, get_scheduler("naive")).run()
    opt = SimulationEngine(cfg, get_scheduler("optimized")).run()
    assert naive.metrics.swap_count == 0
    assert opt.metrics.swap_count >= 1


def test_optimized_beats_naive_on_default_config() -> None:
    """默认参数下的回归基线：42 → 29，提速 1.45×，空闲减半。"""
    cfg = ToolConfig()
    naive = SimulationEngine(cfg, get_scheduler("naive")).run()
    opt = SimulationEngine(cfg, get_scheduler("optimized")).run()
    assert naive.metrics.makespan == pytest.approx(42.0)
    assert opt.metrics.makespan == pytest.approx(29.0)
    assert opt.metrics.makespan < naive.metrics.makespan
    assert opt.metrics.chamber_idle_total < naive.metrics.chamber_idle_total
    assert opt.metrics.throughput > naive.metrics.throughput
    assert naive.metrics.makespan / opt.metrics.makespan == pytest.approx(1.448, rel=1e-3)


@pytest.mark.parametrize(
    "chambers,wafers,process",
    list(itertools.product([1, 2, 3, 4], [4, 6, 9], [4.0, 6.0, 10.0])),
)
def test_parameter_sweep_produces_valid_results(
    chambers: int, wafers: int, process: float
) -> None:
    """参数扫描：任何合法配置下两策略都跑完所有片、不死锁、指标自洽。

    这里刻意不再要求 Optimized 永远更快 —— swap 比取+放慢时它可能更慢，
    这与真实 cluster tool 的单臂/双臂权衡一致。
    """
    cfg = ToolConfig(num_chambers=chambers, num_wafers=wafers, process_time=process)
    for name in ("naive", "optimized"):
        r = SimulationEngine(cfg, get_scheduler(name)).run()
        assert not r.deadlock, r.error
        assert r.metrics.wafers_done == wafers
        assert len(r.log.by_kind("done")) == wafers
        assert r.metrics.makespan > 0
        assert all(0.0 <= u <= 1.0 + 1e-9 for u in r.metrics.chamber_utilization.values())


@pytest.mark.parametrize(
    "swap,pick,place",
    list(itertools.product([0.1, 1.0, 3.0], [0.1, 0.5, 2.0], [0.1, 0.5, 2.0])),
)
def test_timing_parameter_sweep_produces_valid_results(
    swap: float, pick: float, place: float
) -> None:
    """时间参数也要扫 —— 原扫描漏了这一维，导致 UI 文案矛盾没被发现。"""
    cfg = ToolConfig(swap_time=swap, pick_time=pick, place_time=place)
    for name in ("naive", "optimized"):
        r = SimulationEngine(cfg, get_scheduler(name)).run()
        assert not r.deadlock, r.error
        assert r.metrics.wafers_done == cfg.num_wafers
        assert r.metrics.makespan > 0


def test_dual_arm_can_lose_when_swap_costs_more_than_pick_and_place() -> None:
    """双臂不是万能：swap=3.0、取放各 0.1 时，双臂交换反而拖慢。

    这正是设备选型里的真实权衡：交换慢或工艺占主导时，单臂同样合理。
    """
    cfg = ToolConfig(swap_time=3.0, pick_time=0.1, place_time=0.1)
    naive = SimulationEngine(cfg, get_scheduler("naive")).run()
    opt = SimulationEngine(cfg, get_scheduler("optimized")).run()
    cmp_ = compare(naive.metrics, opt.metrics)
    assert cmp_["speedup"] < 1.0
    assert cmp_["throughput_gain"] < 0.0
    assert cmp_["idle_reduction"] < 0.0


def test_optimized_respects_single_arm_invariant() -> None:
    """一臂留空：每次 swap 之前，另一臂必须为空（从事件序列独立重建验证）。"""
    cfg = ToolConfig()
    r = SimulationEngine(cfg, get_scheduler("optimized")).run()
    arms: list[str | None] = [None, None]
    checked = 0
    for e in r.log:
        if e.kind == "pick":
            assert arms[e.arm] is None, f"{e.arm} 臂在 pick 时非空"
            arms[e.arm] = e.wafer
        elif e.kind == "place":
            assert arms[e.arm] == e.wafer
            arms[e.arm] = None
        elif e.kind == "swap":
            other = 1 - e.arm
            assert arms[other] is None, f"swap 前另一臂持有 {arms[other]}，违反「一臂留空」"
            assert arms[e.arm] == e.wafer
            arms[e.arm] = None
            arms[other] = e.detail["wafer_out"]
            checked += 1
    assert checked >= 1


def test_optimized_never_holds_two_wafers_before_entering_chamber() -> None:
    """不满手去腔：机械手在到达腔（robot_move 到 chamber）时，最多持 1 片。"""
    cfg = ToolConfig()
    r = SimulationEngine(cfg, get_scheduler("optimized")).run()
    arms: list[str | None] = [None, None]
    for e in r.log:
        if e.kind == "pick":
            arms[e.arm] = e.wafer
        elif e.kind == "place":
            arms[e.arm] = None
        elif e.kind == "swap":
            arms[e.arm] = None
            arms[1 - e.arm] = e.detail["wafer_out"]
        elif e.kind == "robot_move" and e.dst and e.dst.startswith("chamber"):
            held = [w for w in arms if w is not None]
            assert len(held) <= 1, f"到腔前持有 {held}，违反「不满手去腔」"


def test_more_chambers_lower_utilization_single_robot_is_bottleneck() -> None:
    """面试讨论点：单机械手伺候更多腔 → 利用率下降 → 调度更重要。"""
    utils = []
    for ch in (1, 2, 3, 5):
        cfg = ToolConfig(num_chambers=ch, num_wafers=10)
        r = SimulationEngine(cfg, get_scheduler("optimized")).run()
        utils.append(sum(r.metrics.chamber_utilization.values()) / ch)
    assert utils == sorted(utils, reverse=True), utils
    assert utils[-1] < utils[0]


def test_scheduler_registry_and_describe() -> None:
    from wafer_flow.schedulers import REGISTRY

    assert set(REGISTRY) == {"naive", "optimized"}
    for name, cls in REGISTRY.items():
        s = cls()
        d = s.describe()
        assert d["name"] == name
        assert d["invariants"]
        assert d["summary"]


def test_unknown_scheduler_raises() -> None:
    with pytest.raises(ValueError, match="未知调度器"):
        get_scheduler("nope")


def test_config_rejects_unknown_keys() -> None:
    """拼错的配置键不能静默吞掉 —— 否则改了参数却以为生效了。"""
    with pytest.raises(ValueError, match="未知配置项"):
        ToolConfig.from_dict({"proces_time": 99.0})
