"""三套预设工况 —— 静态页与 Streamlit 共用同一份定义。

两处界面各自写一遍预设，第一件会发生的事就是两边慢慢不一致：一个
还在 6 片、另一个已经改成 12 片，而两处都声称"换个参数看看结论会不会
翻转"。所以预设只写在这里：静态页从 payload 里取，侧栏直接 import。

`RANGES` 与两侧控件的取值范围、步长一一对应，测试用它校预设值——预设
值一旦落在控件范围外，点一下按钮就是一个异常，而界面本身不会提前报错。
"""

from __future__ import annotations

from typing import Any

RANGES: dict[str, tuple[float, float, float]] = {
    "num_chambers": (1, 5, 1),
    "num_wafers": (2, 12, 1),
    "process_time": (2.0, 20.0, 0.5),
    "move_time": (0.1, 5.0, 0.1),
    "pick_time": (0.1, 2.0, 0.1),
    "place_time": (0.1, 2.0, 0.1),
    "swap_time": (0.1, 6.0, 0.1),
}

PRESETS: list[dict[str, Any]] = [
    {
        "id": "default",
        "label": "默认参数",
        "note": "swap 1.0 与「取 + 放」持平，Optimized 42 → 29",
        "config": {
            "num_chambers": 2,
            "num_wafers": 6,
            "process_time": 6.0,
            "move_time": 1.0,
            "pick_time": 0.5,
            "place_time": 0.5,
            "swap_time": 1.0,
        },
    },
    {
        "id": "slow-swap",
        "label": "swap 太慢（看权衡）",
        "note": "swap 6.0 远贵于「取 + 放」1.4，Optimized 反被拖慢：45.6 → 51.3",
        "config": {
            "num_chambers": 2,
            "num_wafers": 6,
            "process_time": 6.0,
            "move_time": 1.0,
            "pick_time": 0.5,
            "place_time": 0.9,
            "swap_time": 6.0,
        },
    },
    {
        "id": "wide",
        "label": "3 腔 12 片",
        "note": "三腔十二片，腔成了瓶颈，Optimized 84 → 57",
        "config": {
            "num_chambers": 3,
            "num_wafers": 12,
            "process_time": 10.0,
            "move_time": 1.0,
            "pick_time": 0.5,
            "place_time": 0.5,
            "swap_time": 1.0,
        },
    },
]
