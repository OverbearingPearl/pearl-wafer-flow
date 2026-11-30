"""第三层 · 调度分析（给面试官）。

指标对比、甘特图、事件序列表、决策追溯 —— 全部从同一份 EventLog 推导。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from wafer_flow.core.metrics import compare
from wafer_flow.sim import SimulationResult
from wafer_flow.ui.components import gantt


def _metrics_table(results: dict[str, SimulationResult]) -> pd.DataFrame:
    rows = []
    for r in results.values():
        m = r.metrics
        util = sum(m.chamber_utilization.values()) / len(m.chamber_utilization)
        rows.append(
            {
                "调度器": r.scheduler,
                "完成用时 (makespan)": m.makespan,
                "吞吐 (片/单位时间)": round(m.throughput, 3),
                "腔体平均利用率": f"{util:.1%}",
                "腔体空闲总计": m.chamber_idle_total,
                "机械手忙碌占比": f"{m.robot_busy_ratio:.1%}",
                "swap 次数": m.swap_count,
                "死锁": "是" if r.deadlock else "否",
            }
        )
    return pd.DataFrame(rows).set_index("调度器")


def _events_table(r: SimulationResult, limit: int = 200) -> pd.DataFrame:
    rows = []
    for e in r.log:
        rows.append(
            {
                "t": e.t,
                "事件": e.kind,
                "执行者": e.actor,
                "臂": str(e.arm) if e.arm is not None else "",
                "晶圆": e.wafer or "",
                "从": e.src or "",
                "到": e.dst or "",
                "耗时": f"{e.detail['duration']:g}" if "duration" in e.detail else "",
                "旁白（外行）": e.caption,
                "决策（面试官）": e.detail.get("decision", ""),
            }
        )
    return pd.DataFrame(rows).head(limit)


def render(config, results: dict[str, SimulationResult]) -> None:
    st.subheader("③ 调度分析 —— 数字从哪里来")
    st.caption("所有指标、甘特图、事件表都从同一份事件序列推导。动画里看到的 = 这里算出的。")

    names = list(results)
    if len(names) >= 2:
        a, b = results[names[0]], results[names[1]]
        cmp_ = compare(a.metrics, b.metrics)
        c1, c2, c3 = st.columns(3)
        c1.metric("Optimized 提速", f"{cmp_['speedup']:.2f}×", f"makespan {a.metrics.makespan:g} → {b.metrics.makespan:g}")
        c2.metric("吞吐提升", f"+{cmp_['throughput_gain']:.0%}")
        c3.metric("腔体空闲减少", f"{cmp_['idle_reduction']:.0%}", f"{a.metrics.chamber_idle_total:g} → {b.metrics.chamber_idle_total:g}")

    st.markdown("#### 指标对比")
    st.dataframe(_metrics_table(results), width="stretch")
    st.caption("时间单位为抽象仿真单位；吞吐 = 完成片数 / makespan。")

    st.markdown("#### 甘特图")
    st.markdown(gantt.legend_html(), unsafe_allow_html=True)
    cols = st.columns(len(names))
    for col, name in zip(cols, names, strict=True):
        with col:
            r = results[name]
            st.plotly_chart(
                gantt.build_gantt(r.log, config, title=r.scheduler, height=320),
                width="stretch",
                key=f"gantt-{name}",
            )

    st.markdown("#### 事件序列（唯一数据源）")
    tab_names = [r.scheduler for r in results.values()]
    tabs = st.tabs(tab_names)
    for tab, name in zip(tabs, names, strict=True):
        with tab:
            df = _events_table(results[name])
            st.dataframe(df, width="stretch", height=360, hide_index=True)
            st.download_button(
                "下载事件 JSON",
                results[name].log.to_json(),
                file_name=f"events-{name}.json",
                mime="application/json",
                key=f"dl-{name}",
            )

    st.markdown("#### 决策追溯 —— 调度器每一步为什么这么定")
    tab2 = st.tabs([f"{r.scheduler} · 决策" for r in results.values()])
    for tab, name in zip(tab2, names, strict=True):
        with tab:
            r = results[name]
            rows = []
            for i, d in enumerate(r.decisions):
                snap = d["state"]
                rows.append(
                    {
                        "#": i + 1,
                        "t": d["t"],
                        "机械手在": snap["robot_position"],
                        "双臂持有": "/".join(w or "-" for w in snap["arms"]),
                        "腔内": ", ".join(f"{k.split(':')[1]}:{v[0] or '-'}" for k, v in snap["chambers"].items()),
                        "待料": len(snap["pending"]),
                        "动作": "; ".join(d["actions"]),
                        "理由": d["note"],
                    }
                )
            st.dataframe(pd.DataFrame(rows), width="stretch", height=360, hide_index=True)
