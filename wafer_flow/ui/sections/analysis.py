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


def render(config, results: dict[str, SimulationResult], *, font_stack: str | None = None) -> None:
    """渲染指标对比、甘特图、事件表与决策追溯。"""
    st.subheader("③ 调度分析 —— 数字从哪里来")
    st.caption(
        "本层与第二层动画共用同一份事件序列：指标、甘特图、事件表都从它推导。"
        "第一层导览是编排脚本，不参与仿真。"
    )

    names = list(results)
    if "naive" in results and "optimized" in results:
        a, b = results["naive"], results["optimized"]
        cmp_ = compare(a.metrics, b.metrics)
        faster = cmp_["speedup"] >= 1.0
        throughput_up = cmp_["throughput_gain"] >= 0.0
        less_idle = cmp_["idle_reduction"] >= 0.0
        c1, c2, c3 = st.columns(3)
        c1.metric(
            "Optimized 提速" if faster else "Optimized 更慢",
            f"{cmp_['speedup']:.2f}×",
            f"makespan {a.metrics.makespan:g} → {b.metrics.makespan:g}",
        )
        c2.metric(
            "吞吐提升" if throughput_up else "吞吐下降",
            f"{cmp_['throughput_gain'] if throughput_up else -cmp_['throughput_gain']:+.0%}",
        )
        c3.metric(
            "腔体空闲减少" if less_idle else "腔体空闲增加",
            f"{cmp_['idle_reduction'] if less_idle else -cmp_['idle_reduction']:+.0%}",
            f"{a.metrics.chamber_idle_total:g} → {b.metrics.chamber_idle_total:g}",
        )
        if not faster:
            st.caption(
                "本组参数下 swap 比「取一片 + 放一片」还慢，双臂交换失去优势 —— "
                "这与真实设备的单臂/双臂权衡一致：工艺时间占主导或交换慢时，单臂同样合理。"
            )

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
                gantt.build_gantt(r.log, config, title=r.scheduler, height=320, font_family=font_stack),
                width="stretch",
                key=f"gantt-{name}",
            )

    st.markdown("#### 事件序列（唯一数据源）")
    tab_names = [r.scheduler for r in results.values()]
    tabs = st.tabs(tab_names)
    for tab, name in zip(tabs, names, strict=True):
        with tab:
            r = results[name]
            df = _events_table(r)
            st.caption(f"共 {len(r.log)} 条事件，下表显示前 {len(df)} 条；下载 JSON 可查看全量。")
            st.dataframe(df, width="stretch", height=360, hide_index=True)
            st.download_button(
                "下载事件 JSON",
                r.log.to_json(),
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
