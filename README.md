# WaferFlow

**多腔薄膜沉积设备的整机调度仿真台** —— 同一台机器，只换算法，看产能差多少。

一个用来讲清"晶圆在镀膜机里怎么被调度"的可交互作品：
从芯片全流程导览，钻进一台多腔镀膜机内部，对比两种调度策略，
每一段动画、每一个数字都能追溯到同一条事件序列。

> 定位说明：这是**自建的虚拟机台推演**，不是真实产线的 Wafer 调度案例。
> 工艺模型刻意简化（单步工艺、腔容量 1），目的是把「调度」这个变量隔离出来。

## 在线体验

**[▶ 在浏览器里直接推演 →](https://overbearingpearl.github.io/pearl-wafer-flow/)**

不用装任何东西。页面用 [Pyodide](https://pyodide.org/) 在浏览器里加载**项目自身的仿真内核**，
拖一下滑块就重跑两组调度、重画动画与甘特图，数字与本地 `uv run wafer-flow run` 完全一致 ——
没有任何后端，也没有第二套实现。页面源码在 `web/`，打包脚本是
`wafer_flow/ui/site_build.py`，推送到 main 后由 `.github/workflows/pages.yml` 发布到
GitHub Pages。

想在本地看这一页（和线上完全同一份产物）：

```bash
make preview        # 构建 + 起本地静态服务器：http://localhost:8000/
```

静态页必须经 HTTP 打开：它会 `fetch` 同目录的 `pkg.zip`，用 `file://` 双击打开会被 CORS 拦掉。

## 三层叙事

| 层 | 给谁看 | 讲什么 |
|---|---|---|
| ① 全流程导览 | 不懂半导体的人 | 芯片怎么从沙子变芯片；「镀膜」在产线的位置；为什么它是循环起点 |
| ② 镀膜机内部 | 所有人 | 同一台多腔 + 双臂机械手机器，Naive vs Optimized 并排动画，带大白话旁白 |
| ③ 调度分析 | 面试官 / 同行 | 指标对比、甘特图、事件序列、调度器每一步决策的理由 |

第二、三层共用**同一份事件序列**：动画里看到的 = 甘特图里画的 = 指标里算的。
第一层是编排脚本（导览，非仿真），不产生仿真指标 —— 详见「边界」一节。

## 快速开始

需要 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
uv run wafer-flow serve          # 启动 Streamlit 界面
uv run wafer-flow run            # 命令行跑一次，打印指标
uv run pytest                    # 运行全部测试
```

默认参数下的结果：

```
[naive    ] makespan=  42.0  util=42.9%  idle_total= 48.0  swaps=0
[optimized] makespan=  29.0  util=62.1%  idle_total= 22.0  swaps=4
speedup: 1.45x  idle_reduction: 54%
```

时间单位是抽象仿真单位，只用于相对比较。指标里的 `wph` 按 **1 单位 = 1 分钟** 换算，
这是假设而非真实设备节拍（界面不展示 wph，避免被误读成实测值）。

## 两种调度策略 —— 硬件相同，只比算法

| | Naive · 反应式贪心 | Optimized · 预排程 + 双臂交换 |
|---|---|---|
| 决策时机 | 腔完成了才去伺候 | 提前拿新片到腔前守着 |
| 取放 | 取、送、再取料、再上料，两个独立动作 | swap：一手取旧片、一手放新片，一个原子动作 |
| 机械手空跑 | 多（每个来回都是浪费） | 少（送片时顺手取新料） |
| 腔体空闲 | 等一个来回（本例 9 个时间单位） | 等一次 swap（1–2 个时间单位） |

Optimized 维持的三条**死锁避免不变量**（前两条在 `tests/test_schedulers.py` 里被独立验证）：

- **一臂留空**：swap 前只持 1 片原料，另一臂保持空 —— 保证 swap 永远有臂可用
- **不满手去腔**：永不"双手全满"再去腔 —— 杜绝"两臂都有片、腔也满、无处可放"
- **错峰上料**：两腔上料天然错开，避免同时完成、机械手顾此失彼

违反「一臂留空」会发生什么，见 `tests/test_engine.py::test_swap_with_both_arms_loaded_is_rejected`：
引擎会直接抛 `DeadlockError`。

## 工程结构

```
wafer_flow/
├── core/          领域模型、事件、指标（纯 Python，不依赖 UI）
├── sim/           离散事件仿真引擎 + 旁白生成器
├── schedulers/    调度策略（可插拔，策略模式）
├── narrative/     芯片全流程导览脚本（编排，非仿真）
└── ui/            Streamlit 三层界面 + SVG 动画播放器 + 甘特图 + 静态站点打包
web/               静态演示页（Pyodide 在浏览器里跑真实引擎）
configs/default.yaml
tests/             引擎校验、死锁检测、不变量、可复现性、腔数/片数/时间参数扫描
docs/architecture.md
```

关键设计：**调度器是决策者，引擎是执行者**。
引擎在机械手空闲时调用 `scheduler.decide(state)`，严格校验每个动作的前置条件，
返回空动作或条件不满足即判定死锁。详见 [docs/architecture.md](docs/architecture.md)。

## 几个值得讲的发现

- **腔越多，利用率越低**：单机械手伺候 1/2/3/5 个腔，Optimized 的平均利用率单调下降。
  腔体不是瓶颈，机械手才是 —— 这正是调度算法存在的理由。
  （`test_more_chambers_lower_utilization_single_robot_is_bottleneck`）
- **swap 不是"更快"，是"省一趟"**：默认参数下 swap 耗时等于取+放，优势在于机械手不需要空跑回去取料。
- **双臂不是万能**：把 swap 调到 3.0、取放各 0.1，Optimized 反而更慢 —— 界面会如实显示"更慢"并解释原因。这对应真实设备的选型权衡：交换是瓶颈时双臂划算，工艺时间占主导时单臂同样合理（cluster tool 文献里的 transport-bound / process-bound 之分）。
- **可复现**：同样参数两次运行，事件序列逐条一致；事件 JSON 可下载，配套动画播放器可重放。

## 边界与路线

**模型边界**：固定双臂机械手（对标现代多腔沉积平台的主流配置），未建模单臂设备；
要加单臂策略只需新增一个 `Scheduler` 实现。工艺为单步、腔容量 1。详见 `docs/architecture.md` 第 9 节。

- [x] 调度层：两种策略、死锁检测、不变量验证
- [x] 导览层：芯片全流程 → 镜头推进到镀膜
- [x] 分析层：指标、甘特图、事件表、决策追溯
- [x] 测试层：引擎校验 + 死锁用例 + 参数扫描
- [ ] 通信层：SECS/GEM 虚拟机台（HSMS 双端、GEM 状态机、主机命令触发调度）
- [ ] 控制层：腔体/配方状态机、报警恢复、驱动协议模拟
- [ ] 用 C++ 重写 `core/` + `sim/` 作为可替换引擎（同一接口，双实现对照）

## License

Apache-2.0
