# MediPlan V2 系统架构

MediPlan V2 由 Lead 协调任务，Core 用 LangGraph 执行工具、委派子图、校验交付并保存状态。当前端到端接通的专业能力是净面积核算、审查与复验。接入新能力见 [专业智能体开发规范](development.md)，历史实测见 [验收记录](acceptance.md)。

## 整体运行

CLI 的 `mediplan.py` 和 Studio 的 `studio.py` 共用 `mediplan()` 组装入口。应用层在这里注册角色、工具、成果结构和专业完成标准。提示词由 `prompts/runtime.md` 与角色提示词合成。模型在授权范围内选择下一步，Core 校验调用并将实际回执送回模型。

```mermaid
flowchart LR
    Input[CLI 或 Studio] --> Lead[Lead]
    Lead -->|工具调用| Tool[权限校验与工具执行]
    Tool -->|回执| Lead
    Tool <-->|按权限读写| Store[(SQLite 项目库)]
    Lead -->|单项或并行委派| Reviewer[Reviewer 子图]
    Reviewer -->|摘要、证据与版本引用| Lead
    Lead -->|申请完成| Check[完成标准校验]
    Check -->|证据不足| Lead
    Check -->|通过| Done[交付]
```

调用方提供任务类型与范围。Core 的 `finish(completed)` 根据当前任务的实际工具回执和有效成果检查完成条件，证据不足时返回 `completion_unverified`。现有类型包括普通对话 `conversation`、只读查询 `read_state`、面积审查 `area_review` 和面积交付 `area_delivery`。审查完成可以包含不利结论，交付则要求本轮已保存符合范围且来源仍有效的备忘。CLI 可通过原任务 ID 恢复 LangGraph 中断或继续已完成线程，Studio 线程由本地 Agent Server 保存。

## 角色注册与委派

| 角色 | 职责 | 当前代码能力 |
| --- | --- | --- |
| Lead | 协调任务、委派专业工作、汇总证据与交付 | 图入口。读取项目及面积成果，写入 `area_memo`，仅可委派 Reviewer。 |
| Analyst | 需求分析，形成空间清单并记录约束及依据 | 已注册角色及提示词，专业工具、状态权限及委派入口待接入。 |
| Topology | 空间组织、关系与流线设计 | 已注册角色及提示词，拓扑工具与 GCN 候选接入待开发。 |
| Layout | 根据确认的拓扑生成和修订平面几何 | 已注册角色及提示词，平面生成与 Rhino 工具待接入。 |
| Reviewer | 独立核验方案证据并提出问题 | 已接入 `check_area` 和 `publish_area_review`。规范、拓扑、几何和流线审查待接入。 |

## Core 模块关系

| 模块 | 在运行中的职责 |
| --- | --- |
| `runtime.py`、`delegation.py` | `Runtime` 构建入口图与专业子图，按工具调用路由，校验权限和参数，记录证据并处理等待与终止。`delegation.py` 构建委派工具和并行分支。 |
| `model.py`、`context.py` | `context.py` 从线程记录准备本轮请求，`model.py` 适配 APIYI，重组 SSE 文字和工具调用，并校验流式结束。 |
| `tools.py`、`completion.py` | 定义工具及参数结构、错误和回执约定，以及任务范围与完成校验接口。专业检查由应用层提供。 |
| `artifacts.py`、`store.py`、`dependencies.py` | 定义成果结构、引用与分页读取。Store 用 SQLite 事务维护当前值、历史快照和写入回执，依赖模块负责版本关系、环检查和级联失效。 |
| `feedback.py`、`revision.py` | 定义结构化问题、接收方权限过滤和跨版本比较。当前面积反馈由 `agents/area_completion.py` 根据审查证据生成。 |
| `observability.py`、`workspace.py` | 前者配置 `MediPlan-V2` Trace，支持隐藏上传正文；后者统一运行产物目录。本地服务日志由 Studio 启动入口管理。 |

## 四大协同机制

1. **并行委派。** `delegate_parallel` 用 LangGraph `Send` 分发 2–3 个独立任务，按原委派顺序合并回执。当前 Reviewer 并行分支只开放只读专业工具 `check_area`，发布报告走单项委派。一个分支失败时，其他分支的结果仍可交回。
2. **跨角色反馈。** Reviewer 的问题回执携带问题 ID、受影响项、严重程度、建议处理角色、来源版本和工具证据。Core 按 Lead 的读取权限过滤。清单问题可标记建议处理角色为 Analyst，由 Lead 报告给用户。
3. **成果版本与依赖失效。** 面积备忘和审查报告记录引用的精确清单版本。上游更新时，旧依赖成果沿链标为 `stale`，保留快照供复盘。重新交付需要当前有效来源。
4. **修订与独立复验。** 清单更新后，由 Reviewer 重新核验，并与不同来源版本的已发布报告比较。连续两个修订版本保持同一问题且无改善时，反馈标记为 `stalled`。同一来源版本的重复发布只计一次。修订来自有权限的项目写入，当前接通的是面积复验。

## 上下文管理

LangGraph 检查点保留原始消息、回执、工作记录和完成证据。`record_context` 保存可追溯到用户原话的已确认需求，以及设计决策和待办。同一线程继续新任务时沿用需求与决策，重新建立待办。专业子图有独立消息上下文。

`context.py` 按 UTF-8 序列化后的消息与工具定义计算本地预算。超过 144,000 字节时，先缩减较早的大型成果回执，再优先保留近期和与任务范围相关的交互。当前目标、近期用户消息和仍需保留的原文优先。整理后超过 192,000 字节则停止模型调用并报告 `blocked`。压缩只影响发送给模型的请求，完成校验继续读取原始执行证据。

## 共享设计状态

- **线程检查点**保存对话和执行位置，用于恢复同一任务。CLI 使用 SQLite Checkpointer；Studio 由本地 Agent Server 管理。
- **项目成果库**按共享键保存跨线程可读取的设计数据。目前包括 `project`、`area_schedule`、`area_alternative`、`area_memo` 和 `area_review_report`。调用从角色的工具和键权限进入。写入在事务内比较期望修订号、校验结构和专业条件，重放原操作返回已提交结果。
- **成果交接**由真实写入回执生成键与版本引用。小值可经 `read_state` 直接读取，较大或发布类成果可用 `read_artifact` 按路径与页读取。默认读取当前有效版本，`historical: true` 可查看已保留的旧快照及其失效状态。升级前已经覆盖且无快照的版本需要外部备份。

运行目录及迁移要求见 [V2 开发约定](../AGENTS.md#运行产物)。
