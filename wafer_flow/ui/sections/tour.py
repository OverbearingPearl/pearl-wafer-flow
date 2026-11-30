"""第一层 · 芯片全流程导览（给外行的入口）。

明确标注"导览动画，非仿真"——光刻、刻蚀不做仿真，那是别人的设备。
导览的唯一目的：让不懂半导体的人 30 秒知道"镀膜机在哪、为什么重要"。
"""

from __future__ import annotations

import streamlit as st

from wafer_flow.narrative import build_tour_script, stations_to_scene
from wafer_flow.ui.components import animator


def render() -> None:
    st.subheader("① 一块芯片的诞生 —— 全流程导览")
    st.caption("导览动画（编排脚本，非仿真）。目的：30 秒知道「镀膜」在产线上的位置。")
    scene = stations_to_scene()
    scene["waferIds"] = ["W"]
    log = build_tour_script()
    animator.render(scene, log.to_list(), time_scale=1.0, height=400, key="fab-tour")

    st.markdown(
        """
**三件事看懂这条线：**

1. **前道是一个循环**：铺膜 → 光刻 → 刻蚀，重复几百轮，每一轮晶圆都要回到镀膜机。
2. **镀膜机是循环的起点**：它每慢一点，整条产线每一轮都慢一点。
3. **今天只钻进这一站**：下面第二层，看一片晶圆在拓荆这台多腔镀膜机里是怎么被调度的。
"""
    )
    if st.button("进入第二层 ↓", type="primary", key="go-layer2"):
        st.session_state["layer"] = 2
        st.rerun()
