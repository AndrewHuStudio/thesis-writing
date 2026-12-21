# MediPlan 任务停止与长程执行机制研究报告

**建议由完成验证决定正常结束，由经确认的资源边界决定保护性暂停。** 角色步数用于控制单次执行片段。重复错误、重复委派和专业停滞用于提示智能体复盘，专业判断仍由当前角色和 Lead 作出。首次改动应复用现有工具回执、`CompletionStandard`、`revision.py`、检查点和累计 Token 账本，优先验证结构化反馈的价值，再调整默认暂停行为。

报告日期为 2026-12-10。源码以 `d1e13594` 加本机已有工作区差异为准。重复调用保护、传输尝试计量和 Token 账本已存在于当前工作区，相关文件尚未纳入该提交。本研究只新增本报告，分析过程使用历史记录与离线测试，新增付费模型调用为 **0**。 [专项审计](MediPlan%20后端执行效率与专业可靠性专项审计报告.md) · [后续优化阶段验收](MediPlan%20后端执行效率优化阶段验收.md) · [项目架构](../../z-MediPlanAgent/docs/architecture.md)

## 1. 当前系统怎样结束与续办

| 现有机制 | 当前实际行为与影响 |
| --- | --- |
| 完成验证 | 智能体调用 `finish(completed)` 后，Core 依据任务类型和范围选择标准，传入真实执行证据、当前状态及成果历史。未分类或证据不足返回 `completion_unverified`，继续交给模型处理。Analyst 与 Topology 标准核对当前成果、同版来源及适用的复验回执。送审完成、发现问题、方案通过、最终交付各有不同含义。历史 Lead 曾基于旧摘要声称三项依据均已落实，正式版实际仅剩一条引用，说明完成条件还须约束具体交付声明。 [Core](../../z-MediPlanAgent/core/runtime.py#L212) · [任务书标准](../../z-MediPlanAgent/agents/requirements_completion.py#L24) · [拓扑标准](../../z-MediPlanAgent/agents/topology_completion.py#L19) · [专项审计](MediPlan%20后端执行效率与专业可靠性专项审计报告.md) |
| 步数与底层兜底 | CLI 组装默认 Lead 40、Analyst 60、Topology 80、Layout 100、Reviewer 40 步，任务共享默认 300 步。每次模型决策前在 SQLite 计一步，传输层重试仍属同一次决策。单角色上限按当前轮次或子委派计，恢复后计数重置。共享步数按 `work_id` 累计，跨角色和并行分支共享。耗尽时优先报告共享预算。入口的 LangGraph `recursion_limit=1000` 则约束图超步，触发框架异常，也承担失控兜底。 [角色与图配置](../../z-MediPlanAgent/mediplan.py#L54) · [共享步数](../../z-MediPlanAgent/core/budget.py#L8) · [选择节点](../../z-MediPlanAgent/core/runtime.py#L338) · [LangGraph 图 API](https://docs.langchain.com/oss/python/langgraph/graph-api#recursion-limit) |
| 累计 Token | 通过 `--task-tokens` 为新任务启用。每次传输尝试按配置的输入最大值与明确的输出上限预留，共用 `work_id` 账本。可信用量回传后按实际结算，未知用量继续保留预留。无可信上界、余量不足、相同尝试已有预留或服务商超出申报上界时停止。现有配置依赖端点真实约束，代码本身无法替服务商强制输入上限。当前 Token 停止为 `blocked/token_budget`，CLI 拒绝在该任务上通过普通续办改变预算。 [模型上界](../../z-MediPlanAgent/core/model.py#L49) · [传输与计量](../../z-MediPlanAgent/core/model_turn.py#L17) · [账本](../../z-MediPlanAgent/core/token_budget.py#L16) · [CLI](../../z-MediPlanAgent/mediplan.py#L99) |
| 根任务中断 | 根图的 `needs_input`、`failed`、`limit_reached` 进入 LangGraph `interrupt()`，`blocked` 到达图终点。CLI 在同一线程用 `Command(resume=...)` 继续中断，或对存在待执行节点的快照继续推进。共享步数须经 `--extend-steps` 授权，角色步数暂停在同一任务内恢复时重置角色计数。图已结束后，普通后续消息通常开启同线程的新工作项和新 `work_id`，会重置工作项额度。Studio 使用同一图，但由 LangGraph 本地服务接管检查点，CLI 则显式使用所选数据库的 `SqliteSaver`。 [路由](../../z-MediPlanAgent/core/runtime.py#L275) · [等待与恢复](../../z-MediPlanAgent/core/task.py#L40) · [CLI](../../z-MediPlanAgent/mediplan.py#L99) · [Studio](../../z-MediPlanAgent/studio.py#L109) · [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence) · [LangGraph 中断](https://docs.langchain.com/oss/python/langgraph/interrupts) |
| 专业任务续办 | 子图把状态、结果、可续办标记及当前成果引用返给 Lead。`delegate.resume_from` 在同一工作项内启动新的委派实例，要求同角色和同结构化范围，保留只读权限，继承工作笔记、当前可见引用及有效发布证据。它继承的是可核对的交接，完整子图对话和任意旧回执仍留在历史中。旧引用失效或版本变动会提示；改范围应重新委派。Store 按操作 ID 和请求存储已提交写入，避免同一次发布重演产生新版本。外部生成和软件操作仍需自身幂等与结果核对。 [交接](../../z-MediPlanAgent/core/continuity.py#L36) · [子任务结果](../../z-MediPlanAgent/core/runtime.py#L458) · [事务写入](../../z-MediPlanAgent/core/store.py#L131) · [LangGraph 容错](https://docs.langchain.com/oss/python/langgraph/fault-tolerance) |
| 上下文控制 | 参数和工具定义按序列化字节计。从 64,000 字节开始投影较早的大成果页，保留近两次决策即时回执；超过 144,000 字节进一步保留关键消息与可回读摘要；投影后仍超过 192,000 字节则 `blocked/context_limit`。检查点保有完整回执。`record_context` 持久化用户确认、决策和待办，系统在新任务继承确认与决策。稳定 ID 可定位读取当前或获准读取的历史版本。优化阶段在 1,166 个请求快照上将重建请求从 105,456,466 降至 94,932,024 字节（−10.0%），定向读取在两个切片分别减少 88.5% 和 95.5% 的回执字节。 [上下文投影](../../z-MediPlanAgent/core/context.py#L179) · [读取与筛选](../../z-MediPlanAgent/core/artifacts.py) · [阶段验收](MediPlan%20后端执行效率优化阶段验收.md) |

**停止语义的缺口。** 当前 `blocked` 同时承载模型判断的业务阻塞、重复错误熔断、上下文超限和 Token 保护，根图却统一结束。另一方面，只要还有步数，模型即使持续无效也能继续。长程进一步受两种重置影响，一种是同工作项角色续办重置角色计数，另一种是新工作项得到新额度。应保留角色续办，明确共享额度只随原工作项延续，并要求 “继续原工作” 显式沿用原资源授权。当前账本按工作项生效；跨线程、跨新工作项或工程级总额度需要独立的授权范围定义，不能靠现有计数推断。 [状态与路由](../../z-MediPlanAgent/core/runtime.py#L32) · [入图与等待](../../z-MediPlanAgent/core/task.py#L18) · [CLI](../../z-MediPlanAgent/mediplan.py#L99)

### 1.1 现有反馈的两条证据链

- **运行反馈**来自真实工具回执。`retry_unchanged=False` 表示原输入需要变化。当前 `repeated_calls.py` 在前一条是单工具回执、下一次同工具且 JSON 参数键排序后相同的情况下，用 `repeated_tool_error` 拦截第二次提交，再以 `repetition_stalled` 阻塞第三次。它比较的是前一条回执与本次请求，当前成果和依赖版本未参与明确校验，非相邻调用、改换无效编号以及读工具在 `ok=true` 数据内返回的 `no_match` 均可能漏掉。重复委派的保护要求相邻、完全同参、上次完成并存在仍有效的成果；报告型交付和并行派发前还需要各自的复用证据。当前并行路径在同批次校验角色与范围重复，汇总回执时才经过 `run_tool`。 [相邻保护](../../z-MediPlanAgent/core/repeated_calls.py#L10) · [回执与阻塞](../../z-MediPlanAgent/core/runtime.py#L528) · [并行委派](../../z-MediPlanAgent/core/delegation.py#L35)
- **专业反馈**由应用层定义问题、影响和复验。面积 Reviewer 已把来源版本、问题标识、受影响对象和回执构造成可比较观测。`Store.published_history` 为相同来源取两个不同且较旧的来源版本各自最新的正式审查。`compare_revisions` 在目标问题集合相同、影响对象严格缩小时标记 `improved`，相同状态跨连续两次修订时标记 `stalled`；影响对象变化、问题替换或新增走 `changed`，还需由角色判断。Core 转发权限允许的 `feedback` 与 `revisions`。另有 `design_issues` 问题台账，记录引用、证据、复验状态和负责角色，Topology 对当前配对的任务书与拓扑执行专业复验。面积比较路径和拓扑问题复验都可以复用，其触发时点目前仍是相应工具和完成标准运行时。 [版本比较](../../z-MediPlanAgent/core/revision.py#L4) · [审查历史](../../z-MediPlanAgent/core/store.py#L78) · [面积反馈](../../z-MediPlanAgent/agents/area_completion.py#L72) · [专业问题工具](../../z-MediPlanAgent/tools/design_issues.py#L48) · [拓扑复验](../../z-MediPlanAgent/tools/topology_collaboration.py#L12) · [交接可见性](../../z-MediPlanAgent/core/runtime.py#L479)

Layout 目前只是已注册的角色，Lead 尚未对它开放委派，当前组装也没有独立的几何成果、能力和完成标准。联合验收提供的是三个可供开发读取的 `ready` 拓扑输入（11、10、35 个实例），本报告中的几何停滞判据属于未来应用层能力。 [角色](../../z-MediPlanAgent/agents/layout.py) · [Lead 权限](../../z-MediPlanAgent/agents/lead.py) · [组装](../../z-MediPlanAgent/mediplan.py#L59) · [联合验收](../lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md)

## 2. 历史证据和本次离线重放

### 2.1 样本与口径

- 本次重新只读查询 `MediPlan-V2` 的 19 条根 Trace、5,182 个节点。19 条任务标识、父子关系与正文隐藏检查全部通过。云端回传合计 18,975,111 Token，历史端点为 APIYI `gpt-6.1-sol`。约 98.9% 为输入 Token。14 次模型失败缺用量，知识检索服务也缺稳定的用量账单。分支含续办和复跑，不能把这些段视为相互独立的任务样本。 [专项审计及 Trace 索引](MediPlan%20后端执行效率与专业可靠性专项审计报告.md) · [逐段 Trace 链接](../lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md)
- 本次只读打开联合验收的 11 份 SQLite，统计 2,498 条检查点，在 19 份事件流中取 834 条工具回执。以每分支的检查点调用索引按 `call_id` 连接原参数，当前归档 834 条均命中，与现有 `metrics.json` 的计数一致。专项审计文字记载当时有两条没有关联，本次以实际存档重算和归档指标为准。顺序统计按运行段、角色、任务 ID、轮次 ID 分组，共 51 组有回执的执行片段；跨分支历史只用于追溯，重复规则不跨组累计。 [本地索引与 Trace 查询脚本](../../z-MediPlanAgent/experiments/backend_execution_audit.py#L25) · [归档指标](../../z-MediPlanAgent/workspace/acceptance/backend-execution-audit-20261210/metrics.json)
- 同参比较使用 JSON 键排序并保留数组顺序、值和类型；发布按请求的 `expected_revision`、`draft_revision` 分组。这两个字段是历史目标版本的代理，归档未逐调用记录所有实际依赖版本，尤其是问题台账版本。因此本次可以评估提示发现时机，线上短路执行仍须验证当前依赖。Token 归因到直接产生失败调用的模型轮次，不能拿归因额当可节省额。 [事件口径](../../z-MediPlanAgent/experiments/backend_execution_audit.py#L61) · [正式版本校验入口](../../z-MediPlanAgent/tools/design_brief_draft.py#L128)

### 2.2 重复错误与重复委派

| 历史运行段 | `invalid_issue_response` | 相邻同参的重复回执 | 中间可有其他调用的同参再现 | 首次命中位置（该段 Analyst 发布拒绝序号） |
| --- | ---: | ---: | ---: | --- |
| 专业冲突裁决后 | 82 | 6 | 14 | 同参相邻第 75 次；同版本同类诊断第 3 次 |
| 模糊需求确认后 | 42 | 27 | 29 | 同参相邻第 4 次；同版本同类诊断第 3 次 |
| 明确需求旧基线 | 42 | 10 | 21 | 同参相邻第 13 次；同版本同类诊断第 3 次 |
| 需求变更旧基线 | 6 | 0 | 0 | 同参未触发；同版本同类诊断第 3 次 |
| 县医院首段 | 4 | 0 | 0 | 同参未触发；同版本同类诊断第 3 次 |
| 合计 | 176 | 43 | 64 | 5 个有旧版发布拒绝的运行段 |

Analyst 共尝试正式发布 186 次，10 次成功，176 次以 `invalid_issue_response` 拒绝。直接产生失败调用的模型轮次合计 4,621,798 Token，占已回传总量 24.4%。相邻保护在旧轨迹上对应 9 组第二次提示，其中 8 组还能看到第三次同参。专业冲突段的两个 Analyst 委派分别有 51 次失败对应 45 种参数、31 次失败对应 23 种参数，目标版本对均为 `(0, 1)`。因此原样重试只覆盖部分循环；同类提示即使能在第 3 次出现，也只能提供诊断，模型收到提示后的真实决策须另验。已修复的 `explicit-retest` 中，Analyst 正式发布无此类错误，Topology 经不同类型校验拒绝后成功发布，提供了保留修正尝试的对照。 [历史回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict/02-user-reply/result.json) · [现行重放基线](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/offline-efficiency-verified.json) · [明确需求复跑](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/explicit-retest/01-initial/result.json)

重放还看到 35 次 `delegate`、2 次 `invalid_continuation`。在同一父任务轮次内，未找到“已完成且有成果引用的委派随后被完全同参、无续办 ID 再次提交”的例子。现有重复委派规则有脚本化回归覆盖，历史支持最充分的是两次无效续办；11 次返回阻塞中有 7 次缺正式成果引用，这些任务可能留下分析或工作笔记，不能一律判作浪费。需求变更与模糊需求两次补分类交付花费 267,560 Token，根因是交付委托未分类，适合优先校验任务类型并复用有效版本。 [专项审计](MediPlan%20后端执行效率与专业可靠性专项审计报告.md) · [需求变更的分类后交付](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/03-classified-handoff/result.json) · [重复委派测试](../../z-MediPlanAgent/tests/test_execution_efficiency.py)

### 2.3 正常探索、实质进展与外部阻塞

| 对照 | 实际重放证据 | 对拟议规则的约束 |
| --- | --- | --- |
| 较长而未发布 | 县医院首段 28 个共享步骤暂停。此前 Analyst 的 22 条回执中没有成功正式发布，但有草稿创建、知识检索和工作状态记录。证据恢复段一轮 Topology 的 47 条回执同样无正式发布，包含 34 次成果读取、3 次知识检索、3 次成功原文回读、3 次问题登记；该证据复验分支最终消耗 184/192 步。 | 未发布只能说明交付阶段，草稿、取证、问题定位都可以改变后续设计。大读取仍可优化；缺少正式版本不能单独触发停滞。 [县医院预算暂停](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/01-initial/result.json) · [证据恢复段](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-evidence-recovered/03-recover-evidence/result.json) |
| 成功发布也须看变化 | 需求变更分支的前 4 版拓扑都含 34 个实例。前 3 版均为 `blocked`，关系条目由 7 增至 51，流线条目由 0 增至 30，第 4 版达到 `ready`。第 5 至 6 版都为 35 个实例，第 6 版恢复 `ready`；任务书由第 1 版改为第 2 版时基准发生变化。明确需求复跑中，第 2 到 3 版维持 `ready` 且实例数相同，第 3 版新增一条依据。 | 相同实例数和连续相同就绪状态都不足以判定停滞。版本变化也须核对关系、依据、问题和当前任务目标。缓慢推进与重新建立新基准应保留为可继续路径。 [需求变更验收](../lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md) · [历史版本库](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/project.sqlite3) |
| 合理更正与读取 | 原文定位失败后，历史中出现同记录更正后成功；专项审计也用真实索引重放了错误定位及工具提供的重试参数。20 次专业知识检索未发现同段同角色完全相同的参数或成功结果。审计在同段同角色识别到 8 次重复的成功成果页，而成果读取共 278 次。 | 回读参数变化、不同页、不同证据位置和索引代次具有独立意义。读取去重以同版、同筛选、同位置及当前任务所掌握的内容为证据。 [原文重放](../../z-MediPlanAgent/workspace/acceptance/backend-execution-audit-20261210/analyst-replay.json) · [专项审计](MediPlan%20后端执行效率与专业可靠性专项审计报告.md) |
| 专业问题与服务失效 | 县医院复验有 4 次 `incomplete_issue_recheck`；补配分支已发布任务书，Topology 与 Lead 遇到 403，正常 CLI 续办当段仍在首个模型调用遇到 403，工具回执为 0。 | 前者应回报缺少同版配对的专业前置条件，后者应保留成果、标记供应商阻塞，并在条件变化后再续办。两者的诊断与恢复条件各有依据。 [补配运行](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/04-owner-authorized-rework/result.json) · [服务重试](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/05-provider-retry/result.json) |
| 成功修订仍无进展 | 以现有面积审查回归和直接调用 `compare_revisions` 验证，两个不同版本保持同一缺陷，返回 `unchanged`；第三个版本仍相同，返回 `stalled`；对象减少及问题关闭分别返回 `improved`、`resolved`，换成另一组问题返回 `changed`。面积测试覆盖同版复验不能充当新修订。 | 该路径可复用到有同口径验证的几何成果。用户给出的几何分数曲线为假设，当前没有真实 Layout 修订正样本，几何停滞检出率仍待验证。 [版本函数](../../z-MediPlanAgent/core/revision.py#L4) · [面积回归](../../z-MediPlanAgent/tests/test_collaboration.py#L137) |

本次实际运行 7 个与 Core 停止、续办、上下文、并行、重复保护、Token 及专业反馈相关的测试文件，**59 项测试及 9 个子测试通过**。这验证当前实现的已有能力。后续的反馈路由、阈值和 Layout 设计规则仍是拟议方案。 [续办测试](../../z-MediPlanAgent/tests/test_core_continuity.py) · [上下文测试](../../z-MediPlanAgent/tests/test_context.py) · [Token 测试](../../z-MediPlanAgent/tests/test_token_budget.py) · [问题闭环测试](../../z-MediPlanAgent/tests/test_design_issue_loop.py)

## 3. 建议机制

### 3.1 以证据判断进展

在现有工具及交接边界采集事实。以 `work_id + 委派链 + 任务类型与范围` 定位工作，使用相关成果、依赖和评价口径定位可比较的版本。Core 负责标识、按权限整理、持久化和投影；应用层利用既有校验、工具结果和完成标准判定专业变化。观测只需要支持以下决策，首版可从已有证据现场推导，验证有需要后再持久化短摘要。

| 观察到的变化 | 怎样用于当前任务 |
| --- | --- |
| 当前目标的验收条件被真实回执满足 | 记录可核对的完成进展，例如当前正式版本及其发布回执，或交付声明所用面积与证据。已满足项继续依赖来源版本；上游变更时重新校验适用项。 |
| 草稿、备选或可靠依据有新发现 | 有适用性的原文核验、补足一个问题、排除一项可证伪假设、登记新的阻塞，都可作为工作进展。保留证据引用及它改变的判断。重新记录同一份工作笔记无需重新计进展。 |
| 有可比较的专业变化 | 针对同一范围、输入基线和评价口径，识别缺陷解除、约束可行域变化、可比指标改善或新候选带来的有效权衡。增删规范要求、换验收基准、切换策略后的首个样本用于重建比较基线。 |
| 观测不足、仍在取证、工具运行中 | 状态保持“证据不足”或“探索中”。记录范围与已经知道的事实，短窗口内继续执行。低置信度的读取重复提示和资源计量可并存。 |
| 多次可比尝试仍未改善 | 仅当足够的同口径观测支持同一未解决问题并且新尝试没有改变结果，才给出停滞反馈。若无正式版本但工具结果可验证候选，应用层可为候选分配稳定引用；若候选和回执都缺失，仅提示需要核对当前探索所得。 |

可以把完成标准的现有失败原因、实际工具回执和当前版本引用作为首版的证据来源。`CompletionStandard` 仍在 `finish(completed)` 时执行权威校验；若应用层有廉价可复用的分项检查，只在相关成果提交、复验或交付时更新相应项。对 Lead 的交付可先让工具生成版本绑定的面积、实例数、引用和审查状态，再由模型组织说明。建议将可验证的交付声明交给现有完成标准比对。重读旧版用于比较时保留历史标记。 [完成上下文](../../z-MediPlanAgent/core/completion.py) · [面积及证据汇总](../../z-MediPlanAgent/tools/brief_areas.py) · [依赖与失效](../../z-MediPlanAgent/core/dependencies.py)

### 3.2 识别重复错误、无效成功与委派重复

1. **确定性拒绝。** 单独保留规范化参数指纹及反馈索引。调用前用工具、规范化参数、依赖版本或环境代次匹配先前回执，再从先前回执取得稳定错误码、相关对象和重试性质。调用后才以真实错误类型确认失败记录。工具定义可声明哪些默认值等价，普通文本、数组顺序、筛选和分页语义按工具契约保留。当前性无法确认、权限变化、问题台账变化、索引更新或上次结果是暂时故障时，允许重新执行并记录条件变化。
2. **同类失败。** 在同一目标与版本范围内，用工具、错误码、前置条件标识和对象归并近似重复。具体实体可以加入严格匹配，同时保留面向同一前置条件的上层归类，避免错误编号反复变化即绕过反馈。应用层将工具内的 `no_match`、缺索引、缺版本配对等语义结果转成明确观测。由程序返回最近一次原因、次数和纠正所需的事实；近似相同只做提示。连接超时可沿用有限重试，403 等供应商故障依其恢复条件单独处理。
3. **无效成功。** 同版、同对象、同路径与分页返回相同内容且该内容已在活动上下文或可回读摘要中，是低优先级的复用提示。候选生成与审查的重复要结合结果摘要、目标和基准版本，记录“工具调用成功、专业变化未观察到”。权限校验、明确复验、丢失上下文后的必要回读照常执行。
4. **委派。** 优先复用 `continuations`、已完成交接和有效引用。逐项核对目标、角色、结构化范围、关键输入版本、权限及先前交付的适用性。完全重复且有证据可复用时向 Lead 返回原任务与成果引用；同角色同范围但委派目标相似时给提示，让 Lead 选择利用已有成果、`resume_from`、改范围或依新版本重审。分析型任务可凭成功完成结果和当前证据复用。并行判断要放在派发前，覆盖同批分支和并发竞争，优先沿用现有调度和状态原语。

建议初始只在影子模式中对确定性同参错误的第二次出现和同类错误第三次出现计数。关键版本变化、真实纠正、可信的新证据或策略变化结束相应观测窗口；简单读取或改个编号不能替代这些条件。原样短路仅限明确需要改参且相同前置条件可验证的调用。把现行第三次直接 `blocked` 改为保留原诊断、给模型下一次受预算约束的决策机会，硬上限耗尽时才走资源暂停。重复探测历史保留在检查点里，模型只收到去重后的近因和证据。阈值须在留出的分支和真实任务中校准。 [现有重试语义](../../z-MediPlanAgent/core/tools.py#L14) · [重复调用入口](../../z-MediPlanAgent/core/runtime.py#L528) · [现有委派约束](../../z-MediPlanAgent/core/continuity.py#L36)

### 3.3 让智能体自行调整策略

复用 `run_tool` 回执及 `choose` 已有任务契约。一条结构化执行反馈包括作用范围、所见模式、原始错误、关键输入版本、相关回执、已有有效成果和比较所缺信息。若工具已经给出可验证的诊断或重试参数，保留原字段。由模型决定核对参数、补证、改策略、依赖已有成果、提出真实专业问题或申请完成。首版直接沿用当前模型循环，无须另一次专门反思调用。少量持续存在的反馈以引用进入同一工作项的上下文，保留其来源和新鲜度，避免压缩后又反复执行相同操作。

以下是历史案例可以生成的反馈形态。值是示例，线上应以真实回执构造。

```json
{
  "kind": "repeated_precondition_failure",
  "agent": "analyst",
  "tool": "publish_design_brief",
  "error_code": "invalid_issue_response",
  "occurrences": 3,
  "requested_revisions": {"expected_revision": 0, "draft_revision": 1},
  "affected_entities": [],
  "evidence": {"receipt_refs": ["first_call_id", "latest_call_id"], "formal_write_observed": false},
  "comparison_limit": "Issue register revision was not recorded for each historical attempt",
  "review_prompt": "核对问题回应所依据的登记记录及当前发布范围，再判断需要修正参数、补证或改用其他做法。"
}
```

Layout 接入后，继续使用 Reviewer 或确定性几何工具产生观测，让应用层把同一问题和影响对象的多版结果传给 `compare_revisions`。比较条件至少包含同一任务书与拓扑依赖、同一几何验证口径、不同有效修订。稳定问题 ID 可以重复使用；约束严重程度、指标容差和同等权衡由几何能力定义。先比较硬约束和未解决问题，再解释软指标，单一得分持平不足以判断。将“同一缺陷跨修订仍存在”反馈给 Layout，由它决定更换算法、调整空间组织、验证新候选或经 Lead 向 Topology 报告几何实现困难。专业问题继续走 `IssueFeedback` 或问题台账，记录受影响对象、版本和复验结果。 [修订比较](../../z-MediPlanAgent/core/revision.py) · [现有面积接线](../../z-MediPlanAgent/agents/area_completion.py#L88) · [IssueFeedback](../../z-MediPlanAgent/core/feedback.py) · [问题台账](../../z-MediPlanAgent/tools/design_issues.py)

### 3.4 角色预算与长程任务

| 情况 | 建议结果与续办条件 |
| --- | --- |
| 提出完成并通过适用标准 | 正常结束。输出有效版本、核验范围及设计或审查状态。测试覆盖“审查完成且发现问题”与“方案通过”。 |
| 角色执行片段耗尽 | 作为让出执行机会的边界。子任务返给 Lead 当前成果、可续办身份和剩余共享额度，Lead 可接续该工作或修订委派。根任务在有可信剩余额度且无外部决策时，可在既有图内以检查点继续同一工作，角色步数重置。初版保留现行外部暂停，等持久化和资源验证通过后再启用内部续片。 |
| 用户决策、权限或专业先决条件缺失 | 需要用户判断的走 `needs_input`，其余记录可核对的 `blocked`、证据和解除条件。若 Lead 有其他合法路径维持任务，优先由 Lead 决定如何处置。恢复后检查版本当前性。 |
| 公用资源边界触发 | 复用顶层 `interrupt`；记录明确原因为共享步数、Token 余量、未知上界、挂账、上下文或底层运行保护。Token 暂停应兼容旧记录，并保留账本与未结算预留。可信余量或经过明确授权的额度调整才允许原工作续办。供应商超过已确认上界先保留异常标记，等计量对账和边界确认。 |
| 传输失败、取消或进程故障 | 沿现有检查点恢复并区分服务失败与用户取消。稳定的临时故障可有限重试。续办前依据操作 ID 对账，已发布版本直接复用；几何生成、Rhino 和其他外部副作用在各工具层核对已执行状态。未结算的发送凭据继续按最坏情况占用额度。 |

资源保护建议以模型发送前的原子预留为主，共享步骤保留为回退护栏，LangGraph 超步保留为框架兜底。角色步数软化的前提是根任务、子图、并行和传输重试都纳入同一授权额度，而且端点可验证地提供请求上界。进展良好可以使用已授权额度，不能扩大授权。首期用现有按工作项的账本；如果要覆盖检索服务、工具运行时长或跨工作项累计消费，按已获得的计量独立明确上限，避免将不完整的模型 Token 统计当成全成本。对于尚未启用可靠 Token 上限或缺少可信端点限制的任务，保留共享步骤硬上限。 [步数账本](../../z-MediPlanAgent/core/budget.py) · [Token 账本](../../z-MediPlanAgent/core/token_budget.py) · [传输层](../../z-MediPlanAgent/core/model_turn.py) · [中断](../../z-MediPlanAgent/core/task.py#L40)

并行委派前以共享余量作可执行性检查，发送时仍以原子预留为准。建议为 Lead 留出至少一次经验证上界的收尾决策余量，子任务仅使用其余授权额度；若连收尾余量也无法保留，就暂停并用确定性的状态摘要展示已核验成果，无须再花一次模型调用。额度调整如获授权，应在同一账本留下追加记录和审批依据，已有挂账仍计入余额。轮次预算、账本保护和专业完成分别在调度、发送与交付的实际入口作判断。

### 3.5 上下文、可恢复性与 LangSmith

- 保留现有上下文投影和 `read_artifact.item_ids`。下一次模型调用的精简上下文优先放当前目标、同版关键引用、最近未解决的有效诊断及已尝试策略。需要复查的正文通过引用回读。检测器使用原回执与持久化证据，不能以投影后的可见消息认定历史缺失。旧版本汇总应随当前性变化重新核对。
- 所有跨续办证据带回执身份和来源版本，幂等处理同一工具调用。区分当前适用性与历史真实性。运行状态至少可呈现 `work_id`、可恢复检查点、目前已验证成果、阻塞原因和允许的恢复路径。后续模型发送与外部操作分别按账本和工具自身的操作确认处理，覆盖“已写成果、回执未落检查点”的边界。
- 复用现有本地事件与 LangSmith Trace。就现有 `task_id`、`work_id`、角色、调用身份和尝试序号关联云端与归档。在私有追踪中只上报类别、次数、资源余量、反馈处置等最少元数据。默认隐藏输入正文，输出保留用量。工具原参数、实体 ID、专业证据和可猜测的参数摘要留在本地授权证据中。Trace 延迟或不可用时，执行依据仍由本地状态提供。 [现有隐私追踪](../../z-MediPlanAgent/core/observability.py#L62) · [LangSmith 查询](https://docs.langchain.com/langsmith/export-traces) · [LangSmith 隐私配置](https://docs.langchain.com/langsmith/mask-inputs-outputs)

## 4. 最小修改范围与验收

| 顺序 | 最小变更 | 通过条件 |
| --- | --- | --- |
| 1. 固化证据集，影子运行 | 先增量复用 `backend_execution_audit.py` 和 `local_efficiency_replay.py` 的读档、事件关联及结果统计。给已知循环、正常探索、合理复验、外部故障和证据不足分段标注。比较首次提示位置、事件覆盖和错误处置。 | 固定归档应复算 186/176、4,621,798 Token、43 次相邻命中。相同口径重放时，三次同类诊断覆盖 5 个已知发布拒绝段。县医院有进展的前缀、正确改参后的原文核查、不同页和版本、`blocked→ready` 拓扑均不得被强制中断。只对留出的独立场景和后续影子样本报告误报率；共享祖先的分支放在同一组。 |
| 2. 改善现有反馈接点 | 增量调整 `repeated_calls.py`、`Runtime.run_tool` 的反馈与现有 `choose` 的紧凑契约。把发布依赖、检索状态与专业影响留在工具或应用层。复用 `continuations` 处理委派，确需避免并行重复时在已有派发入口校验身份。 | 同一确定性前置条件的原样重试可复用诊断；版本或参数有效更正立即可执行；间隔失败能关联；数据库重开和上下文压缩后反馈仍可见且不重复；不扩大读取权限。脚本化模型至少覆盖“收到反馈后改参、复用交付、改策略、提出真实阻塞”以及“又犯错后资源保护仍生效”。 |
| 3. 统一保护性暂停与续办 | 在 `task.py` 和现有图路由复用 `interrupt`，区分角色片段、累计预算、供应商失败和通用上下文保护。按需更新 CLI 与 Studio 的状态展示与恢复入口。沿用原账本，将“同一次尝试已持有预留”“余量不足”“端点超界”等诊断分开。 | 中断前后的 `work_id` 和资源账本可比；并行竞争最多用掉现有额度；重试、未知回执、重放和重启不得重复发送同一尝试。已提交成果不重发，已过时引用不能充当验收证据。角色片段耗尽后同一任务能续办，有效资源仍受硬边界保护。分别验证 CLI 与 Studio，覆盖旧检查点兼容及 Reviewer、并行、权限、上下文回归。 |
| 4. 接入实际 Layout 观测 | Layout 工具和 Reviewer 在应用层提供候选版本、相同来源下的可比检查及问题详情。先用现有面积测试与几何替身校验适配；取得真实几何后再测策略调整。 | 连续三个可比版本保留同一缺陷时产生一次可追溯提示。改善、换基准、新候选验证、只有一次复验时给出恰当状态。真实验收须覆盖至少一段有效探索和一段成功调用但修复无进展，核对 Layout 收到反馈后的行动与最终专业证据。 |

第 1 步可以先完成并取得独立评估结果，第 2、3 步可分别验收。是否上线内部自动续片，取决于服务商上界、重复发送保护和真实长任务回归。真实模型阶段可沿用专项已有县医院和 34→35 实例两项隔离用例的 **140,000 / 100,000 Token** 上限，但须先核实端点硬限制和获得运行授权。县医院核对 7 条引用和 1,567 m²；交付切片核对任务书第 2 版、623 m²、拓扑第 6 版及 35 个实例，并检查避免重复发布。若将来测试阈值和上下文优化的各自收益，应固定模型供应商、参数、输入版本和索引代次，分别报告任务完成与引用正确性、反馈后策略变化、误报、检测延迟、每任务净 Token、保留预留、工具执行次数和墙钟时间。真实 Layout 用例应独立计量。 [专项真实复验条件](MediPlan%20后端执行效率优化阶段验收.md) · [冻结用例](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/recheck-inputs-verified/cases.json)

## 附录　离线统计复查

从 `z-MediPlanAgent` 读取归档。`checkpoint_index` 使用可信本机项目数据库的只读连接。计算时按事件原顺序处理每组。严格相邻计数仅合并紧邻的同指纹发布失败。较宽同参计数在同一执行组内查询已见指纹，成功写入或成功 `read_state` 时清空已见集合。同类前置条件的第三次提示实验按工具、错误码与目标版本对计数，在成功写入、成功 `read_state` 或成功 `read_brief_draft` 后重置。历史判断使用简化版本代理，报告第 3 节给出的线上规则要求更严格的依赖当前性。复查代码只打印聚合结果。

```python
from collections import Counter, defaultdict
import json
from pathlib import Path
from experiments.backend_execution_audit import checkpoint_index, signature

root = Path("workspace/acceptance/joint-stability-20261210")
for scenario in sorted(root.glob("*/scenario.json")):
    calls, _ = checkpoint_index(scenario.parent)
    for journal in sorted(scenario.parent.glob("*/events.jsonl")):
        groups = defaultdict(list)
        for line in journal.read_text(encoding="utf-8").splitlines():
            if line.startswith('{"kind"'):
                event = json.loads(line)
                if event["kind"] == "tool_result" and event["agent"] == "analyst":
                    groups[event["task_id"], event.get("turn_id")].append(event["receipt"])
        totals = Counter()
        for receipts in groups.values():
            previous, seen, family = None, set(), Counter()
            for receipt in receipts:
                name = receipt["tool"]
                error = receipt.get("error", {}).get("code")
                if name == "publish_design_brief":
                    totals["attempts"] += 1
                if name == "publish_design_brief" and error == "invalid_issue_response":
                    args = calls[receipt["call_id"]]
                    key = name, error, args["expected_revision"], args["draft_revision"]
                    fingerprint = (*key, signature(args))
                    totals["failures"] += 1
                    totals["adjacent"] += fingerprint == previous
                    totals["recurring"] += fingerprint in seen
                    seen.add(fingerprint)
                    family[key] += 1
                    totals["family_third"] += family[key] == 3
                    previous = fingerprint
                else:
                    previous = None
                    data = receipt.get("data") or {}
                    write = isinstance(data, dict) and {"key", "revision"} <= data.keys()
                    if receipt["ok"] and (write or name == "read_state"):
                        seen.clear()
                    if receipt["ok"] and (write or name in {"read_state", "read_brief_draft"}):
                        family.clear()
        if totals["attempts"]:
            print(journal.parent.relative_to(root), dict(totals))
```

历史 Trace 的云端复查沿用 `experiments.backend_execution_audit.verify_cloud`。可将现有 `metrics.json` 中的 `stages` 读入内存后运行该函数，检查每段节点数、任务对应、父子关联、用量及正文隐藏。运行需要项目已有的 LangSmith 授权，查询本身不触发模型或设计工具。 [审计脚本](../../z-MediPlanAgent/experiments/backend_execution_audit.py#L129) · [归档指标](../../z-MediPlanAgent/workspace/acceptance/backend-execution-audit-20261210/metrics.json)
