"""甘特图 —— 把事件序列画成"横轴时间、纵轴资源"的色块图。

每个色块都对应 EventLog 里的一个动作/工艺区间，
与动画是同一份数据的另一种投影。
"""

from __future__ import annotations

import plotly.graph_objects as go

from wafer_flow.core.events import EventLog
from wafer_flow.core.model import LOAD_LOCK, ToolConfig

COL = {
    "process": "#BA7517",
    "idle": "#E9E7DF",
    "robot_move": "#85B7EB",
    "pick": "#5DCAA5",
    "place": "#5DCAA5",
    "swap": "#0F6E56",
    "wait": "#FAC775",
    "idle_robot": "#F09595",
}


def _rect_path(segments: list[tuple[float, float, str]]) -> tuple[list, list, list]:
    """把若干 (start, end, text) 区间拼成一条带 None 分隔的多边形路径。"""
    xs: list = []
    ys: list = []
    texts: list = []
    for s, e, label in segments:
        xs += [s, e, e, s, s, None]
        ys += [-0.38, -0.38, 0.38, 0.38, -0.38, None]
        texts += [label, "", "", "", "", ""]
    return xs, ys, texts


def build_gantt(
    log: EventLog,
    config: ToolConfig,
    title: str = "",
    height: int = 360,
    font_family: str | None = None,
) -> go.Figure:
    """把事件日志画成腔体与机械手的甘特图。"""
    log.sort()
    makespan = log.end_time
    rows: list[tuple[str, str]] = []  # (row_id, label)
    for cid in config.chamber_ids:
        rows.append((cid, f"腔{cid.split(':')[1]}"))
    rows.append(("robot", "机械手"))

    fig = go.Figure()
    ypos = {rid: i for i, (rid, _) in enumerate(rows)}

    # 腔体：忙碌区间 + 空闲区间
    for cid in config.chamber_ids:
        busy: list[tuple[float, float, str]] = []
        start: float | None = None
        for e in log:
            if e.actor != cid:
                continue
            if e.kind == "process_start":
                start = e.t
            elif e.kind == "process_end" and start is not None:
                busy.append((start, e.t, e.wafer or ""))
                start = None
        # 空闲 = 补集
        idle: list[tuple[float, float, str]] = []
        cursor = 0.0
        for s, e, _ in busy:
            if s > cursor:
                idle.append((cursor, s, ""))
            cursor = e
        if cursor < makespan:
            idle.append((cursor, makespan, ""))

        y = ypos[cid]
        xs, ys, tx = _rect_path(idle)
        fig.add_trace(
            go.Scatter(
                x=xs, y=[y + v if v is not None else None for v in ys], fill="toself", mode="lines",
                line=dict(width=0, color=COL["idle"]), fillcolor=COL["idle"], hoverinfo="skip",
                showlegend=False, name=f"{cid} 空闲",
            )
        )
        xs, ys, tx = _rect_path(busy)
        fig.add_trace(
            go.Scatter(
                x=xs, y=[y + v if v is not None else None for v in ys], fill="toself", mode="lines+text",
                line=dict(width=0, color=COL["process"]), fillcolor=COL["process"], text=tx,
                textposition="middle center", textfont=dict(color="white", size=10),
                hovertemplate="%{text}<extra>" + cid + " 镀膜</extra>", showlegend=False, name=f"{cid} 镀膜",
            )
        )

    # 机械手：每个动作一个区间，颜色按类型；文字只在 swap 上显示，避免拥挤
    y = ypos["robot"]
    by_kind: dict[str, list[tuple[float, float, str]]] = {}
    for e in log:
        if e.kind not in ("robot_move", "pick", "place", "swap", "wait", "idle"):
            continue
        d = float(e.detail.get("duration", 0.0))
        key = "idle_robot" if e.kind == "idle" else e.kind
        label = {"swap": "换", "wait": "等", "idle": "空等"}.get(e.kind, "")
        by_kind.setdefault(key, []).append((e.t - d, e.t, label))
    for key, segs in by_kind.items():
        xs, ys, tx = _rect_path(segs)
        fig.add_trace(
            go.Scatter(
                x=xs, y=[y + v if v is not None else None for v in ys], fill="toself", mode="lines+text",
                line=dict(width=0, color=COL[key]), fillcolor=COL[key], text=tx,
                textposition="middle center", textfont=dict(color="white" if key in ("swap", "pick", "place", "wait", "idle_robot") else "#2C2C2A", size=9),
                hovertemplate="%{text}<extra>机械手</extra>", showlegend=False, name=key,
            )
        )

    # 完成时刻竖线
    for w, t in log.done_times().items():
        fig.add_vline(x=t, line=dict(color="#3B6D11", width=1, dash="dot"), opacity=0.5)
        fig.add_annotation(x=t, y=1.0, yref="paper", text=w, showarrow=False, font=dict(size=9, color="#3B6D11"), yshift=8)

    fig.update_layout(
        title=title,
        height=height,
        margin=dict(l=60, r=20, t=40, b=40),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family=font_family or "Arial", size=11, color="#2C2C2A"),
        title_font=dict(family=font_family or "Arial"),  # Plotly 标题有独立字体，不继承 layout.font
        xaxis=dict(title="仿真时间", showgrid=True, gridcolor="#E9E7DF", zeroline=False, range=[0, makespan * 1.02]),
        yaxis=dict(showgrid=False, zeroline=False),
        bargap=0,
        showlegend=False,
    )
    # 腔 1 在上、机械手在下，符合「先看腔体再看搬运」的阅读顺序
    fig.update_yaxes(tickvals=[ypos[r] for r, _ in rows], ticktext=[lbl for _, lbl in rows], autorange="reversed")
    return fig


def legend_html() -> str:
    """返回甘特图图例的 HTML 片段。"""
    items = [
        ("镀膜（腔体忙碌）", COL["process"]),
        ("腔体空闲（浪费）", COL["idle"]),
        ("机械手移动", COL["robot_move"]),
        ("取 / 放", COL["pick"]),
        ("swap（一手取一手放）", COL["swap"]),
        ("等待（持片前瞻 / 空手干等）", COL["wait"]),
        ("空等（浪费）", COL["idle_robot"]),
    ]
    chips = "".join(
        f'<span style="display:inline-flex;align-items:center;margin:0 12px 6px 0;font-size:12px">'
        f'<span style="display:inline-block;width:14px;height:14px;border-radius:3px;background:{c};margin-right:5px;border:1px solid rgba(0,0,0,.08)"></span>{t}</span>'
        for t, c in items
    )
    return f'<div style="margin:4px 0 8px">{chips}</div>'


__all__ = ["LOAD_LOCK", "build_gantt", "legend_html"]
