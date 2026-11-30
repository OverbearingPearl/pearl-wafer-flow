# WaferFlow 架构说明

## 1. 一句话

**一个离散事件仿真引擎 + 两个可插拔调度策略 + 三层共享同一份事件序列的叙事界面。**

## 2. 分层与依赖方向

```
ui/  ──▶  narrative/          导览脚本（编排事件，非仿真）
     ──▶  sim/  ──▶  schedulers/  ──▶  core/
                   ──▶  core/
```

- `core/` 不依赖任何上层，不依赖 Streamlit。将来可用 C++ 重写，接口不变。
- `schedulers/` 只依赖 `core/`，是纯决策逻辑，不知道 UI 存在。
- `sim/` 是执行者：把调度器的 `Action` 变成带时间戳的 `Event`。
- `ui/` 只消费 `Event`，不碰仿真内部状态。

## 3. 核心抽象

### 3.1 Action —— 调度器的指令

```python
Action("move",        location="chamber:1")      # 机械手移到某位置
Action("pick",        arm=0, location="loadlock") # 用某臂从某位置取片
Action("place",       arm=0, location="chamber:1")# 用某臂放片到某位置
Action("swap",        arm=0, location="chamber:1")# 在腔前：另一臂取旧片，本臂放新片
Action("wait_until",  location="chamber:1")       # 原地等腔处理完成
```

每个 Action 可带 `note`：调度器的决策理由，最终进入事件的 `detail.decision`，
在分析层"决策追溯"表里逐行可见。

### 3.2 Event —— 唯一数据源

```python
Event(t=9.0, kind="swap", actor="robot", arm=0, wafer="C", src="chamber:1", dst="chamber:1",
      caption="腔1不停机：一手取出镀好的 A，一手放入新的 C",     # 外行看
      detail={"duration": 1.0, "wafer_out": "A", "wafer_in": "C",
              "arms": ["A", None], "decision": "swap：一手取旧片一手放新片"})  # 面试官看
```

**事件时间戳 = 动作完成时刻**，与引擎推进时间的方式一致。
动画播放器的插值区间因此是 `[t - duration, t]`。

### 3.3 ToolState —— 调度器可见的状态快照

只读视图：`t`、各腔 `(wafer, busy_until)`、机械手位置与双臂持有、待料队列、已完成集合。
提供 `done_chambers / empty_chambers / earliest_busy / arm_holding_raw` 等查询，
让调度器代码读起来像在描述策略本身。

## 4. 仿真循环

```
while not all_done:
    actions = scheduler.decide(state)        # 决策
    if not actions: raise DeadlockError      # 空动作 = 死锁
    for a in actions:
        validate(a)                          # 前置条件：位置、臂空/持片、腔状态、工艺是否完成
        advance_time(a)                      # 推进 t
        emit_events(a)                       # 产生 Event（含旁白 + 细节）
```

校验失败 → `DeadlockError`，携带当前状态快照。
这样"死锁避免"不是口号，而是测试能捕获的不变量：

| 测试 | 故意违反 | 期望 |
|---|---|---|
| `test_no_action_is_deadlock` | 调度器永不动 | 报"无动作" |
| `test_pick_from_empty_chamber_is_rejected` | 从空腔取片 | 报"前置条件不满足" |
| `test_raw_wafer_cannot_exit` | 未处理就送出 | 报"未完成工艺" |
| `test_swap_with_both_arms_loaded_is_rejected` | 双臂持片再 swap（违反「一臂留空」） | 报"一臂空" |

## 5. 两种策略的决策树

### Naive（反应式贪心）

```
1. 臂上有镀好的片  → 送去出入口
2. 有腔完成        → 去取（一次只伺候一个）
3. 有空腔 + 有料   → 回出入口取料 → 送去空腔
4. 否则            → 空手等最早完成的腔
```

它不是"傻"，是工程里最常见的事件驱动写法。问题在于短视：
第 2 步取完片，腔就空着，要等第 1 步送完、第 3 步取料回来才重新开始。

### Optimized（预排程 + swap）

```
A. 臂上有镀好的片 → 送出入口；顺手取一片新料（省一趟空跑）
B. 臂上有原料     → 目标：完成待取的腔(swap) > 空腔(place) > 最早完成的忙腔(到位等待 + swap)
C. 空手           → 有料就去取；否则去取完成片；否则到腔前等
```

为什么可以"预排程"：工艺时长固定且已知，腔的完成时刻 = 开始 + process_time。
真实设备工艺时长有抖动，需要"预估 + 到位后等待"兜底 —— `wait_until` 就是这个兜底。

## 6. 动画播放器：状态重建

不在事件之间维护增量状态，而是**任意时刻 t 都从初始状态按序重放全部事件并插值**。
事件数 < 200，每帧重建开销可忽略。收益：

- 暂停、拖动进度条、变速全部天然支持，不需要额外状态机
- 同一份 JS 播放两种场景（导览 / 机器），只是 `scene.kind` 不同
- 动画是算法结果的"投影"：晶圆位置、机械手角度全部由事件驱动，没有任何硬编码动作

## 7. 指标从事件推导

`compute_metrics(log, config)` 不读调度器内部状态，只读 `EventLog`：
腔体忙碌时间由 `process_start/process_end` 配对得出，机械手动作时间由 `duration` 累加。
因此同一份日志重算结果恒等（`test_metrics_are_derived_only_from_log`）。

## 8. 导览层的边界

`narrative/fab_tour.py` 是 **scripted**，不是仿真。光刻、刻蚀不做仿真 —— 那是别人的设备。
它的唯一职责是让外行在 30 秒内知道：镀膜在产线哪个位置、为什么要经过几百轮、
然后镜头推进到这一站。仿真只钻进"薄膜沉积"。

## 9. 已知简化

- 单步工艺：每片只在一个腔处理一次，没有多步配方（如 PECVD → 冷却 → 检测）
- 腔容量 1，没有批量腔
- 没有真空、温度、压力等物理量，没有腔体切换配方的时间
- 工艺时长无抖动
- 固定双臂机械手：未建模单臂设备，因此"单臂 vs 双臂"的选型权衡只能由参数（swap 耗时）间接体现
- 时间单位为抽象值；`wph` 按 1 单位 = 1 分钟换算，是假设而非真实节拍

这些简化都是为了让"调度"成为唯一变量。每一项都是可以独立加上的扩展点。
