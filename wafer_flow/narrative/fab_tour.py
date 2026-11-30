"""芯片全流程导览脚本 —— 第一层叙事（导览动画，非仿真）。

重要边界：这一层是 **scripted**（编排好的导览），不是仿真。
目的只有一个：让不懂半导体的人在 30 秒内知道
  ① 芯片是怎么从沙子变成芯片的；
  ② "镀膜"（拓荆的设备）在这条线上的位置；
  ③ 为什么镀膜机的效率重要 —— 因为它要经过几百轮。

仿真（第二层）只钻进"薄膜沉积"这一站。光刻、刻蚀不做仿真，
那是别人的设备、别人的岗位。

复用 core.events.Event，让导览动画与仿真动画共用同一个播放器。
"""

from __future__ import annotations

from dataclasses import dataclass

from wafer_flow.core.events import Event, EventLog


@dataclass(frozen=True)
class Station:
    """导览路线上的一个工艺站点。"""

    id: str
    label: str
    sublabel: str
    role: str  # 'front' 前道 | 'back' 后道 | 'start' 起点
    focus: bool = False  # 是否是 WaferFlow 要钻进去的那一站


STATIONS: tuple[Station, ...] = (
    Station("prep", "硅片制备", "沙子 → 拉晶 → 切片抛光", "start"),
    Station("dep", "薄膜沉积", "拓荆科技 · PECVD / ALD", "front", focus=True),
    Station("litho", "光刻", "ASML · 上海微电子", "front"),
    Station("etch", "刻蚀", "泛林 · 中微", "front"),
    Station("package", "封测", "切割 · 封装 · 测试", "back"),
)

FOCUS_STATION = "dep"


def _ev(
    t: float,
    kind: str,
    caption: str,
    *,
    src: str | None = None,
    dst: str | None = None,
    **detail: float | str,
) -> Event:
    """导览事件：src/dst 走顶层字段（与仿真事件、动画播放器一致），其余进 detail。"""
    return Event(
        t=t,
        kind=kind,
        actor="tour",
        src=src,
        dst=dst,
        caption=caption,
        detail=detail,
        seq=int(t * 1000),
    )


def build_tour_script() -> EventLog:
    """生成导览事件序列。时间单位 = 秒（动画播放用）。"""
    log = EventLog()
    D = 2.0  # 晶圆在工位间移动的默认时长

    # ---- 开场 ----
    log.append(_ev(0.0, "narrate", "一块芯片的诞生：从沙子到芯片。30 秒看懂整条产线。"))
    log.append(
        _ev(1.0, "appear", "石英砂提纯、拉成单晶、切成不到 1 毫米的薄片 —— 这就是晶圆", at="prep")
    )

    # ---- 第一轮前道循环 ----
    log.append(
        _ev(
            4.0,
            "wafer_move",
            "晶圆来到镀膜机 —— 在表面铺一层极薄的膜。这是拓荆科技的设备",
            src="prep",
            dst="dep",
            duration=D,
        )
    )
    log.append(_ev(5.5, "highlight", "铺膜（薄膜沉积）", target="dep"))
    log.append(
        _ev(7.0, "wafer_move", "光刻机把电路图形「画」到胶层上", src="dep", dst="litho", duration=D)
    )
    log.append(_ev(8.5, "highlight", "画图（光刻）", target="litho"))
    log.append(
        _ev(10.0, "wafer_move", "刻蚀机把不要的部分挖掉 —— 一层电路就出来了", src="litho", dst="etch", duration=D)
    )
    log.append(_ev(11.5, "highlight", "挖掉（刻蚀）", target="etch"))
    log.append(_ev(13.0, "narrate", "然后呢？再铺一层膜、再画、再刻 —— 这个循环要重复几百次"))

    # ---- 第二轮（快进，表现循环）----
    log.append(_ev(14.0, "wafer_move", "第 2 轮：回到镀膜", src="etch", dst="dep", duration=1.2))
    log.append(_ev(15.4, "wafer_move", "再光刻", src="dep", dst="litho", duration=1.0))
    log.append(_ev(16.6, "wafer_move", "再刻蚀", src="litho", dst="etch", duration=1.0))
    log.append(
        _ev(
            17.8,
            "narrate",
            "× 几百轮。每一轮都要经过镀膜机 —— 镀膜机的效率，直接决定整条产线的产出",
        )
    )

    # ---- 后道 ----
    log.append(
        _ev(20.0, "wafer_move", "几百层叠好之后，送去切割、封装、测试", src="etch", dst="package", duration=2.2)
    )
    log.append(_ev(21.5, "highlight", "封测（后道）", target="package"))
    log.append(_ev(23.5, "narrate", "这就是芯片的诞生。"))

    # ---- 镜头回到镀膜 ----
    log.append(_ev(25.5, "dim_others", "整条产线上，今天我们只钻进这一站 ——", keep=FOCUS_STATION))
    log.append(
        _ev(27.5, "focus", "拓荆的镀膜机。看看一片晶圆在里面是怎么被调度的", target=FOCUS_STATION)
    )
    log.append(_ev(30.5, "narrate", "进入第二层 ↓ 一台多腔镀膜机的内部"))

    log.sort()
    return log


def stations_to_scene() -> dict:
    """导览场景的节点布局（供 SVG 播放器使用）。"""
    return {
        "kind": "fab_tour",
        "nodes": [
            {
                "id": s.id,
                "label": s.label,
                "sublabel": s.sublabel,
                "role": s.role,
                "focus": s.focus,
            }
            for s in STATIONS
        ],
        "focus": FOCUS_STATION,
    }
