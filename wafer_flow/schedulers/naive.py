"""Naive 调度器 —— 反应式贪心，"只看眼前"。

它并不傻，是工程里最常见的"事件驱动"写法：
- 哪个腔完成了就去取，取完送出入口
- 有空腔、有原料就去上料
- 都不满足就等最早完成的那个腔

它的问题不是逻辑错，而是**短视**：
- 不提前拿新片到腔前守着，腔完成后要等机械手跑一个来回
- 从不用双臂交换（swap），取和放永远是两个动作
- 两个腔同时"需要伺候"时只能先管一个，另一个干等

这个基线的存在，是为了让 Optimized 的每一个改进都有对照。
"""

from __future__ import annotations

from wafer_flow.core.model import LOAD_LOCK
from wafer_flow.schedulers.base import Action, Scheduler, ToolState, move, pick, place, wait_until


class NaiveScheduler(Scheduler):
    """反应式贪心调度器：只在腔完成或空闲后才动作。"""

    name = "naive"
    label = "Naive · 反应式贪心"
    summary = "腔完成了才去伺候；取、送、再取料、再上料，机械手来回跑，腔体长时间空等。"
    invariants = (
        "事件驱动：只在「腔完成」或「腔空闲」发生后才动作",
        "单臂思维：取和放是两个独立动作，不用双臂交换",
        "无前瞻：不会提前持片到腔前等待",
    )

    def decide(self, state: ToolState) -> list[Action]:
        """按「送完成片 → 取完成片 → 填空腔 → 等忙腔」的顺序返回下一批动作。"""
        robot = state.robot

        # 1. 手里有镀好的片 → 先送去出入口
        arm_done = state.arm_holding_processed()
        if arm_done is not None:
            acts: list[Action] = []
            if robot.position != LOAD_LOCK:
                acts.append(move(LOAD_LOCK, note="先把镀好的片送出去"))
            acts.append(place(arm_done, LOAD_LOCK, note="送出完成片"))
            return acts

        # 2. 有腔完成 → 去取（一次只伺候一个腔）
        done = state.done_chambers
        if done:
            # 先完成先伺候
            cid = min(done, key=lambda c: state.chambers[c].busy_until)
            arm = robot.empty_arm()
            assert arm is not None
            acts = []
            if robot.position != cid:
                acts.append(move(cid, note=f"{cid} 完成了，赶过去取"))
            acts.append(pick(arm, cid, note="取出完成片（单臂，取完还得送出去再回来）"))
            return acts

        # 3. 有空腔且有原料 → 上料
        empty = state.empty_chambers
        if empty and state.pending:
            cid = empty[0]
            arm = robot.empty_arm()
            assert arm is not None
            acts = []
            if robot.position != LOAD_LOCK:
                acts.append(move(LOAD_LOCK, note="回去取新片"))
            acts.append(pick(arm, LOAD_LOCK, note="取一片新料"))
            if cid != LOAD_LOCK:
                acts.append(move(cid, note=f"送到{cid}"))
            acts.append(place(arm, cid, note=f"放入{cid}"))
            return acts

        # 4. 没事可做 → 等最早完成的腔（干等，不提前到位）
        cid = state.earliest_busy()
        if cid is None:
            return []  # 无料、无忙腔、无完成片 → 真的死锁，交给引擎报错
        return [wait_until(cid, note="没有前瞻，只能等腔完成了再说")]
