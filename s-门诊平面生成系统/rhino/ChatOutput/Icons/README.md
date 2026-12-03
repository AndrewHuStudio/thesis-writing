# 子智能体与工具调用图标

| 用途 | 查找方式 |
| --- | --- |
| 子智能体头像 | 在 [阶段映射](progress-icons.js)的 `roles` 中按阶段 ID 找到对应的角色 ID，由[点阵图集](agent-marks.svg)提供图案。 |
| Rhino 原生「工作过程」 | 在 [ToolIcons.cs](ToolIcons.cs) 的 `GeometryFor` 中按工具 ID 查 WPF 矢量路径。 |
| 网页生成进度卡 | 在 [progress-icons.js](progress-icons.js) 的 `tools` 中按工具 ID 查显示名和 Ant Design 图标。 |

新增工具图标时，从发出进度或回执的后端代码确认工具 ID，再在对应界面的映射里复用或新增图标。设计智能体的工具选择时，查[主智能体的调度与入参](../../../backend/orchestration/coordinator.py)、[需求动作的执行定义](../../../backend/agents/requirements/actions.py)和[进度事件协议](../../../contracts/README.md)。

[插件构建配置](../../OutpatientRhino.csproj)会把同一份点阵图集嵌入原生插件，并复制到输出目录的 `ChatProgress/` 供 WebView 使用。[流程图](../../../docs/门诊平面生成系统·智能体工作流程.html)直接引用这里的头像源文件。
