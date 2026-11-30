"""Optimized 调度器 —— 预排程 + 双臂交换（swap）+ 错峰。

与 Naive 硬件完全相同（同双臂、同腔数、同工艺时长），只换决策逻辑：

核心三招：
1. **提前持片到位**：拿着新片提前到"即将完成"的腔前守着（wait_until），
   腔一完成立刻动作，而不是完成后才出发。
2. **双臂交换（swap）**：一手取旧片、一手放新片，一个原子动作。
   腔体空闲时间从"机械手跑一个来回"压缩到"一次 swap"。
3. **顺手取料**：送完成片到出入口时，顺手取一片新料，省一趟空跑。

死锁避免不变量（这是面试要讲清的重点）：
- 一臂留空：去腔做 swap 前只持 1 片原料，另一臂保持空 —— 保证 swap 永远有臂可用
- 不满手去腔：永远不"双手全满"再去腔 —— 杜绝"两臂都有片、腔也满、无处可放"的死锁
- 错峰上料：两个腔初始上料天然错开（move+pick+place 的时间差），
            避免两腔同时完成、机械手顾此失彼

为什么可以"预排程"：工艺时长固定且已知，腔的完成时刻 = 开始时刻 + process_time，
调度器据此提前到位。真实设备工艺时长有抖动，需要用"预估 + 到位后等待"——
这里 wait_until 就是到位后的兜底。
"""

from __future__ import annotations

from wafer_flow.core.model import LOAD_LOCK
from wafer_flow.schedulers.base import (
    Action,
    Scheduler,
    ToolState,
    move,
    pick,
    place,
    swap,
    wait_until,
)


class OptimizedScheduler(Scheduler):
    """预排程调度器：提前持片 + 双臂交换 + 错峰上料。"""

    name = "optimized"
    label = "Optimized · 预排程 + 双臂交换"
    summary = "提前持新片到腔前守着，腔一完成就 swap（一手取一手放），腔体几乎不停机。"
    invariants = (
        "一臂留空 · swap 前只持 1 片原料，另一臂空",
        "不满手去腔 · 永不带两片去腔",
        "错峰上料 · 两腔错开上料，不同时完成",
    )

    def decide(self, state: ToolState) -> list[Action]:
        """按「送片顺手取料 → swap 或上料」的顺序返回下一批动作。"""
        robot = state.robot

        # ---- A. 手里有镀好的片 → 送出入口，顺手取新料（省一趟空跑）----
        arm_done = state.arm_holding_processed()
        if arm_done is not None:
            acts: list[Action] = []
            if robot.position != LOAD_LOCK:
                acts.append(move(LOAD_LOCK, note="送完成片到出入口"))
            acts.append(place(arm_done, LOAD_LOCK, note="送出完成片"))
            if state.pending:
                acts.append(pick(arm_done, LOAD_LOCK, note="顺手取一片新料，省一趟空跑"))
            return acts

        # ---- B. 手里有原料 → 去腔（swap 或 place）----
        arm_raw = state.arm_holding_raw()
        if arm_raw is not None:
            # 一臂留空、不满手去腔：另一臂必须为空
            other = 1 - arm_raw
            if robot.arms[other] is not None:
                # 理论上不会到这里（A 分支已清空 processed 臂）；防御性回退
                acts = []
                if robot.position != LOAD_LOCK:
                    acts.append(move(LOAD_LOCK, note="回退：先腾空一臂"))
                acts.append(place(other, LOAD_LOCK, note="回退：放下一片"))
                return acts

            # 目标优先级：完成待取的腔（最紧急）> 空腔 > 最早完成的忙腔
            done = state.done_chambers
            if done:
                cid = min(done, key=lambda c: state.chambers[c].busy_until)
                acts = []
                if robot.position != cid:
                    acts.append(move(cid, note=f"{cid} 已完成，持新片赶去 swap"))
                acts.append(swap(arm_raw, cid, note="swap：一手取旧片一手放新片，腔不停机"))
                return acts

            empty = state.empty_chambers
            if empty:
                cid = empty[0]
                acts = []
                if robot.position != cid:
                    acts.append(move(cid, note=f"填空腔 {cid}"))
                acts.append(place(arm_raw, cid, note="空腔直接放，无需 swap"))
                return acts

            cid = state.earliest_busy()
            if cid is None:
                return []
            acts = []
            if robot.position != cid:
                acts.append(move(cid, note=f"提前到 {cid} 前守着（它最早完成）"))
            acts.append(wait_until(cid, note="持新片原地等待，腔一完成立刻 swap"))
            acts.append(swap(arm_raw, cid, note="swap：一手取旧片一手放新片，腔不停机"))
            return acts

        # ---- C. 空手 ----
        if state.pending:
            acts = []
            if robot.position != LOAD_LOCK:
                acts.append(move(LOAD_LOCK, note="去出入口取料"))
            acts.append(pick(0, LOAD_LOCK, note="取新料（只用一臂，另一臂留给 swap）"))
            return acts

        done = state.done_chambers
        if done:
            cid = min(done, key=lambda c: state.chambers[c].busy_until)
            acts = []
            if robot.position != cid:
                acts.append(move(cid, note=f"{cid} 完成，去取最后几片"))
            acts.append(pick(0, cid, note="取出完成片"))
            return acts

        cid = state.earliest_busy()
        if cid is None:
            return []
        acts = []
        if robot.position != cid:
            acts.append(move(cid, note=f"没有新料了，到 {cid} 前等它完成"))
        acts.append(wait_until(cid, note="等最后几片完成"))
        return acts
