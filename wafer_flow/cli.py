"""命令行入口：``wafer-flow`` 启动 Streamlit，``wafer-flow run`` 跑一次仿真并打印指标。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent / "ui" / "app.py"


def _cmd_serve(_: argparse.Namespace) -> int:
    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", str(APP), "--server.headless", "false"]
    sys.exit(stcli.main())


def _cmd_run(ns: argparse.Namespace) -> int:
    from wafer_flow import ToolConfig, get_scheduler
    from wafer_flow.core.metrics import compare
    from wafer_flow.sim import SimulationEngine

    cfg = ToolConfig.load_yaml(ns.config) if ns.config else ToolConfig()
    results = {n: SimulationEngine(cfg, get_scheduler(n)).run() for n in ("naive", "optimized")}
    out = {"config": cfg.to_dict(), "results": {n: r.metrics.to_dict() for n, r in results.items()}}
    if len(results) == 2:
        a, b = results["naive"], results["optimized"]
        out["compare"] = compare(a.metrics, b.metrics)
    if ns.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"config: {cfg}")
        for n, r in results.items():
            m = r.metrics
            util = sum(m.chamber_utilization.values()) / len(m.chamber_utilization)
            print(
                f"[{n:9s}] makespan={m.makespan:6.1f}  util={util:5.1%}  "
                f"idle_total={m.chamber_idle_total:5.1f}  swaps={m.swap_count}  deadlock={r.deadlock}"
            )
        if "compare" in out:
            print(f"speedup: {out['compare']['speedup']:.2f}x  idle_reduction: {out['compare']['idle_reduction']:.0%}")
    return 0


def main() -> None:
    """解析命令行参数并分发到 serve / run 子命令。"""
    p = argparse.ArgumentParser(prog="wafer-flow", description="WaferFlow 调度仿真台")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="启动 Streamlit 界面").set_defaults(fn=_cmd_serve)
    r = sub.add_parser("run", help="跑一次仿真并打印指标")
    r.add_argument("--config", help="YAML 配置路径")
    r.add_argument("--json", action="store_true", help="以 JSON 输出")
    r.set_defaults(fn=_cmd_run)
    ns = p.parse_args()
    if not getattr(ns, "fn", None):
        _cmd_serve(ns)
    ns.fn(ns)


if __name__ == "__main__":
    main()
