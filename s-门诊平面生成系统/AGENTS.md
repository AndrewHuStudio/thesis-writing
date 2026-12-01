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
    B -->|run · 已核对的清单和边界| W["生成工作流"]
    W --> G["拓扑预测 → 布局生成与质检"]
    G -->|有通过质检的布局| E["方案审查 → 返回报告"]
```

**当前接通范围**　主助手可委派需求智能体检索建筑案例、核对知识库规范、分析空间组织并返回设计建议。已确认的单区清单和建筑外轮廓可以从聊天进入 `run` 生成与质检。整层需求确认后导出拓扑交接包。

| 要改的功能 | 先看这里 |
| --- | --- |
| 欢迎页、聊天气泡、工作时间线 | [原生界面](rhino/UI/) · [WebView 前端](rhino/ChatProgress/) |
| 会话状态、草稿恢复、取消任务 | [会话状态](rhino/Session/DesignSession.cs) · [面板恢复](rhino/Session/LivePanelState.cs) · [请求执行与取消](rhino/Session/GenerationSession.cs) |
| 选取建筑边界、视口预览、写入 Rhino | [宿主命令](rhino/RhinoHost/Plugin.cs) · [Rhino 几何](rhino/RhinoHost/PlanGeometry.cs) |
| 调整主智能体何时追问、调用工具或委派 | [对话调度](backend/orchestration/coordinator.py) · [需求动作执行](backend/agents/requirements/actions.py) |
| 解读任务书、检索案例与规范、校验首层草稿 | [需求智能体](backend/agents/requirements/) · [工具实现](backend/tools/) · [草稿与交接规则](backend/domain/floor_draft.py) |
| 改生成顺序或某一专业阶段 | [工作流与确认点](backend/orchestration/workflow.py) · [拓扑](backend/agents/topology.py) · [生成](backend/agents/generation.py) · [审查](backend/agents/evaluation.py) |
| 改几何算法、接入模型或更换权重 | [布局、路线与质检](backend/domain/) · [GCN 推理](backend/integrations/models.py) · [模型与词表路径](backend/integrations/resources.py) |
| 改前后端消息或事件字段 | [协议与共同样例](contracts/README.md) · [Python 入口](backend/run.py) · [C# 消息读取](rhino/Backend/BackendResponse.cs) |

改模块依赖时查[依赖测试](backend/tests/test_dependencies.py)。改跨语言协议时同步验证 [Python 输出](backend/tests/test_pipe_contract.py)和 [C# 读取](rhino/tests/PipeContract/Program.cs)。构建与其余验证入口见[详细架构说明](ARCHITECTURE.md)。
