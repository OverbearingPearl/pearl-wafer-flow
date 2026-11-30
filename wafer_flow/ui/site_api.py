"""静态站点的仿真接口 —— 在浏览器里跑真实引擎，不经过任何服务器。

页面用 Pyodide 加载这个模块，传入一份配置，拿回播放器 HTML、指标、
甘特区间和决策表。这里刻意不 import streamlit 与 plotly：产物要能
在浏览器里运行，依赖只有标准库、pyyaml 和项目自身的 core/sim。

分工是固定的：Python 负责"算"（同一份事件序列投影出的动画与数字），
JavaScript 只负责"摆"（排版、颜色、交互），所以页面上的数字没有
第二套来源。
"""

from __future__ import annotations

import json
from typing import Any

from wafer_flow import __version__
from wafer_flow.core.metrics import Metrics, compare
from wafer_flow.core.model import ToolConfig
from wafer_flow.narrative import build_tour_script, stations_to_scene
from wafer_flow.schedulers import REGISTRY, get_scheduler
from wafer_flow.sim import SimulationEngine, SimulationResult
from wafer_flow.ui import presets
from wafer_flow.ui.components import animator

BADGES = {"naive": "策略 A · BASELINE", "optimized": "策略 B · CANDIDATE"}

# 播放器在 iframe 里是独立文档，字体栈必须自带；与 theme.FONT_LXGW 一致。
FONT_STACK = (
    '"LXGW WenKai",-apple-system,BlinkMacSystemFont,"SF Pro Display",'
    '"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif'
)

ROBOT_LABELS = {"swap": "换", "wait": "等", "idle": "空等"}
ROBOT_KINDS = ("robot_move", "pick", "place", "swap", "wait", "idle")


def _avg_util(m: Metrics) -> float:
    """腔体平均利用率；没有腔体时返回 0。"""
    if not m.chamber_utilization:
        return 0.0
    return sum(m.chamber_utilization.values()) / len(m.chamber_utilization)


def _panel(name: str, result: SimulationResult, config: ToolConfig) -> dict[str, Any]:
    """一侧面板：调度器的标签、四个指标与播放器 HTML。"""
    sched = get_scheduler(name)
    m = result.metrics
    player = animator.player_html(
        animator.machine_scene(config.chamber_ids, config.wafer_ids),
        result.log.to_list(),
        time_scale=0.55,
        font_stack=FONT_STACK,
    )
    return {
        "name": name,
        "label": sched.label,
        "summary": sched.summary,
        "badge": BADGES.get(name, name),
        "invariants": list(sched.invariants),
        "metrics": [
            [f"完成 {config.num_wafers} 片用时", f"{m.makespan:g}"],
            ["腔体平均利用率", f"{_avg_util(m):.0%}"],
            ["腔体空闲总计", f"{m.chamber_idle_total:g}"],
            ["swap 次数", str(m.swap_count)],
        ],
        "deadlock": result.deadlock,
        "error": result.error or "",
        "html": player,
    }


def _gantt(result: SimulationResult, config: ToolConfig) -> dict[str, Any]:
    """把事件日志折成甘特图需要的行与色块（腔体忙碌/空闲 + 机械手动作）。"""
    log = result.log
    horizon = log.end_time
    rows: list[dict[str, str]] = [
        {"id": cid, "label": f"腔{cid.split(':')[1]}"} for cid in config.chamber_ids
    ]
    rows.append({"id": "robot", "label": "机械手"})
    spans: list[dict[str, Any]] = []

    for cid in config.chamber_ids:
        busy: list[tuple[float, float]] = []
        start: float | None = None
        for e in log:
            if e.actor != cid:
                continue
            if e.kind == "process_start":
                start = e.t
            elif e.kind == "process_end" and start is not None:
                busy.append((start, e.t))
                start = None
        cursor = 0.0
        for s, e in busy:
            if s > cursor:
                spans.append({"row": cid, "start": cursor, "end": s, "kind": "idle", "label": ""})
            spans.append({"row": cid, "start": s, "end": e, "kind": "process", "label": ""})
            cursor = e
        if cursor < horizon:
            spans.append({"row": cid, "start": cursor, "end": horizon, "kind": "idle", "label": ""})

    for e in log:
        if e.kind not in ROBOT_KINDS:
            continue
        duration = float(e.detail.get("duration", 0.0))
        kind = "idle" if e.kind == "idle" else e.kind
        spans.append(
            {
                "row": "robot",
                "start": e.t - duration,
                "end": e.t,
                "kind": kind,
                "label": ROBOT_LABELS.get(e.kind, ""),
            }
        )

    done = [{"wafer": w, "t": t} for w, t in sorted(log.done_times().items(), key=lambda kv: kv[1])]
    return {
        "rows": rows,
        "spans": spans,
        "done": done,
        "horizon": horizon,
        "events": len(log),
    }


def _decisions(result: SimulationResult) -> list[dict[str, Any]]:
    """决策追溯表：每一步的动作、当时的状态与理由。"""
    rows: list[dict[str, Any]] = []
    for i, d in enumerate(result.decisions):
        snap = d["state"]
        rows.append(
            {
                "n": i + 1,
                "t": d["t"],
                "robot": snap["robot_position"],
                "arms": "/".join(w or "-" for w in snap["arms"]),
                "chambers": ", ".join(
                    f"{k.split(':')[1]}:{v[0] or '-'}" for k, v in snap["chambers"].items()
                ),
                "pending": len(snap["pending"]),
                "actions": "; ".join(d["actions"]),
                "note": d["note"],
            }
        )
    return rows


def _verdict(a: SimulationResult, b: SimulationResult) -> str:
    """第二层的结论段：参数合理与 swap 太慢时说的话不一样。"""
    if b.metrics.makespan < a.metrics.makespan:
        return (
            "外行看：右边（Optimized）的腔体几乎一直在亮（镀膜中），机械手很少闲着；"
            "左边（Naive）腔体经常空着，等机械手跑一个来回。\n\n"
            "内行看：Optimized 持新片提前到腔前守着，腔一完成立刻 swap（一手取一手放），"
            "腔体空闲从「一个来回」压缩到「一次 swap」。数据见第三层。"
        )
    return (
        "外行看：本组参数下 swap 比「取一片 + 放一片」还慢，"
        "右边的双臂交换没占到便宜，反而更慢。\n\n"
        "这不是 bug —— 真实设备也是在「工艺时间」和「交换时间」之间权衡，"
        "才会选单臂或双臂。把 swap 耗时调回 1.0 以下就能看到双臂的优势。"
    )


def _compare(a: SimulationResult, b: SimulationResult) -> dict[str, Any]:
    """第三层的三张对比卡：提速、吞吐、腔体空闲。"""
    c = compare(a.metrics, b.metrics)
    faster = c["speedup"] >= 1.0
    throughput_up = c["throughput_gain"] >= 0.0
    less_idle = c["idle_reduction"] >= 0.0
    return {
        "cards": [
            [
                "Optimized 提速" if faster else "Optimized 更慢",
                f"{c['speedup']:.2f}×",
                f"makespan {a.metrics.makespan:g} → {b.metrics.makespan:g}",
            ],
            [
                "吞吐提升" if throughput_up else "吞吐下降",
                f"{c['throughput_gain'] if throughput_up else -c['throughput_gain']:+.0%}",
                "完成片数 / makespan",
            ],
            [
                "腔体空闲减少" if less_idle else "腔体空闲增加",
                f"{c['idle_reduction'] if less_idle else -c['idle_reduction']:+.0%}",
                f"{a.metrics.chamber_idle_total:g} → {b.metrics.chamber_idle_total:g}",
            ],
        ],
        "faster": faster,
        "caveat": (
            ""
            if faster
            else "本组参数下 swap 比「取一片 + 放一片」还慢，双臂交换失去优势 —— "
            "工艺时间占主导或交换慢时，单臂同样合理。"
        ),
    }


def _table(results: dict[str, SimulationResult]) -> dict[str, Any]:
    """指标对比表：列名与行都在这里定好，页面只负责画。"""
    rows = []
    for r in results.values():
        m = r.metrics
        rows.append(
            [
                r.scheduler,
                f"{m.makespan:g}",
                f"{m.throughput:.3f}",
                f"{_avg_util(m):.1%}",
                f"{m.chamber_idle_total:g}",
                f"{m.robot_busy_ratio:.1%}",
                str(m.swap_count),
                "是" if r.deadlock else "否",
            ]
        )
    return {
        "columns": ["调度器", "完成用时", "吞吐", "腔体利用率", "腔体空闲", "机械手忙碌", "swap", "死锁"],
        "rows": rows,
    }


def _events(result: SimulationResult) -> list[dict[str, Any]]:
    """整条事件序列，原样给页面：表格和下载都读它，页面不再裁剪。

    这里不做裁剪是有代价的——载荷因此多出 25~50 KB——但换成页面自己截断，
    下载下来的 JSON 就成了残缺的一份，"可追溯"也就只剩前半句。
    """
    return result.log.to_list()


def run(config_json: str) -> str:
    """按给定配置跑全部调度器，返回静态页面需要的整份 JSON。"""
    cfg = ToolConfig.from_dict(json.loads(config_json or "{}"))
    results = {
        name: SimulationEngine(cfg, get_scheduler(name)).run() for name in REGISTRY
    }
    tour_scene = stations_to_scene()
    tour_scene["waferIds"] = ["W"]
    payload: dict[str, Any] = {
        "version": __version__,
        "config": cfg.to_dict(),
        "tour": {
            "html": animator.player_html(
                tour_scene,
                build_tour_script().to_list(),
                time_scale=1.0,
                font_stack=FONT_STACK,
            )
        },
        "panels": {name: _panel(name, r, cfg) for name, r in results.items()},
        "gantt": {name: _gantt(r, cfg) for name, r in results.items()},
        "decisions": {name: _decisions(r) for name, r in results.items()},
        "events": {name: _events(r) for name, r in results.items()},
        "table": _table(results),
        "presets": presets.PRESETS,
    }
    if "naive" in results and "optimized" in results:
        a, b = results["naive"], results["optimized"]
        payload["verdict"] = _verdict(a, b)
        payload["compare"] = _compare(a, b)
    return json.dumps(payload, ensure_ascii=False)
