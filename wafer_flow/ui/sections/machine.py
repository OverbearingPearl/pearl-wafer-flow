"""第二层 · 镀膜机内部仿真（核心）。

多腔 + 双臂机械手，Naive vs Optimized 并排动画。
每个动作都从事件序列驱动，旁白是大白话，右侧是实时指标。
"""

from __future__ import annotations

import streamlit as st

from wafer_flow.core.model import ToolConfig
from wafer_flow.schedulers import get_scheduler
from wafer_flow.sim import SimulationEngine
from wafer_flow.ui.components import animator


def _metrics_row(r, label_color: str) -> None:
    m = r.metrics
    util = sum(m.chamber_utilization.values()) / len(m.chamber_utilization)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("完成 6 片用时", f"{m.makespan:g}")
    c2.metric("腔体平均利用率", f"{util:.0%}")
    c3.metric("腔体空闲总计", f"{m.chamber_idle_total:g}")
    c4.metric("swap 次数", f"{m.swap_count}")
    if r.deadlock:
        st.error(f"死锁：{r.error}")


def render(config: ToolConfig) -> None:
    st.subheader("② 一台多腔镀膜机的内部 —— 晶圆怎么被调度")
    st.caption(
        "同一台机器（同腔数、同双臂、同工艺时长），只换调度算法。"
        "看机械手怎么动、腔体什么时候亮（镀膜中）、什么时候空着。"
    )

    col_l, col_r = st.columns(2)
    for col, name in zip((col_l, col_r), ("naive", "optimized"), strict=True):
        with col:
            sched = get_scheduler(name)
            result = SimulationEngine(config, sched).run()
            st.markdown(f"**{sched.label}**")
            st.caption(sched.summary)
            animator.render(
                animator.machine_scene(config.chamber_ids, config.wafer_ids),
                result.log.to_list(),
                time_scale=0.55,
                height=500,
                key=f"anim-{name}-{config.num_chambers}-{config.num_wafers}-{config.process_time}",
            )
            _metrics_row(result, name)
            with st.expander("这个算法的策略要点"):
                for inv in sched.invariants:
                    st.markdown(f"- {inv}")

    st.info(
        "外行看：右边两个腔几乎一直在亮（镀膜中），机械手很少闲着；左边腔体经常空着等机械手跑来回。\n\n"
        "内行看：Optimized 持新片提前到腔前守着，腔一完成立刻 swap（一手取一手放），"
        "腔体空闲从「一个来回」压缩到「一次 swap」。数据见第三层。"
    )
