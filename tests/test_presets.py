"""预设工况 —— 一处定义、两个界面共用，文案里的结论必须真的成立。

这些测试保护两件事：预设值必须落在控件范围内（否则点一下按钮就是
StreamlitAPIException 或滑块被静默夹到边界），以及每个预设旁边的
文案说的是它实际跑出来的结果——文案写错比没有文案更糟。
"""

from __future__ import annotations

import pytest

from wafer_flow.core.model import ToolConfig
from wafer_flow.schedulers import get_scheduler
from wafer_flow.sim import SimulationEngine
from wafer_flow.ui.presets import PRESETS, RANGES


def makespan(name: str, config: dict) -> float:
    """按预设配置跑一次，返回该调度器的 makespan。"""
    return SimulationEngine(ToolConfig(**config), get_scheduler(name)).run().metrics.makespan


def test_every_preset_fits_the_widgets():
    for preset in PRESETS:
        assert set(preset["config"]) == set(RANGES)
        for field, value in preset["config"].items():
            low, high, step = RANGES[field]
            assert low <= value <= high, f"{preset['id']}.{field} 超出控件范围"
            steps = (value - low) / step
            assert abs(steps - round(steps)) < 1e-9, f"{preset['id']}.{field} 不在步长上"


def test_presets_are_identifiable_and_different():
    ids = [p["id"] for p in PRESETS]
    assert len(ids) == len(set(ids))
    assert all(p["label"] and p["note"] for p in PRESETS)
    configs = [tuple(sorted(p["config"].items())) for p in PRESETS]
    assert len(configs) == len(set(configs))


@pytest.mark.parametrize("preset_id", [p["id"] for p in PRESETS])
def test_preset_verdict_matches_its_label(preset_id: str):
    """每个预设都真的翻转或保持结论，与文案一致。"""
    config = next(p["config"] for p in PRESETS if p["id"] == preset_id)
    naive = makespan("naive", config)
    optimized = makespan("optimized", config)
    if preset_id == "slow-swap":
        # 「swap 太慢（看权衡）」的意义就在于 Optimized 反而更慢。
        assert optimized > naive
    else:
        assert optimized < naive
