# MediPlan V2 第一阶段架构与验收

## 执行与恢复

```mermaid
flowchart LR
    user[用户目标] --> lead[Lead 模型节点]
    lead -->|读取状态或执行工具| run[权限和参数校验]
    run -->|实际回执| lead
    lead -->|模型选定委派| child[面积审查子图]
    child -->|专业回执| lead
    lead -->|必需资料缺失或可恢复失败| wait[LangGraph interrupt]
    wait -->|继续原线程| lead
    lead -->|完成或受阻| done[交付状态]
```

- `core/runtime.py` 构建 `StateGraph`。父图按模型工具调用动态路由。审查由同一个构图入口生成独立子图。每轮工具结果都进入模型可见的历史，模型据此选择下一步。每个模型回复最多执行一个调用，写操作需通过工具和键权限校验。
- `core/model.py` 将 APIYI 的 SSE 文字增量送到 LangGraph 自定义事件，重建函数调用并等待完整结束标记。连接错误只在尚未发出可见文本时自动重试一次。无完整结束的工具请求不会执行。
- CLI 使用 LangGraph 的 SQLite Checkpointer 和同步持久化。普通完成后可在同一线程发起后续委托，资料不足则由 `interrupt` 保存等待点并用 `Command(resume=...)` 继续。每一阶段有模型步数与上下文上限。已中断任务必须完成原节点后再改目标。
- `core/store.py` 保存可跨线程访问的项目产物。写入比较期望版本，幂等操作记录和状态在同一个 SQLite 事务提交。图节点恢复时重放同一写操作可取回已有修订。每个 CLI 项目使用一个 SQLite 文件，项目存储与 LangGraph 检查点各有职责。Studio 使用本地 Agent Server 提供的线程运行机制。
- `prompts/` 为统一提示词目录。当前运行 Lead 与方案审查的面积能力。需求分析、空间拓扑和生成的既有提示稿留作后续接入参考。`tools/area.py` 的净面积核算独立于模型和运行内核。

## V1 资产迁移

| 旧版来源 | V2 用法 |
| --- | --- |
| `backend/integrations/ai.py`、`chat_stream.py`、`resources.py` | 沿用 APIYI 接口、批准的 HTTPS 地址、本机密钥配置、禁重定向和流式完成校验。适配器新增原生函数调用片段拼接、重复调用 ID 处理和 Token 用量提取。 |
| `backend/orchestration/coordinator.py`、`coordinator_decision.py`、`floor_receipt.py`、`mediplan.py` | 保留真实回执驱动、失败可反馈、动作输入校验和有界运行。模型通过工具协议作决定，运行节点处理校验和执行。 |
| `backend/orchestration/task_state.py`、`decision_dispatch.py`、`backend/integrations/execution_events.py` | 保留任务历史、父子调用标识、版本校验和有来源的执行回执，持久化改由 LangGraph Checkpointer 与项目产物库完成。 |
| `backend/domain/floor_draft.py` 的 `area_account` | 沿用 `数量 × 单处目标净面积`、五位小数及已知小计与总量的处理。补充空间号唯一性、输入结构和清单修订校验。 |

V1 的 `planning_scope.py` 用关键词和正则收窄动作，`coordinator.py` 同时承担大量业务分派和回复后修正，部分状态由 Rhino 会话传递。V2 的路由依据模型选择及工具授权。门诊业务工具由应用层注册，运行内核只依赖模型接口、图状态、权限和回执。

## LangSmith

Tracing Project 为 `MediPlan-V2`。Tag 区分私有载荷和合成验收。`thread_id`、`task_id`、`parent_task_id`、`turn_id` 和 `agent` 用于关联会话、工具执行和审查子图。LLM span 接收服务端返回的实际 Token 用量，工具 span 记录耗时和错误代码。CLI 默认过滤上传的输入及输出正文，保留结构化用量。进程内的私有日志、项目库和模型发送内容仍需按资料范围管理。

## 验收记录

2026-12-05 在 Windows 上使用 Python 3.12.7、LangGraph 1.2.25、SQLite Checkpointer 3.1.3、LangSmith 0.16.8 和 Studio CLI 0.4.45 验证。真实模型为 APIYI 的 `gpt-6.1-sol`。合成清单的预期数值由本地计算核对，模型采样设置保持服务默认值。

| 验收场景 | 实际结果 |
| --- | --- |
| 脚本化模型与本地工程检查 | `unittest` 10 项通过，覆盖原生子图与权限、恢复、版本冲突、写入重放、流式截断、传输重试和步数限制。模型决策来自脚本。 |
| 真实模型协调、失败后改用备选、共享状态写入 | Lead 读项目状态后委派审查。主表的 `A-01` 重复，审查与面积工具返回失败证据。Lead 按委托核验备选第 1 版，核实 62.5 m²，写入面积备忘第 1 版。中间无追加确认。 |
| 真实模型复用既有成果 | 新进程从相同线程恢复。Lead 核对备忘及其来源版本，复用 62.5 m²。该轮只有 `read_state` 与 `finish`。 |
| 真实模型因缺资料中断后继续 | 空项目读取主表版本为 0，Lead 请求正式清单的编号、数量与单处净面积。补录合成清单后从同一 `interrupt` 继续，经工具得到 29.75 m²。 |
| 真实模型在授权限定下停止 | 禁止修改、等待补件或改用备选时，Lead 复核冻结主表，收到重复编号回执后返回 `blocked`，没有调用写入工具。 |
| 真实流式文字 | APIYI 返回 5 段文字增量，拼接后与完整响应一致，同时取得用量字段。 |
| LangSmith 真实调用链 | 通过 `traces.list_runs` 回读 59 个 span，含 9 个 LLM span，共 13,514 Token。核对了父子链路、模型输入输出、工具入参与回执、耗时及 `duplicate_space` 失败。链接通过 `runs.retrieve` 和 `runs.get_url` 生成。 |
| LangSmith 私有载荷模式 | 回读恢复链路的 21 个 span。输入载荷为空，输出最多保留 `usage_metadata`，3 个 LLM span 仍保留共 4,161 Token。 |
| Studio 本地服务 | `127.0.0.1:2024/ok` 通过，通过 Studio API 运行 `mediplan_v2` 并保留中文目标，真实模型读取项目后按预期返回 `needs_input`。 |

[委派与备选核算 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/1a4058b0-7b05-404c-a2f1-972ea42c6721/run/1a4058b0-7b05-404c-a2f1-972ea42c6721?start_time=2026-12-05+12%3A03%3A26.455838%2B00%3A00) · [资料补齐后恢复 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/6ce48ddf-08fb-41f3-ab90-9cd15bea8636/run/6ce48ddf-08fb-41f3-ab90-9cd15bea8636?start_time=2026-12-05+12%3A07%3A35.906382%2B00%3A00)

本机的合成验收项目库为 `.acceptance-live.sqlite3`、`.acceptance-missing.sqlite3`。Studio 另用 `.studio.sqlite3`。这些数据库均由 Git 忽略。CLI 正常任务建议由单个进程推进同一线程。共享产物的修订检查可拒绝来自其他任务的过期写入。

## 第一阶段范围

真实调用只覆盖净面积审查这项专业能力。完整需求分析、GCN、拓扑、几何生成、Rhino、前端及发布验收属于后续阶段。当前共享写入只授予 Lead 的面积备忘键，程序校验权限、参数和版本，备忘里的解释由模型整理。高风险写入、项目用户隔离和生产服务需要后续独立设计和验证。
