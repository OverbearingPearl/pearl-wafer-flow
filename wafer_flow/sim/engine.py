"""离散事件仿真引擎 —— 调度器的执行者。

职责边界：
- 不做任何调度决策，所有"下一步做什么"来自 scheduler.decide()
- 逐步执行 Action，严格校验前置条件（位置、臂空/持片、腔状态）
- 每个动作产生带时间戳的 Event（含外行旁白 + 技术细节）
- 校验失败或调度器无动作 ⇒ DeadlockError（可被测试捕获）

工艺模型刻意简化为"单步工艺、腔容量 1"：把调度这个变量隔离出来。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from wafer_flow.core.events import Event, EventLog
from wafer_flow.core.metrics import Metrics, compute_metrics
from wafer_flow.core.model import LOAD_LOCK, Chamber, Robot, ToolConfig
from wafer_flow.schedulers.base import Action, DeadlockError, Scheduler, ToolState
from wafer_flow.sim.narrator import Narrator


@dataclass
class SimulationResult:
    """一次仿真的完整结果：事件、指标与终态。"""

    config: ToolConfig
    scheduler: str
    log: EventLog
    metrics: Metrics
    final_state: ToolState
    steps: int
    deadlock: bool = False
    error: str | None = None
    decisions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """把仿真结果转成可缓存的字典。"""
        return {
            "config": self.config.to_dict(),
            "scheduler": self.scheduler,
            "metrics": self.metrics.to_dict(),
            "steps": self.steps,
            "deadlock": self.deadlock,
            "error": self.error,
            "events": self.log.to_list(),
            "decisions": [dict(d) for d in self.decisions],
        }


class SimulationEngine:
    """执行调度指令并产生事件的离散事件仿真引擎。"""

    MAX_STEPS = 10_000

    def __init__(
        self,
        config: ToolConfig,
        scheduler: Scheduler,
        narrator: Narrator | None = None,
    ) -> None:
        self.cfg = config
        self.scheduler = scheduler
        self.narrator = narrator or Narrator()
        self._reset()

    def _reset(self) -> None:
        """恢复到初始状态，使同一实例可以安全地重复 run()。"""
        self.log = EventLog()
        self._seq = 0
        self._done_order = 0
        self.robot = Robot(position=LOAD_LOCK, arms=[None] * self.cfg.arms)
        self.chambers: dict[str, Chamber] = {
            cid: Chamber(id=cid) for cid in self.cfg.chamber_ids
        }
        self.state = ToolState(
            t=0.0,
            config=self.cfg,
            chambers=self.chambers,
            robot=self.robot,
            pending=list(self.cfg.wafer_ids),
            processed=set(),
            done=set(),
        )

    # ------------------------------------------------------------------ emit
    def _emit(
        self,
        kind: str,
        actor: str,
        *,
        arm: int | None = None,
        wafer: str | None = None,
        src: str | None = None,
        dst: str | None = None,
        caption: str = "",
        detail: dict[str, Any] | None = None,
        at: float | None = None,
    ) -> None:
        self._seq += 1
        self.log.append(
            Event(
                t=self.state.t if at is None else at,
                kind=kind,
                actor=actor,
                arm=arm,
                wafer=wafer,
                src=src,
                dst=dst,
                caption=caption,
                detail=detail or {},
                seq=self._seq,
            )
        )

    # ------------------------------------------------------------ validation
    def _require(self, cond: bool, msg: str, action: Action) -> None:
        if not cond:
            snap = self.state.snapshot()
            raise DeadlockError(
                f"[{self.scheduler.name}] 动作 {action!r} 前置条件不满足：{msg}；状态：{snap}"
            )

    def _start_process(self, cid: str, wafer: str) -> None:
        c = self.chambers[cid]
        c.busy_until = self.state.t + self.cfg.process_time
        self._emit(
            "process_start",
            cid,
            wafer=wafer,
            caption=self.narrator.process_start(wafer, cid, self.cfg.process_time),
            detail={"busy_until": c.busy_until, "duration": self.cfg.process_time},
        )
        # 工艺完成是"未来事件"，先生成、最后统一排序
        self._emit(
            "process_end",
            cid,
            wafer=wafer,
            caption=self.narrator.process_end(wafer, cid),
            detail={"busy_until": c.busy_until},
            at=c.busy_until,
        )

    # --------------------------------------------------------------- execute
    def _exec(self, a: Action) -> None:
        st = self.state
        cfg = self.cfg
        robot = self.robot
        decision = {"decision": a.note} if a.note else {}

        if a.kind == "move":
            loc = a.location
            assert loc is not None
            if loc == robot.position:
                return  # 原地，不耗时不出事件
            src = robot.position
            st.t += cfg.move_time
            robot.position = loc
            self._emit(
                "robot_move",
                "robot",
                src=src,
                dst=loc,
                caption=self.narrator.robot_move(src, loc),
                detail={"duration": cfg.move_time, **decision},
            )

        elif a.kind == "pick":
            loc, arm = a.location, a.arm
            assert loc is not None and arm is not None
            self._require(robot.position == loc, f"机械手不在 {loc}", a)
            self._require(robot.arms[arm] is None, f"{arm} 臂已持片", a)
            if loc == LOAD_LOCK:
                self._require(bool(st.pending), "出入口没有待处理晶圆", a)
                w = st.pending.pop(0)
                processed = False
            else:
                c = self.chambers[loc]
                self._require(c.wafer is not None, f"{loc} 为空", a)
                self._require(c.is_done(st.t), f"{loc} 内晶圆尚未完成（{c.busy_until:g}）", a)
                w = c.wafer
                c.wafer = None
                st.processed.add(w)
                processed = True
            robot.arms[arm] = w
            st.t += cfg.pick_time
            self._emit(
                "pick",
                "robot",
                arm=arm,
                wafer=w,
                src=loc,
                caption=self.narrator.pick(w, loc, processed),
                detail={"duration": cfg.pick_time, "arms": list(robot.arms), **decision},
            )

        elif a.kind == "place":
            loc, arm = a.location, a.arm
            assert loc is not None and arm is not None
            self._require(robot.position == loc, f"机械手不在 {loc}", a)
            w = robot.arms[arm]
            self._require(w is not None, f"{arm} 臂空，无片可放", a)
            if loc == LOAD_LOCK:
                self._require(w in st.processed, f"晶圆 {w} 未完成工艺，不能送出", a)
                robot.arms[arm] = None
                st.processed.discard(w)
                st.done.add(w)
                st.t += cfg.place_time
                self._done_order += 1
                self._emit(
                    "place",
                    "robot",
                    arm=arm,
                    wafer=w,
                    dst=loc,
                    caption=self.narrator.place(w, loc),
                    detail={"duration": cfg.place_time, "arms": list(robot.arms), **decision},
                )
                self._emit(
                    "done",
                    f"wafer:{w}",
                    wafer=w,
                    caption=self.narrator.done(w, self._done_order, cfg.num_wafers),
                    detail={"index": self._done_order},
                )
            else:
                c = self.chambers[loc]
                self._require(c.is_empty, f"{loc} 已有晶圆 {c.wafer}", a)
                self._require(w not in st.processed, f"晶圆 {w} 已处理过（单步工艺）", a)
                c.wafer = w
                robot.arms[arm] = None
                st.t += cfg.place_time
                self._emit(
                    "place",
                    "robot",
                    arm=arm,
                    wafer=w,
                    dst=loc,
                    caption=self.narrator.place(w, loc),
                    detail={"duration": cfg.place_time, "arms": list(robot.arms), **decision},
                )
                self._start_process(loc, w)

        elif a.kind == "swap":
            loc, arm_new = a.location, a.arm
            assert loc is not None and arm_new is not None
            arm_old = 1 - arm_new
            self._require(robot.position == loc, f"机械手不在 {loc}", a)
            w_new = robot.arms[arm_new]
            self._require(w_new is not None, f"{arm_new} 臂空，无法 swap", a)
            self._require(w_new not in st.processed, f"{w_new} 已处理过", a)
            self._require(robot.arms[arm_old] is None, f"{arm_old} 臂已持片，swap 需要一臂空", a)
            c = self.chambers[loc]
            self._require(c.wafer is not None, f"{loc} 为空", a)
            self._require(c.is_done(st.t), f"{loc} 内晶圆尚未完成（{c.busy_until:g}）", a)
            w_old = c.wafer
            robot.arms[arm_old] = w_old
            st.processed.add(w_old)
            c.wafer = w_new
            robot.arms[arm_new] = None
            st.t += cfg.swap_time
            self._emit(
                "swap",
                "robot",
                arm=arm_new,
                wafer=w_new,
                src=loc,
                dst=loc,
                caption=self.narrator.swap(w_old, w_new, loc),
                detail={
                    "duration": cfg.swap_time,
                    "wafer_out": w_old,
                    "wafer_in": w_new,
                    "arms": list(robot.arms),
                    **decision,
                },
            )
            self._start_process(loc, w_new)

        elif a.kind == "wait_until":
            loc = a.location
            assert loc is not None
            c = self.chambers[loc]
            self._require(c.wafer is not None, f"{loc} 为空，无可等待之片", a)
            if c.busy_until > st.t:
                duration = c.busy_until - st.t
                holding_raw = any(w is not None and w not in st.processed for w in robot.arms)
                self._emit(
                    "wait",
                    "robot",
                    src=loc,
                    wafer=c.wafer,
                    caption=self.narrator.wait(loc, duration, holding_raw),
                    detail={"duration": duration, "until": c.busy_until, "holding_raw": holding_raw, **decision},
                )
                st.t = c.busy_until

        elif a.kind == "wait_idle":
            d = a.duration or 0.0
            if d > 0:
                st.t += d
                self._emit(
                    "idle",
                    "robot",
                    caption=self.narrator.idle(d),
                    detail={"duration": d, **decision},
                )
        else:
            raise DeadlockError(f"未知动作类型 {a.kind}")

    # ------------------------------------------------------------------- run
    def run(self) -> SimulationResult:
        """跑完整仿真并返回结果，死锁记录在结果里而不抛出。"""
        self._reset()
        steps = 0
        decisions: list[dict[str, Any]] = []
        error: str | None = None
        deadlock = False
        try:
            while not self.state.all_done:
                if steps > self.MAX_STEPS:
                    raise DeadlockError(f"超过最大步数 {self.MAX_STEPS}，疑似活锁")
                actions = self.scheduler.decide(self.state)
                if not actions:
                    raise DeadlockError(
                        f"[{self.scheduler.name}] 调度器无动作可下达：{self.state.snapshot()}"
                    )
                decisions.append(
                    {"t": self.state.t, "state": self.state.snapshot(), "actions": [repr(a) for a in actions], "note": actions[0].note}
                )
                for a in actions:
                    self._exec(a)
                    steps += 1
                    if self.state.all_done:
                        break
        except DeadlockError as exc:
            deadlock = True
            error = str(exc)

        self.log.sort()
        metrics = compute_metrics(self.log, self.cfg, self.scheduler.name)
        return SimulationResult(
            config=self.cfg,
            scheduler=self.scheduler.name,
            log=self.log,
            metrics=metrics,
            final_state=self.state,
            steps=steps,
            deadlock=deadlock,
            error=error,
            decisions=decisions,
        )
