# MediPlan V2 历史验收

本文归档各阶段的脚本化测试、合成数据实跑、Studio 验收和 LangSmith Trace。测试项数、版本与数值均对应当时的验收环境。当前能力以 [系统架构](architecture.md) 和代码为准。Trace 链接需对应项目的访问权限。

## 协同机制与上下文

四项协同机制的面积审查流程通过 41 项本地测试，覆盖并行分支重叠与部分失败、跨角色反馈、历史版本回读、依赖级联失效和拒绝循环依赖，以及连续两轮修订无改善后标记 `stalled`。使用合成资料与 `gpt-6.1-sol` 实跑两个 Reviewer 子任务，LangSmith 显示模型调用重叠。主清单返回 A-01 缺项，备选清单核算为 65 m²。提交主清单第 2 版后，旧报告标为失效，Reviewer 重查并发布新报告，确认净面积 50 m²、未解决问题由 1 项降为 0 项。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，并分别验证历史第 1 版和当前第 2 版读取。[并行审查 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/93967e95-6ba5-4737-a748-2da482a1107a/run/93967e95-6ba5-4737-a748-2da482a1107a?start_time=2026-12-05+16%3A10%3A23.661325%2B00%3A00) [独立复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/44f14c2c-cf29-446d-a8f7-999de01de097/run/44f14c2c-cf29-446d-a8f7-999de01de097?start_time=2026-12-05+16%3A11%3A07.102627%2B00%3A00)

单对话工作记录与相关性选择通过 35 项本地测试。测试覆盖工作记录的原文校验、任务暂停与恢复、同线程后续任务继承设计决策、线程隔离，以及压缩时优先保留与任务范围匹配的较早成果。`gpt-6.1-sol` 使用合成资料续跑时，模型请求从 274,553 字节降至 111,714 字节。模型沿用北侧入口要求，读取合成清单、更新工作记录并清空已完成待办，通过完成校验。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，保存了用户确认的原文并读取清单第 1 版。[单对话续跑 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/4ee48f66-35d3-4552-a9d4-517a1833d1a6/run/4ee48f66-35d3-4552-a9d4-517a1833d1a6?start_time=2026-12-05+15%3A33%3A12.204129%2B00%3A00)

上下文管理通过 33 项本地测试，覆盖大型成果回执精简、长历史压缩后从 SQLite 恢复、原始回执参与完成校验，以及必要上下文超过上限时的保护。使用合成空间清单和 `gpt-6.1-sol` 续跑时，模型请求从 225,706 字节降至 118,968 字节，收拢了 10 条旧消息并通过完成校验。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，读取了合成清单第 1 版。[上下文压缩续跑 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/6f70c034-04f3-4d2a-b243-1651af923163/run/6f70c034-04f3-4d2a-b243-1651af923163?start_time=2026-12-05+15%3A07%3A59.501309%2B00%3A00)

角色注册与委派分离后，30 项本地测试通过。已注册但未授权的三个角色在委派调用中均被拒绝，能力齐备的角色仍需显式授权。LangSmith 回读 43 个 span，确认真实 CLI 运行中 Lead 的委派选项仅含 Reviewer，Reviewer 核实备选清单净面积为 62.5 m²。Studio 的 `/runs/wait` 返回 HTTP 200 并完成项目资料查询。[角色注册与委派复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/256dcd2b-5334-44d8-8ee3-74cbe2981929/run/256dcd2b-5334-44d8-8ee3-74cbe2981929?start_time=2026-12-05+14%3A44%3A42.474917%2B00%3A00)

同轮 Studio 验收完成了主清单审查。Reviewer 发布了报告第 1 版，Lead 按成果引用读取了重复编号问题，来源清单仍为第 1 版。

## 专业成果、交接与完成校验

角色提示词调整后，27 项本地测试通过。真实 CLI 运行中，Lead 按用户授权委派 Reviewer 审查合成主清单，发现重复编号后委派核验备选，保存了备选第 1 版的 62.5 m²。LangSmith 回读 82 个 span，确认 Reviewer 执行只读核算，Lead 使用通用写入工具保存成果。Analyst、Topology、Layout 分别用合成情境检查了需求推导、候选关系调整和几何修复建议，三项为提示词情境复验。[角色提示词调整 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/0ed8e065-18f2-429d-83dc-7cf91dd49a97/run/0ed8e065-18f2-429d-83dc-7cf91dd49a97?start_time=2026-12-05+14%3A37%3A22.447766%2B00%3A00)

成果引用交接通过 27 项本地测试。真实模型使用 900 条合成缺项发布了 67,652 字节的审查报告。LangSmith 回读 67 个 span，Lead 的交接数据为 534 字节，随后按同一版本读取了两条明细。Studio 的 `/runs/wait` 返回 HTTP 200，发布并读取了含重复编号问题的报告第 1 版。[成果引用与分页 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/9fc6a0e6-2bde-4d02-b174-b65b26616292/run/9fc6a0e6-2bde-4d02-b174-b65b26616292?start_time=2026-12-05+14%3A25%3A11.189958%2B00%3A00)

任务完成校验使用合成清单进行了真实模型复验。Lead 没有写入备忘时申请完成，收到 `completion_unverified`。Reviewer 核实备选清单第 1 版为 62.5 m²，Lead 保存第 1 版面积备忘后重新申请完成。LangSmith 回读了 56 个 span，核对了 Lead 初次拒绝、Reviewer 校验通过、Lead 交付通过三个完成校验节点。Studio 的 `/runs/wait` 也完成了只审查主清单的任务，返回 `issues_found` 和重复编号 `A-01`，项目库没有写入面积备忘。[任务完成校验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/33e8a441-dacc-4baa-a003-579424bc15dd/run/33e8a441-dacc-4baa-a003-579424bc15dd?start_time=2026-12-05+14%3A07%3A23.204810%2B00%3A00)

本地 Studio 的 `/ok` 和 `/runs/wait` 返回 HTTP 200。真实模型通过 Studio 保存了合成备选清单的 62.5 m²，并附带了可选的 `evidence`。省略该字段的有效写入由本地脚本化图测试覆盖。

共享成果校验复验通过 14 项本地测试。真实模型委派 Reviewer 核实合成备选清单第 1 版为 62.5 m²，随后提交故意填错的 61 m²，收到 `invalid_artifact`。Lead 按回执修正后用同一个期望版本 0 提交成功。回读 SQLite 检查点确认两次回执，项目库只有一次持久化写入，保存的是 62.5 m² 的第 1 版备忘。[共享成果校验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/cabad98d-9af5-45e4-83bd-ecb18eff254f/run/cabad98d-9af5-45e4-83bd-ecb18eff254f?start_time=2026-12-05+13%3A59%3A19.572290%2B00%3A00)

角色归属追踪复验共通过 12 项本地测试。真实运行核实备选清单第 1 版净面积 62.50 m²。LangSmith 回读了 41 个 span，两个角色共 6 次模型调用、6,386 Token。`delegate` 标记为 `lead`，`check_area` 标记为 `reviewer`，会话与父子任务 ID 均已核对。Studio 重启后完成真实只读查询。[角色归属复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/c36b111c-bf0e-4fdc-8abe-4569d1d9c7af/run/c36b111c-bf0e-4fdc-8abe-4569d1d9c7af)

目录与组装入口调整后，11 项本地测试通过。CLI 通过 `mediplan.py` 委派 Reviewer，核实备选清单第 1 版总净面积 62.50 m²。本地 Studio 重新加载同一组装入口后完成只读查询。[组装入口复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/1696197f-ddd1-4ccf-97f8-548897fd47af/run/1696197f-ddd1-4ccf-97f8-548897fd47af)

首次验收使用 `area_review` 作为临时运行标识，其提示词已是方案审查。现行角色标识为 `reviewer`，历史 Trace 和回执保留原标识。

角色归位后，10 项本地测试通过。真实复验中，Lead 两次委派同一个 Reviewer 角色，Reviewer 分别检出主表的重复编号、核实备选第 1 版的 62.5 m²，Lead 保存成果。首次验收的已完成任务也能在新图下按原任务 ID 复用成果。本地 Studio 已载入 `specialist_reviewer` 节点并完成一次真实只读查询。该历史 Trace 的工具 span 继承了根追踪的 `agent=lead`，用 `reviewer` 子图的调用层级可定位两次 `check_area`。[Reviewer 真实委派 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/fa5f0367-0aea-411b-8746-ffb5cd413327/run/fa5f0367-0aea-411b-8746-ffb5cd413327?start_time=2026-12-05+13%3A33%3A07.618830%2B00%3A00)

## 首轮面积工作流验收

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

## 运行目录迁移验收

2026-12-06 将 7 份 SQLite 数据库迁入 `workspace/`，完整性检查和 41 项自动化测试通过。Studio 在原端口恢复，3 个原线程的状态与历史检查点均可读取，其中 2 个中断线程各保留 1 个待执行步骤。验证覆盖检查点读取和新的合成任务执行，原中断任务尚未实际续跑。CLI 使用 `gpt-6.1-sol` 完成了独立的合成任务。[目录迁移验收 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7094a971-a978-4f44-8eae-12af6f111db8/run/7094a971-a978-4f44-8eae-12af6f111db8)
