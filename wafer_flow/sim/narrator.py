"""旁白生成器 —— 把技术动作翻译成外行能懂的大白话。

每条事件同时携带 caption（外行）与 detail（面试官），
是"双层叙事"的落点：动画上显示 caption，事件表里显示 detail。
"""

from __future__ import annotations

from wafer_flow.core.model import LOAD_LOCK


def loc_name(loc: str | None) -> str:
    """把位置 id 翻译成中文别名。"""
    if loc is None:
        return "?"
    if loc == LOAD_LOCK:
        return "晶圆出入口"
    if loc.startswith("chamber:"):
        return f"腔{loc.split(':', 1)[1]}"
    return loc


def arm_name(arm: int | None) -> str:
    """把臂编号翻译成 A 臂 / B 臂。"""
    return "A 臂" if arm == 0 else "B 臂"


class Narrator:
    """中文旁白。可子类化为英文版。"""

    lang = "zh"

    def pick(self, wafer: str, loc: str, processed: bool) -> str:
        """取片旁白，区分原料与已镀膜。"""
        where = loc_name(loc)
        if loc == LOAD_LOCK:
            return f"从{where}取出晶圆 {wafer}（还没镀膜）"
        return f"从{where}取出镀好的晶圆 {wafer}"

    def place(self, wafer: str, loc: str) -> str:
        """放片旁白，区分送入腔体与送出设备。"""
        if loc == LOAD_LOCK:
            return f"晶圆 {wafer} 送出{loc_name(loc)} —— 这一片完成了"
        return f"晶圆 {wafer} 放入{loc_name(loc)}，开始镀膜"

    def swap(self, wafer_out: str, wafer_in: str, loc: str) -> str:
        """双臂交换旁白，强调腔体不停机。"""
        return (
            f"{loc_name(loc)}不停机：一手取出镀好的 {wafer_out}，"
            f"一手放入新的 {wafer_in}"
        )

    def robot_move(self, src: str, dst: str) -> str:
        """机械手移动旁白。"""
        return f"机械手从{loc_name(src)}移到{loc_name(dst)}"

    def process_start(self, wafer: str, loc: str, duration: float) -> str:
        """工艺开始旁白，带工艺时长。"""
        return f"{loc_name(loc)}开始给晶圆 {wafer} 镀膜（需 {duration:g} 时间）"

    def process_end(self, wafer: str, loc: str) -> str:
        """工艺完成旁白，提示等机械手取片。"""
        return f"{loc_name(loc)}完成了晶圆 {wafer}，等机械手来取"

    def wait(self, loc: str, duration: float, holding_raw: bool = False) -> str:
        """等待文案按真实行为区分：手里拿着新片等 = 前瞻；空手等 = 被动干等。"""
        if holding_raw:
            return (
                f"机械手提前拿着新片守在{loc_name(loc)}前，里面的片子一完成就交换（{duration:g}）"
            )
        return f"机械手空手守在{loc_name(loc)}前等它完成（{duration:g}）—— 这段时间什么都做不了"

    def idle(self, duration: float) -> str:
        """机械手空等旁白，点明这是浪费。"""
        return f"机械手干等 {duration:g} —— 这段时间没有伺候任何腔，就是浪费"

    def done(self, wafer: str, index: int, total: int) -> str:
        """晶圆完成旁白，带完成序号。"""
        return f"晶圆 {wafer} 完成（第 {index}/{total} 片）"


class EnglishNarrator(Narrator):
    """英文旁白（备用，面向英文面试）。"""

    lang = "en"

    def pick(self, wafer: str, loc: str, processed: bool) -> str:
        """英文取片旁白。"""
        if loc == LOAD_LOCK:
            return f"Pick raw wafer {wafer} from load lock"
        return f"Pick processed wafer {wafer} from {loc}"

    def place(self, wafer: str, loc: str) -> str:
        """英文放片旁白。"""
        if loc == LOAD_LOCK:
            return f"Wafer {wafer} returned to load lock - done"
        return f"Place wafer {wafer} into {loc}, processing starts"

    def swap(self, wafer_out: str, wafer_in: str, loc: str) -> str:
        """英文双臂交换旁白。"""
        return f"Swap at {loc}: out {wafer_out}, in {wafer_in} - no chamber idle"

    def robot_move(self, src: str, dst: str) -> str:
        """英文机械手移动旁白。"""
        return f"Robot moves {src} -> {dst}"

    def process_start(self, wafer: str, loc: str, duration: float) -> str:
        """英文工艺开始旁白。"""
        return f"{loc} starts processing {wafer} ({duration:g})"

    def process_end(self, wafer: str, loc: str) -> str:
        """英文工艺完成旁白。"""
        return f"{loc} finished {wafer}, waiting for robot"

    def wait(self, loc: str, duration: float, holding_raw: bool = False) -> str:
        """英文等待旁白，区分持片前瞻与空手干等。"""
        if holding_raw:
            return f"Robot waits at {loc} holding the next wafer ({duration:g})"
        return f"Robot waits at {loc} empty-handed ({duration:g})"

    def idle(self, duration: float) -> str:
        """英文空等旁白。"""
        return f"Robot idle for {duration:g} - pure waste"

    def done(self, wafer: str, index: int, total: int) -> str:
        """英文晶圆完成旁白。"""
        return f"Wafer {wafer} done ({index}/{total})"
