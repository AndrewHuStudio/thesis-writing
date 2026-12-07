# MediPlan 前端架构与工程初始化

## 工程边界

| 路径 | 职责 |
| --- | --- |
| `core/`、`agents/`、`prompts/`、`tools/`、`knowledge/` | Python / LangGraph 协调、专业设计能力及知识 |
| `mediplan.py`、`studio.py`、`langgraph.json` | CLI 与 Studio 入口及配置 |
| `frontend/` | React / TypeScript / Vite 应用 |
| `contracts/` | `schemas/` 管理共享契约，`examples/` 管理有效样例 |
| `rhino/` | C# / RhinoCommon / WebView2 宿主。目录职责见 [README.md](../rhino/README.md) |
| `docs/`、`workspace/` | 开发文档、本地运行数据及日志 |

Python、前端和 C# 测试分别使用 `tests/`、`frontend/tests/` 和 `rhino/Tests/`。依赖和构建配置归各自工程所有。锁文件和正式源码进入 Git，本地依赖、构建产物、测试报告、缓存、数据库、日志和密钥由忽略规则管理。

## React 目录

| `frontend/src/` 下的路径 | 职责 |
| --- | --- |
| `App.tsx`、`main.tsx`、`app/` | 应用入口、React 挂载和应用级布局 |
| `components/`、`hooks/`、`stores/` | 通用组件、可复用交互与共享界面状态 |
| `features/welcome/`、`chat/`、`crew/`、`decision/`、`history/`、`settings/` | 欢迎页、聊天、Agent Crew、Decision Card、会话历史和设置 |
| `features/artifacts/` | `brief/` 任务书、`site/` 场地、`cases/` 案例、`topology/` 拓扑、`floorplan/` 平面、`review/` 审查 |
| `bridge/`、`contracts/`、`mocks/` | 环境适配、前端通信类型、本地数据和执行事件 |
| `styles/`、`assets/` | 全局样式、设计系统及视觉资源 |

将功能专属组件、样式和逻辑放在同一模块。当前实现使用入口、欢迎模块和全局样式。其余功能按实际需求增加源码。候选依赖包括 Tailwind CSS、shadcn/ui、assistant-ui、Motion、Streamdown、Zustand、AntV G6、Vitest 和 Playwright，按具体需求选用。

## 运行模式和职责

F01 首页在浏览器本地实现文件选择、模拟红线和发送回执。运行环境之间的通信由后续 Bridge 接入。下表列出规划中的接入路径。

| 模式 | 接入路径 |
| --- | --- |
| Mock | 浏览器 → MockBridge → 本地数据与模拟事件 |
| Web | 浏览器 → WebBridge → MediPlan 后端 API，传输方式待设计 |
| Rhino | WebView2 → RhinoBridge → C# 宿主 → RhinoCommon，Core 接入路径待联调 |

前端负责信息呈现、交互、用户输入及视图状态。Core 管理任务调度、预算、暂停恢复、共享状态和成果版本，是任务状态及业务成果的权威来源。智能体执行专业分析和设计。Rhino 执行文档和几何操作。共享契约以现有 Core 的事件、状态及成果为依据，前端通信类型随其演进。参见[共享契约](../contracts/README.md)与[系统架构](architecture.md)。

## 初始化验收

运行入口见[前端 README](../frontend/README.md)，实测结果见[系统验收记录](acceptance.md#mediplan-v2-前端工程初始化)。
