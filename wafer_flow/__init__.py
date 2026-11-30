"""WaferFlow —— 多腔薄膜沉积设备整机调度仿真台。

    from wafer_flow import ToolConfig, SimulationEngine, get_scheduler

    cfg = ToolConfig()
    result = SimulationEngine(cfg, get_scheduler("optimized")).run()
    print(result.metrics.makespan, result.metrics.chamber_utilization)

三层叙事共用一份事件序列：导览动画 / 镀膜机仿真 / 调度分析。
"""

from wafer_flow.core.events import Event, EventLog
from wafer_flow.core.metrics import Metrics, compare, compute_metrics
from wafer_flow.core.model import LOAD_LOCK, Chamber, Robot, ToolConfig
from wafer_flow.schedulers import (
    NaiveScheduler,
    OptimizedScheduler,
    Scheduler,
    get_scheduler,
)
from wafer_flow.sim import Narrator, SimulationEngine, SimulationResult

__version__ = "0.1.0"

__all__ = [
    "LOAD_LOCK",
    "Chamber",
    "Event",
    "EventLog",
    "Metrics",
    "NaiveScheduler",
    "Narrator",
    "OptimizedScheduler",
    "Robot",
    "Scheduler",
    "SimulationEngine",
    "SimulationResult",
    "ToolConfig",
    "__version__",
    "compare",
    "compute_metrics",
    "get_scheduler",
]
