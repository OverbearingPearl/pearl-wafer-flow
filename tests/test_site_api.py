"""静态站点的接口层 —— 网页里看到的一切都出自这里的 JSON。

这些测试不碰浏览器：它们验证的是"页面能拿到什么"。真正的加载由
`wafer_flow.ui.site_build` 产出的站点在 CI 里跑一遍冒烟检查。
"""

from __future__ import annotations

import itertools
import json
import zipfile

import pytest

from wafer_flow.core.model import ToolConfig
from wafer_flow.schedulers import get_scheduler
from wafer_flow.sim import SimulationEngine
from wafer_flow.ui import presets, site_api, site_build

BASE = {"num_chambers": 2, "num_wafers": 4, "process_time": 6, "arms": 2}


def payload(**overrides):
    """按给定参数跑一遍接口，返回解析后的 JSON。"""
    config = {**BASE, **overrides}
    return json.loads(site_api.run(json.dumps(config)))


def test_payload_carries_both_players_and_four_metrics():
    data = payload()
    assert set(data["panels"]) == {"naive", "optimized"}
    for panel in data["panels"].values():
        assert panel["html"].startswith("<!DOCTYPE html>")
        assert "<script" in panel["html"]
        assert len(panel["metrics"]) == 4
        assert panel["badge"] and panel["label"] and panel["invariants"]
    assert data["tour"]["html"].startswith("<!DOCTYPE html>")
    assert data["version"]


def test_machine_player_syncs_replay_and_speed_without_sharing_the_clock():
    from wafer_flow.ui.components import animator

    scene = animator.machine_scene(["chamber:1"], ["A"])
    events = [{"t": 1.0, "kind": "pick", "actor": "robot", "arm": 0, "wafer": "A",
               "src": "loadlock", "dst": None, "caption": "", "detail": {"duration": 0.5}}]
    machine = animator.player_html(scene, events)
    tour = animator.player_html({"kind": "fab_tour", "nodes": [], "waferIds": ["W"]}, events)

    # 两种播放器共享同一份 JS 模板，靠场景值在运行时决定是否接入联动。
    assert '"kind": "machine"' in machine and '"kind": "fab_tour"' in tour
    assert "if (kind === 'machine')" in machine
    assert "new BroadcastChannel(name)" in machine
    assert "announce('replay')" in machine and "announce('speed'" in machine
    # 联动只发信号：重播不带进度/时间，倍速只带下拉值。
    assert "announce('replay');" in machine  # 无第二个参数
    assert "function setSpeed(v){ speedSel.value = v; }" in machine
    # 两侧各自算 total，绝不共享时钟刻度。
    assert "const total = Math.max(...events.map(e => e.t)" in machine


def test_presets_come_from_the_same_definition_as_the_sidebar():
    data = payload()
    assert [p["id"] for p in data["presets"]] == ["default", "slow-swap", "wide"]
    assert data["presets"] == presets.PRESETS


def test_events_are_shipped_whole_so_the_download_is_the_real_log():
    data = payload()
    engine = SimulationEngine(ToolConfig.from_dict(BASE), get_scheduler("naive"))
    log = engine.run().log
    # 页面自己截断到前 200 行，载荷则必须是完整的一份：下载的是数据等价，
    # 而不是逐字节相同——JavaScript 的 JSON.stringify 会把 42.0 写成 42。
    assert data["events"]["naive"] == log.to_list()
    assert len(data["events"]["naive"]) == data["gantt"]["naive"]["events"]
    assert any(event["detail"].get("decision") for event in data["events"]["naive"])


def test_payload_never_mentions_a_web_framework():
    data = payload()
    players = [panel["html"] for panel in data["panels"].values()]
    players.append(data["tour"]["html"])
    for html in players:
        for marker in ("streamlit", "plotly"):
            assert marker not in html.lower()


def test_config_reaches_the_panels():
    data = payload(num_chambers=3, num_wafers=7)
    assert data["config"]["num_wafers"] == 7
    assert len(data["gantt"]["naive"]["rows"]) == 4  # 三个腔体 + 机械手
    assert data["panels"]["naive"]["metrics"][0][0] == "完成 7 片用时"


def test_gantt_rows_stay_inside_the_horizon():
    data = payload()
    gantt = data["gantt"]["optimized"]
    rows = [row["id"] for row in gantt["rows"]]
    assert rows[-1] == "robot"
    assert len(rows[:-1]) == 2 and all(row.startswith("chamber:") for row in rows[:-1])
    kinds = {span["kind"] for span in gantt["spans"]}
    assert {"process", "idle", "robot_move"} <= kinds
    assert gantt["horizon"] > 0
    for span in gantt["spans"]:
        assert 0 <= span["start"] < span["end"] <= gantt["horizon"] + 1e-9
        assert span["row"] in rows


def test_chamber_spans_tile_the_whole_horizon():
    gantt = payload()["gantt"]["naive"]
    for row in gantt["rows"][:-1]:
        spans = sorted(
            (span for span in gantt["spans"] if span["row"] == row["id"]),
            key=lambda span: span["start"],
        )
        assert spans[0]["start"] == 0
        assert spans[-1]["end"] == gantt["horizon"]
        for left, right in itertools.pairwise(spans):
            assert left["end"] == pytest.approx(right["start"])


def test_decisions_and_table_describe_both_runs():
    data = payload()
    assert set(data["decisions"]) == {"naive", "optimized"}
    for rows in data["decisions"].values():
        assert rows
        assert [row["n"] for row in rows] == list(range(1, len(rows) + 1))
        assert all(len(row) == 8 for row in rows)
    table = data["table"]
    assert len(table["columns"]) == len(table["rows"][0])
    assert len(table["rows"]) == 2
    assert table["rows"][0][0] != table["rows"][1][0]


def test_compare_reports_an_improvement_and_a_verdict():
    data = payload()
    labels = [card[0] for card in data["compare"]["cards"]]
    assert "Optimized 提速" in labels
    assert "×" in data["compare"]["cards"][0][1]
    assert len(data["verdict"]) > 20


def test_slow_swap_flips_the_verdict():
    fast = payload(swap_time=1.0)
    slow = payload(swap_time=6.0, num_wafers=5)
    assert fast["compare"]["faster"] is True
    assert fast["compare"]["caveat"] == ""
    assert slow["compare"]["faster"] is False
    assert slow["compare"]["caveat"]
    assert "swap" in slow["verdict"]


def test_build_packages_the_engine_and_skips_the_streamlit_layer(tmp_path):
    site_build.build(tmp_path / "site")
    out = tmp_path / "site"
    names = zipfile.ZipFile(out / "pkg.zip").namelist()
    assert "wafer_flow/ui/site_api.py" in names
    assert "wafer_flow/ui/components/animator.py" in names
    assert not [name for name in names if "sections" in name or name.endswith("app.py")]
    assert "wafer_flow/ui/site_build.py" not in names
    license_text = (out / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text and "OverbearingPearl" in license_text
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "__VERSION__" not in page
    assert "app.js" in page
    assert (out / "app.js").exists() and (out / "style.css").exists()


def test_build_refuses_a_module_level_ui_import(tmp_path):
    module = tmp_path / "bad.py"
    module.write_text("import streamlit as st\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        site_build.check_imports([module])

    module.write_text("def lazy():\n    import streamlit as st\n    return st\n", encoding="utf-8")
    site_build.check_imports([module])

    module.write_text("try:\n    import plotly.express as px\nexcept ImportError:\n    px = None\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        site_build.check_imports([module])
