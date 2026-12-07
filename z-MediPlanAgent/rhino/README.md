# MediPlan V2 Rhino 宿主

本阶段建立 C# 宿主目录。后续由 RhinoCommon 和 WebView2 承载相同的 React 应用，并提供 Rhino 原生能力。宿主接入 Core 的通信路径在联调时确定。

| 目录 | 职责 |
| --- | --- |
| `Host/` | 插件启动、WebView2 生命周期与前端加载 |
| `Bridge/` | 前端与 C# 的双向通信和执行回执 |
| `Geometry/` | 几何创建、修改与删除 |
| `Interaction/` | 红线、退线、入口等原生选线与选点 |
| `Document/` | Rhino 文档及对象管理 |
| `Tests/` | C# 宿主测试 |

WebView2 承载完整前端，专业任务由 MediPlan Core 与 Agents 执行。接入计划见[前端架构](../docs/frontend-architecture.md)。
