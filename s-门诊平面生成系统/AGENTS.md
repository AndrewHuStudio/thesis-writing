# MediPlan 门诊平面生成系统 · 架构逻辑图

Rhino 插件保存跨轮次的设计状态，包括所选边界、草稿和当前方案。Python 后端按请求启动，负责调度智能体、调用工具和计算结果。

```mermaid
flowchart TD
    UI["Rhino 面板 · OutpatientPlanner"] --> S["设计会话"]
    S <-->|选界、预览、写入| H["Rhino 文档与视口"]
    S <-->|请求、进度、结果| B["BackendClient ↔ backend/run.py"]
    B -->|coordinate| M["主智能体 · 回答、测量、查阅、委派"]
    M <-->|任务与回执| R["需求分析智能体"]
    B -->|requirements · 恢复草稿或确认交接| R
    R --> T["需求工具 · 任务书、案例、规范"]
    M -->|由 Rhino 转交当前输入及修改意见| P["空间拓扑设计与图谱审阅"]
    P -->|可生成的单区图谱获确认| W["生成工作流"]
    B -->|run · 兼容单区入口| W
    W --> G["拓扑预测 → 布局生成与质检"]
    G -->|有通过质检的布局| E["方案审查 → 返回报告"]
```

**当前接通范围**　可从已保存的建筑轮廓测量，从当前草稿核对面积和流线，也可读取所选图谱和方案审查结果。无任务书可以代拟整层需求。草稿可以探索拓扑，正式交接使用核验过的整层输入包。已确认且可由几何工具承接的单区图谱，可以从聊天或图谱卡进入生成与审查。整层交付到图谱审阅。

| 要改的功能 | 先看这里 |
| --- | --- |
| 欢迎页、聊天气泡 | [原生界面](rhino/UI/) |
| 工作时间线、搜索过程、最终答复与案例列表 | [聊天输出](rhino/ChatOutput/) |
| 子智能体头像、工具调用图标 | [图标索引与工具 ID](rhino/ChatOutput/Icons/README.md) |
| 会话状态、草稿恢复、取消任务 | [会话状态](rhino/Session/DesignSession.cs) · [面板恢复](rhino/Session/LivePanelState.cs) · [请求执行与取消](rhino/Session/GenerationSession.cs) |
| 选取建筑边界、视口预览、写入 Rhino | [宿主命令](rhino/RhinoHost/Plugin.cs) · [Rhino 几何](rhino/RhinoHost/PlanGeometry.cs) |
| 调整主智能体何时追问、调用工具或委派 | [对话调度](backend/orchestration/coordinator.py) · [需求动作执行](backend/agents/requirements/actions.py) |
| 解读任务书、检索案例与规范、校验首层草稿 | [需求智能体](backend/agents/requirements/) · [工具实现](backend/tools/) · [草稿与交接规则](backend/domain/floor_draft.py) |
| 改生成顺序或某一专业阶段 | [工作流与确认点](backend/orchestration/workflow.py) · [拓扑](backend/agents/topology.py) · [生成](backend/agents/generation.py) · [审查](backend/agents/evaluation.py) |
| 改几何算法、接入模型或更换权重 | [布局、路线与质检](backend/domain/) · [GCN 推理](backend/integrations/models.py) · [模型与词表路径](backend/integrations/resources.py) |
| 改前后端消息或事件字段 | [协议与共同样例](contracts/README.md) · [Python 入口](backend/run.py) · [C# 消息读取](rhino/Backend/BackendResponse.cs) |

改模块依赖时查[依赖测试](backend/tests/test_dependencies.py)。改跨语言协议时同步验证 [Python 输出](backend/tests/test_pipe_contract.py)和 [C# 读取](rhino/tests/PipeContract/Program.cs)。构建与其余验证入口见[详细架构说明](ARCHITECTURE.md)。

交付 Rhino 重大功能或界面改版时，验收通过后提升主版本或次版本，按[本机正式发布流程](rhino/README.md#本机正式发布)自动替换旧版。交付前核对 Rhino 的已注册路径，以及当前工作窗口实际使用的版本。
