# MediPlan 长程任务执行机制实施与阶段验收报告

**长程执行机制已通过本机阶段验收，可以进入 Layout 后端开发。** Core 已能识别同一条件下不断换参数的重复失败，把原始诊断和历史证据交给智能体。任务完成仍由 `CompletionStandard` 核验。资源不足时可以保存状态，并在符合恢复条件后续办同一任务。本次验收覆盖历史重放、自动化回归及隔离 CLI、Studio 入口。真实模型收到反馈后的策略调整、实际降耗和几何评价仍待相应场景验证。

日期为 2026-12-10。实现基线为 Git `d3ca3ced` 加本次工作区增量，沿用 [任务停止与长程执行机制研究报告](MediPlan%20任务停止与长程执行机制研究报告.md) 第 4 节前三项的实施顺序。

## 1. 历史证据与影子检验

对既有 19 条根 Trace 对应的本地事件流进行只读重放，关联 11 份分支 SQLite、2,498 条检查点和 834 次工具回执。使用原有审计索引构造历史输入，通过实际运行代码中的反馈函数计算提示。历史记录用请求的正式版和草稿版作为版本代理，错误按旧回执错误码分组。运行时则会核对实际依赖版本，并识别细分前置条件。 [重放脚本](../../z-MediPlanAgent/experiments/execution_feedback_replay.py) · [影子检验结果](../../z-MediPlanAgent/workspace/acceptance/long-run-20261210/feedback-shadow.json) · [历史审计和 Trace 索引](MediPlan%20后端执行效率与专业可靠性专项审计报告.md)

| 运行段 | 同类发布拒绝数 | 现有相邻同参规则首次命中 | 影子检测首次同类诊断 |
| --- | ---: | ---: | ---: |
| 专业冲突裁决后 | 82 | 第 75 次 | 第 3 次 |
| 模糊需求确认后 | 42 | 第 4 次 | 第 3 次 |
| 明确需求旧基线 | 42 | 第 13 次 | 第 3 次 |
| 需求变更旧基线 | 6 | 未命中 | 第 4 次 |
| 县医院首段 | 4 | 未命中 | 第 3 次 |

序号按该运行段的 Analyst 发布拒绝累计。需求变更段涉及两个执行片段，同类诊断在后一片段第 3 次出现时触发，对应全段第 4 次。共复算 186 次发布、176 次 `invalid_issue_response`、43 次相邻同参命中和 4,621,798 个相关模型轮次 Token。这个 Token 数是历史归因，真实节省与否取决于模型收到反馈后采取的行动。

县医院证据恢复、需求变更后的成果修订和明确需求复跑分别保留了原文核查、问题登记、版本对比与正式发布。三组对照均没有命中所评估的发布错误模式。补配分支重试出现供应商失败，当段没有工具回执，维持服务阻塞分类。该证据集含共享祖先和修复后复跑，可用于复现历史机制及检查已知对照，尚不足以估计其他项目的误报率。 [对照和模型调用计数](../../z-MediPlanAgent/workspace/acceptance/long-run-20261210/feedback-shadow.json) · [旧上下文投影与定向读取复查](../../z-MediPlanAgent/workspace/acceptance/long-run-20261210/efficiency-replay.json)

## 2. 实际代码变更

| 范围 | 实际行为 |
| --- | --- |
| 重复错误与结构化反馈 | 从当前工作项的原始工具回执读取最近记录，按工具、明确的错误码及前置条件、实际依赖版本和权限识别同类失败。第二次确定性同参拒绝可重用原诊断；第三次同类拒绝即使参数已变化，也会在回执中附 `execution_feedback`，给出计数、原错误、依赖版本和引用的工具调用。成功调用同一工具、明确的新用户输入或实际依赖变化会结束此前的比较。现行第三次同参直接阻塞已移除，下一次模型行动仍受资源边界约束。 [重复判断](../../z-MediPlanAgent/core/repeated_calls.py) · [工具回执](../../z-MediPlanAgent/core/runtime.py#L537) · [运行提示](../../z-MediPlanAgent/prompts/runtime.md) |
| 应用层前置条件 | 任务书发布声明当前项目、正式任务书、草稿及问题台账版本。应用层区分问题未登记、重复回应和来源不匹配。Core 还可识别稳定的参数校验失败，使用工具参数定义作为比较依据。版本改变后允许重新检查同一参数。没有声明确定性条件和可信比较范围的业务失败继续走原工具回执。 [任务书工具声明](../../z-MediPlanAgent/tools/design_brief_draft.py#L171) · [问题回应](../../z-MediPlanAgent/tools/design_issues.py#L96) · [工具契约](../../z-MediPlanAgent/core/tools.py#L14) |
| 委派、完成与观测 | 同一父任务片段内，完全相同的已完成委派可复用上一条仍当前且有权限的成果引用，明确续办保留原入口。专业完成继续使用现有 `CompletionStandard`。跨版本专业反馈继续使用 `revision.py`、审查及问题台账。LangSmith 工具 Span 增加反馈类型和次数，版本、错误详情及调用证据仍随原权限回执处理。 [委派复用](../../z-MediPlanAgent/core/repeated_calls.py) · [完成校验](../../z-MediPlanAgent/core/runtime.py#L212) · [专业比较](../../z-MediPlanAgent/core/revision.py) |
| 保护性暂停 | Token 停止进入现有 LangGraph 中断，分开记录额度不足、缺可信请求上界、尝试已经预留和供应商超界。上下文投影仍超限时也在发送前暂停，保留原工作项。角色步骤仍用于单轮执行片段，共享步骤仍可作为累计保护。退出原因区分资源、服务或专业任务状态，不通过步数或是否发布新版本推断专业停滞。 [模型计量](../../z-MediPlanAgent/core/model_turn.py) · [暂停与中断](../../z-MediPlanAgent/core/task.py#L41) |
| 原任务续办 | CLI 用 `resume <task_id> --extend-tokens N`，Studio/API 用原线程的 `Command(resume={"additional_tokens": N})`，只对新机制下的额度不足暂停追加额度。同一暂停的重复授权幂等，旧预留按最坏情况留在原账本。先前有可信用量时按实际结算，未知用量继续挂账。缺上界可待配置修正再继续。尝试记录不明或供应商违反上界时保留暂停并要求对账。 [Token 账本](../../z-MediPlanAgent/core/token_budget.py) · [CLI 续办](../../z-MediPlanAgent/mediplan.py#L100) |

运行过程沿用原 LangGraph、工具入口、检查点和项目库。本阶段的第三次同类反馈是提示阈值。业务代码在声明的工具层维护条件，Core 依照调用、回执和版本判断其稳定性。正常研究、设计备选、对比与复验沿用原专业入口。

## 3. 验收结果

| 验收项 | 实测结果 |
| --- | --- |
| 全量 Python 回归 | **146 项测试及 21 个子测试通过**。包括 Analyst 改换错误编号且跨一次读取仍收到反馈，反馈实际进入模型下一轮请求，改正后完成发布，更新问题台账后同参请求重新执行，反复错误可到资源暂停并保留工作。包括 Reviewer、并行委派、权限、完成校验、上下文、续办及原有跨版本专业反馈。 [错误循环回归](../../z-MediPlanAgent/tests/test_execution_efficiency.py) · [上下文回归](../../z-MediPlanAgent/tests/test_context.py) · [任务续办回归](../../z-MediPlanAgent/tests/test_core_continuity.py) |
| 资源恢复与并发 | 真实 SQLite 检查点重开后同工作 ID 续办。额度 30、未结算预留 20 时第二次传输未发送。追加 10 后完成，已报告用量 7，账本计入 27，未结算仍为 20。同一暂停重复应用相同授权仍为 40，金额冲突拒绝。并行预留竞争、模型重试和已有尝试记录均通过回归。 [Token 回归](../../z-MediPlanAgent/tests/test_token_budget.py) |
| CLI 和 Studio | CLI 测试经实际命令入口完成 `start → pause → resume --extend-tokens`。隔离本地 LangGraph 服务的 `/ok` 和 `/assistants/search` 均返回 200，Studio/API 以 24 Token 启动，所需预留为 25，暂停前发送零次。追加 1 后原 `work_id` 完成，合成传输一次并回传 7 Token。 [CLI 回归](../../z-MediPlanAgent/tests/test_agent_model_config.py) · [Studio 实测结果](../../z-MediPlanAgent/workspace/acceptance/long-run-20261210/studio-smoke.json) |
| 正式发布与 Rhino | 本机 V2 工作区已通过上述验收。本轮新增付费模型调用 **0 次**，未产生新的云端 Trace。V2 Rhino 仍为宿主目录和接入说明，机器验收时无运行中的 Rhino 进程，未进行正式包发布或加载验证。 [Rhino 宿主现状](../../z-MediPlanAgent/rhino/README.md) · [隔离运行结果](../../z-MediPlanAgent/workspace/acceptance/long-run-20261210/studio-smoke.json) |

复查入口如下，工作目录为 `z-MediPlanAgent`。重放只读历史归档，聚合产物写入本地验收目录。

```powershell
$env:LANGSMITH_TRACING = 'false'
.venv/Scripts/python.exe -B -m experiments.execution_feedback_replay workspace/acceptance/joint-stability-20261210 workspace/acceptance/long-run-20261210/feedback-shadow.json
.venv/Scripts/python.exe -B -m experiments.local_efficiency_replay workspace/acceptance/joint-stability-20261210 workspace/acceptance/long-run-20261210/efficiency-replay.json
.venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider
```

## 4. 剩余边界与 Layout 进入条件

- 现行检测覆盖声明过的任务书前置条件和参数校验。读知识工具的语义回执、相似但目标不同的委派、全部工具成功但专业设计无改善的情况，仍按原有工具和专业机制解释。历史记录无法证明模型收到提醒后能稳定改善决策，建议在具备可信硬上限且获运行授权后，只针对已冻结的两个短切片做真实复验。 [真实复验条件](MediPlan%20后端执行效率优化阶段验收.md)
- 角色片段沿用现有续办入口。根任务自动开启下一执行片段、为 Lead 预留收尾用量，以及旧版无待执行节点的 `blocked/token_budget` 导入续办尚未接入。旧记录可由 `inspect` 读取。遇到无法确认的传输记录或供应商超界时，当前入口会保留暂停；后续对账能力应先证明预留及实际用量一致。 [CLI 状态处理](../../z-MediPlanAgent/mediplan.py#L100) · [模型传输保护](../../z-MediPlanAgent/core/model_turn.py)
- **可以开始 Layout 后端接入。** 首批沿用联合验收的三个当前 `ready` 拓扑输入（11、10、35 个实例），核对其绑定的任务书版本，接入真实几何工具、版本化几何成果和独立完成标准。真实几何回执积累后，再用已有跨版本比较验证修订进展与停滞。县医院的补配复验及实际平面审查仍按原验收边界处理。 [联合验收与 Layout 输入](../lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md)
