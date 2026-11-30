"""第二层 · 镀膜机内部仿真（核心）。

多腔 + 双臂机械手，Naive vs Optimized 并排动画。
每个动作都从事件序列驱动，旁白是大白话，两侧面板严格等高对齐。

本层直接消费 app.py 缓存的 SimulationResult，与第三层共用同一份事件序列。
"""

from __future__ import annotations

import streamlit as st

from wafer_flow.core.model import ToolConfig
from wafer_flow.schedulers import get_scheduler
from wafer_flow.sim import SimulationResult
from wafer_flow.ui import theme
from wafer_flow.ui.components import animator


def render(
    config: ToolConfig,
    results: dict[str, SimulationResult],
    *,
    font_stack: str | None = None,
) -> None:
    """并排渲染两种调度器的镀膜机动画与关键指标。"""
    st.subheader("② 一台多腔镀膜机的内部 —— 晶圆怎么被调度")
    st.caption(
        "同一台机器（同腔数、同双臂、同工艺时长），只换调度算法。"
        "看机械手怎么动、腔体什么时候亮（镀膜中）、什么时候空着。"
    )

    # 两个面板各自是一个 iframe、各自一条时钟；点一下按钮换掉 nonce，
    # 两份播放器文档同时失效重载，于是从同一时刻起跑——先停的那台就是
    # makespan 更短的。速度倍率两边同步，差的是"多久干完"这件事本身。
    nonce = st.session_state.get("panel_replay", 0)
    if st.button("同时重播两个面板", help="两侧从同一时刻、同一倍速起跑，先停下来的 makespan 更短。"):
        st.session_state["panel_replay"] = nonce + 1
        st.rerun()

    col_l, col_r = st.columns(2, gap="large")
    panels = (("naive", "策略 A · BASELINE"), ("optimized", "策略 B · CANDIDATE"))
    for col, (name, badge) in zip((col_l, col_r), panels, strict=True):
        with col:
            sched = get_scheduler(name)
            result = results[name]
            m = result.metrics
            util = sum(m.chamber_utilization.values()) / len(m.chamber_utilization)

            # 固定高度头部 + 固定高度舞台 + 2×2 指标网格：两侧像素级对齐
            theme.panel_header(sched.label, sched.summary, badge)
            animator.render(
                animator.machine_scene(config.chamber_ids, config.wafer_ids),
                result.log.to_list(),
                time_scale=0.55,
                font_stack=font_stack,
                nonce=f"{nonce}-{name}",
            )
            if result.deadlock:
                st.error(f"死锁：{result.error}")
            theme.metric_grid(
                [
                    (f"完成 {config.num_wafers} 片用时", f"{m.makespan:g}"),
                    ("腔体平均利用率", f"{util:.0%}"),
                    ("腔体空闲总计", f"{m.chamber_idle_total:g}"),
                    ("swap 次数", str(m.swap_count)),
                ]
            )
            theme.points("策略要点 / 不变量", list(sched.invariants))

    n, o = results["naive"].metrics.makespan, results["optimized"].metrics.makespan
    if o < n:
        theme.note(
            "外行看：右边（Optimized）的腔体几乎一直在亮（镀膜中），机械手很少闲着；"
            "左边（Naive）腔体经常空着，等机械手跑一个来回。\n\n"
            "内行看：Optimized 持新片提前到腔前守着，腔一完成立刻 swap（一手取一手放），"
            "腔体空闲从「一个来回」压缩到「一次 swap」。数据见第三层。"
        )
    else:
        theme.note(
            "外行看：本组参数下 swap 比「取一片 + 放一片」还慢，"
            "右边的双臂交换没占到便宜，反而更慢。\n\n"
            "这不是 bug —— 真实设备也是在「工艺时间」和「交换时间」之间权衡，"
            "才会选单臂或双臂。把 swap 耗时调回 1.0 以下就能看到双臂的优势。"
        )
