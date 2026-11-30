"""指标与导览脚本测试。"""

from __future__ import annotations

import pytest

from wafer_flow import SimulationEngine, ToolConfig, compare, get_scheduler
from wafer_flow.core.metrics import compute_metrics
from wafer_flow.narrative import FOCUS_STATION, STATIONS, build_tour_script, stations_to_scene


def test_metrics_values_on_known_run() -> None:
    cfg = ToolConfig()
    r = SimulationEngine(cfg, get_scheduler("optimized")).run()
    m = r.metrics
    assert m.scheduler == "optimized"
    assert m.wafers_done == 6
    assert m.makespan == pytest.approx(29.0)
    # 腔体忙碌时间 = 6 片 × 6.0 = 36，均分到 2 腔 → 18 / 29
    for u in m.chamber_utilization.values():
        assert u == pytest.approx(18.0 / 29.0)
    assert m.chamber_idle_total == pytest.approx(2 * 29.0 - 36.0)
    assert m.throughput == pytest.approx(6 / 29.0)
    assert m.wph == pytest.approx(6 / 29.0 * 60)
    assert m.swap_count == 4
    assert set(m.done_times) == set(cfg.wafer_ids)


def test_compare_reports_relative_gains() -> None:
    cfg = ToolConfig()
    a = SimulationEngine(cfg, get_scheduler("naive")).run().metrics
    b = SimulationEngine(cfg, get_scheduler("optimized")).run().metrics
    c = compare(a, b)
    assert c["speedup"] == pytest.approx(42.0 / 29.0)
    assert c["throughput_gain"] == pytest.approx(42.0 / 29.0 - 1.0)
    assert c["idle_reduction"] == pytest.approx(1.0 - 22.0 / 48.0)
    assert c["avg_util_gain"] == pytest.approx(18.0 / 29.0 - 18.0 / 42.0)


def test_metrics_are_derived_only_from_log() -> None:
    """同一份日志用 compute_metrics 重算，结果与 engine 给出的一致。"""
    cfg = ToolConfig()
    r = SimulationEngine(cfg, get_scheduler("naive")).run()
    again = compute_metrics(r.log, cfg, "naive")
    assert again.to_dict() == r.metrics.to_dict()


# ------------------------------------------------------------------ 导览脚本
def test_tour_script_is_monotonic_and_uses_valid_stations() -> None:
    log = build_tour_script()
    ts = [e.t for e in log]
    assert ts == sorted(ts)
    ids = {s.id for s in STATIONS}
    for e in log:
        if e.kind == "wafer_move":
            assert e.src in ids and e.dst in ids
            assert e.detail["duration"] > 0
        if e.kind in ("highlight", "focus"):
            assert e.detail["target"] in ids


def test_tour_ends_by_focusing_on_deposition() -> None:
    log = build_tour_script()
    focus = [e for e in log if e.kind == "focus"]
    assert len(focus) == 1
    assert focus[0].detail["target"] == FOCUS_STATION == "dep"
    # focus 之后还有一条引导旁白
    after = [e for e in log if e.t > focus[0].t]
    assert any(e.kind == "narrate" for e in after)
    # 全脚本约 30 秒
    assert 25 <= log.end_time <= 35


def test_tour_shows_the_loop_at_least_twice() -> None:
    """外行必须看到「回到镀膜」至少一次，才能理解前道是循环。"""
    moves = [e for e in build_tour_script() if e.kind == "wafer_move"]
    dep_arrivals = [e for e in moves if e.dst == "dep"]
    assert len(dep_arrivals) >= 2


def test_stations_scene_marks_single_focus() -> None:
    scene = stations_to_scene()
    focuses = [n for n in scene["nodes"] if n["focus"]]
    assert len(focuses) == 1 and focuses[0]["id"] == "dep"
    assert scene["focus"] == "dep"
    assert [n["id"] for n in scene["nodes"]] == [s.id for s in STATIONS]
