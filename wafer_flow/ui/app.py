"""Streamlit 入口 —— 三层叙事：全流程导览 → 镀膜机内部 → 调度分析。"""

from __future__ import annotations

import sys

import streamlit as st

from wafer_flow import __version__
from wafer_flow.core.model import ToolConfig
from wafer_flow.schedulers import REGISTRY, get_scheduler
from wafer_flow.sim import SimulationEngine, SimulationResult
from wafer_flow.ui import presets, theme
from wafer_flow.ui.sections import analysis, machine, tour


@st.cache_data(show_spinner=False)
def run_all(cfg_dict: dict) -> dict[str, dict]:
    """跑全部已注册调度器并返回可缓存的字典结果。"""
    cfg = ToolConfig.from_dict(cfg_dict)
    out: dict[str, dict] = {}
    for name in REGISTRY:
        out[name] = SimulationEngine(cfg, get_scheduler(name)).run().to_dict()
    return out


def _seed_state() -> None:
    """把控件初值放进 session_state —— 预设按钮靠改它来改控件值。

    控件一旦带 key，就不能同时传 value：两者并存时 Streamlit 只认
    session_state，而首次运行 session_state 里还没有这个 key，控件会落到
    最小值上。所以先播种，再建控件。
    """
    defaults = ToolConfig()
    for field in presets.RANGES:
        st.session_state.setdefault(field, getattr(defaults, field))


def sidebar() -> ToolConfig:
    """渲染侧边栏参数控件并返回设备配置。"""
    _seed_state()
    st.sidebar.markdown("## 仿真参数")
    st.sidebar.caption("改任何参数，三层界面同步刷新")

    st.sidebar.caption("预设工况：")
    cols = st.sidebar.columns(2)
    for index, preset in enumerate(presets.PRESETS):
        if cols[index % 2].button(preset["label"], help=preset["note"], use_container_width=True):
            st.session_state.update(preset["config"])
            st.rerun()

    c = st.sidebar.columns(2)
    c[0].slider("反应腔数", 1, 5, key="num_chambers")
    c[1].slider("晶圆数", 2, 12, key="num_wafers")
    st.sidebar.slider("工艺时长（腔内）", 2.0, 20.0, step=0.5, key="process_time")
    m = st.sidebar.columns(3)
    m[0].number_input("移动耗时", 0.1, 5.0, step=0.1, key="move_time")
    m[1].number_input("取片耗时", 0.1, 2.0, step=0.1, key="pick_time")
    m[2].number_input("放片耗时", 0.1, 2.0, step=0.1, key="place_time")
    st.sidebar.number_input("swap 耗时（一手取一手放）", 0.1, 6.0, step=0.1, key="swap_time")
    st.sidebar.caption("时间单位为抽象仿真单位，只用于相对比较。")
    return ToolConfig(**{field: st.session_state[field] for field in presets.RANGES})


def _result_from_dict(cfg: ToolConfig, d: dict) -> SimulationResult:
    """把缓存的 dict 还原为 SimulationResult（UI 层需要 EventLog / Metrics 对象）。"""
    from wafer_flow.core.events import Event, EventLog
    from wafer_flow.core.metrics import Metrics

    log = EventLog()
    for e in d["events"]:
        log.append(Event(**e))
    log.sort()
    md = d["metrics"]
    metrics = Metrics(
        scheduler=md["scheduler"],
        makespan=md["makespan"],
        wafers_done=md["wafers_done"],
        throughput=md["throughput"],
        wph=md["wph"],
        chamber_utilization=md["chamber_utilization"],
        chamber_idle_total=md["chamber_idle_total"],
        robot_busy_ratio=md["robot_busy_ratio"],
        swap_count=md["swap_count"],
        wait_count=md["wait_count"],
        done_times=md["done_times"],
    )
    return SimulationResult(
        config=cfg,
        scheduler=d["scheduler"],
        log=log,
        metrics=metrics,
        final_state=None,  # type: ignore[arg-type]
        steps=d["steps"],
        deadlock=d["deadlock"],
        error=d["error"],
        decisions=d.get("decisions", []),
    )


def main() -> None:
    """Streamlit 主页：三层叙事入口。"""
    st.set_page_config(page_title="WaferFlow", page_icon="〇", layout="wide", initial_sidebar_state="expanded")
    config = sidebar()
    font_stack = theme.font_stack()
    theme.apply()
    theme.hero(
        title="多腔镀膜机调度仿真台",
        description=(
            "一台薄膜沉积设备（对标拓荆 PECVD/ALD 平台）内部的晶圆调度。"
            "同一台机器，只换算法，看产能差多少。"
        ),
        meta=f"v{__version__} · 仿真时间单位仅用于相对比较 · 自建虚拟机台推演，不是真实产线案例",
    )

    cached = run_all(config.to_dict())
    results = {name: _result_from_dict(config, cached[name]) for name in cached}

    tabs = st.tabs(["① 全流程导览", "② 镀膜机内部", "③ 调度分析"])
    with tabs[0]:
        tour.render(font_stack=font_stack)
    with tabs[1]:
        machine.render(config, results, font_stack=font_stack)
    with tabs[2]:
        analysis.render(config, results, font_stack=font_stack)

    st.divider()
    st.caption(
        "说明：这是自建的虚拟机台推演，不是真实 Wafer 调度案例。"
        "工艺模型刻意简化为单步工艺、腔容量 1，目的是把「调度」这个变量隔离出来。"
        "  ·  © 2026 OverbearingPearl · Apache-2.0"
    )


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--help":  # pragma: no cover
        print("streamlit run wafer_flow/ui/app.py")
    main()
