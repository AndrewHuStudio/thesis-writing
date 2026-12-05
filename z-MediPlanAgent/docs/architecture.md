# MediPlan V2 第一阶段架构与验收

## 模块职责

| 模块 | 核心职责 |
| --- | --- |
| `core/` | 通用智能体运行、状态管理、任务委派、工具执行和回执。 |
| `agents/` | Lead、Analyst、Topology、Layout 和 Reviewer 的角色、能力与权限定义。 |
| `prompts/` | 与角色同名的 Markdown 提示词。`runtime.md` 提供共用运行规则。 |
| `tools/` | 专业计算和实际操作。目前 `area.py` 提供净面积核算。 |
| `mediplan.py` | 加载提示词、注册角色和已接入的工具、组装运行图。CLI 与 Studio 共用该入口。 |

## 角色注册与委派

`mediplan.py` 注册 Lead、Analyst、Topology、Layout 和 Reviewer。Lead 是运行入口，其 `delegates` 名单当前授予 Reviewer 委派权限。Analyst、Topology 和 Layout 的专业能力待接入。

启用新委派对象时，先配置专业工具和共享状态权限，注册可写入或发布的成果及其校验结构，并指定已注册的专业任务完成标准。随后在调用方的 `delegates` 中授予权限。Core 在组装时校验名单中的每个目标。配置缺失会明确报错，校验通过后从同一名单生成工具选项与 LangGraph 子图。

`delegate_parallel` 用 LangGraph `Send` 调度两到三个独立任务，按委派顺序汇总回执。角色通过 `parallel_tools` 声明并行子图可用的只读专业工具，写入和发布走原有单任务委派。当前入口可并行核验主清单和备选清单，合并时保留各任务自己的状态、编号和证据。并行子图达到自身步数上限时，Lead 会收到该分支的状态。

## 执行与恢复

```mermaid
flowchart LR
    user[用户目标与任务类型] --> lead[Lead 模型节点]
    lead -->|读取状态或执行工具| run[权限和参数校验]
    run -->|实际回执| lead
    lead -->|模型选定委派| child[Reviewer 方案审查子图]
    child -->|专业回执| lead
    lead -->|必需资料缺失或可恢复失败| wait[LangGraph interrupt]
    wait -->|继续原线程| lead
    lead -->|申请完成| gate[完成标准校验]
    gate -->|证据缺失或过期| lead
    gate -->|通过| done[交付状态]
    lead -->|受阻| done
```

- `core/runtime.py` 构建 `StateGraph`。父图按模型工具调用动态路由。审查由同一个构图入口生成独立子图。工具结果写入原始历史，`core/context.py` 在模型调用前准备活跃上下文。每个模型回复最多执行一个调用，写操作需通过工具和键权限校验。
- `core/model.py` 将 APIYI 的 SSE 文字增量送到 LangGraph 自定义事件，重建函数调用并等待完整结束标记。连接错误只在尚未发出可见文本时自动重试一次。无完整结束的工具请求不会执行。
- CLI 使用 LangGraph 的 SQLite Checkpointer 和同步持久化。普通完成后可在同一线程发起后续委托，资料不足则由 `interrupt` 保存等待点并用 `Command(resume=...)` 继续。每一阶段有模型步数与上下文上限。已中断任务必须完成原节点后再改目标。
- `core/store.py` 保存可跨线程访问的项目产物。写入比较期望版本，幂等操作记录和状态在同一个 SQLite 事务提交。图节点恢复时重放同一写操作可取回已有修订。每个 CLI 项目使用一个 SQLite 文件，项目存储与 LangGraph 检查点各有职责。Studio 使用本地 Agent Server 提供的线程运行机制。
- `mediplan.py` 按共享键注册专业模块提供的 `Artifact`。Core 在组装时检查每个可写键都有 JSON Schema，在工具定义中向模型公开结构。写入时先核对权限和目标修订，再在同一个 SQLite 事务内校验结构、执行专业校验并提交。专业校验接收事务内的只读查询函数。校验失败返回 `invalid_artifact`，模型可以据此修正，同一目标修订仍可使用。CLI 的 `seed` 是初始资料导入入口，可录入待审查的原始清单。
- 面积模块要求 `area_memo` 提供 `source`、`source_revision` 和 `net_m2`，支持可选的 `evidence`。它复用 Reviewer 面积工具的核算逻辑，要求来源为当前完整清单且净面积与核算值一致。历史项目记录保持可读。复用旧格式或来源已更新的备忘前，Lead 应重新委派核算。
- `core/completion.py` 定义 `CompletionStandard`。标准提供范围结构、面向模型的说明和确定性检查函数。函数接收可信任务范围、运行时记录的工具回执和当前状态查询函数，可返回具体缺项或结构化结论。新目标从调用方取得类型和范围，清空上一目标的回执。中断恢复沿用当前目标的证据，并重新比对当前版本。
- `finish(completed)` 在终止前检查所选标准。检查失败返回 `completion_unverified`，图继续交由模型决策。普通对话可以直接完成。只读查询核对目标键的当前版本回执。缺少任务类型时，调用方需要补充类型和范围才能完成。Reviewer 子图的类型由角色注册，委派参数提供要审查的清单范围。
- `agents/area_completion.py` 注册面积审查和交付标准。审查核对范围内各清单的当前版本，可以完成审查并报告清单有问题或输入不全。交付核对本轮实际保存的备忘、允许的来源和当前版本。审查和交付的结构化结论随成功回执返回。模型负责选择工具、核算路径和备选清单。
- `prompts/` 为统一提示词目录。`agents/reviewer.py` 声明 Reviewer 的专业职责、提示词和权限，Lead 委派并汇总审查证据，`tools/area.py` 独立执行净面积核算。Reviewer 可用 `check_area` 只读审查，或用 `publish_area_review` 发布完整报告。规范审查、拓扑检查、几何校验和流线分析后续也在该角色下扩展。需求分析、空间拓扑和生成的提示稿留作后续接入参考。

## 上下文管理

- 活跃上下文包含角色提示词、当前任务完成标准、工作记录和近期完整交互。Core 按 UTF-8 序列化后的 `messages` 与 `tools` 体积计量。超过 144,000 字节时，先精简较早的大型成果读取回执，保留键、版本及适用的分页位置。体积仍超出时，优先保留近期完整交互及与任务范围中的成果键有关的交互。范围没有成果键时，以当前任务近期读取或发布的成果为线索。旧交互压缩为回执、进度摘录与版本引用。当前目标、最近的用户消息和未被工作记录完整引用的当前任务用户输入保留原文。
- 入口智能体用 `record_context` 保存已确认的需求、设计决策与待办。需求必须能在用户消息中找到原文，运行时附上消息编号。同线程恢复时保留工作记录，同一设计对话接受新任务时沿用已确认的需求和已有决策，待办从新任务重新建立。子图使用独立上下文，专业完成校验只读取实际执行证据。
- 共享设计状态沿用项目库的版本化成果。智能体通过权限受控的 `read_state` 和 `read_artifact` 核对当前版本与明细。压缩记录中的版本是历史引用，项目库仍只提供每个键的当前版本。
- 原始消息、工具回执和完成证据继续写入 LangGraph 状态及检查点。任务完成校验读取原始证据。模型调用所用摘录从当前线程的原始记录生成，子图有独立的消息上下文。恢复中断的任务会保留原任务的用户条件与证据。
- 整理后的 `messages` 和 `tools` 超过 192,000 字节时停止调用模型并报告 `blocked`。该值是本地字节保护，模型服务还有独立的 Token 窗口。默认每轮 14 步，入口达到步数上限时保存等待点，恢复后获得新的单轮额度。单次工具结果 48,000 字节和工具调用参数 24,000 字符的限制分别生效。`context_prepared` 事件与模型 Trace 记录原始请求体积、发送体积和压缩计数。完整历史会继续占用检查点存储空间。

## 专业成果交接

- 专业模块可把发布工具绑定到已注册成果键。获得该工具授权的智能体提交来源版本和目标的期望版本，程序生成成果并在 SQLite 写事务内校验和保存。发布函数使用事务内的只读查询，适用于确定性的本地计算。工具回执只有目标键与实际保存版本。原操作重放返回首次保存的版本，无需重新生成。
- 子图仍通过 `result` 返回文字摘要。Core 从子图的真实写入回执生成交接字段 `artifacts`，接收方只会收到它有权读取的键。带有成果发布的交接使用版本引用传递明细。只读审查可以继续返回简明的结构化审查结论。
- `read_state` 保留小值的原有格式，发布成果和超过预算的大值返回引用。`read_artifact` 按键和版本读取，使用 `path` 定位嵌套对象、数组或文本，再使用 `offset`、`limit` 和回执的 `next_offset` 分页。单个大条目返回 `expand`，调用方可以按条目的键或索引继续下钻。分页限制模型收到的字节数，SQLite 仍按整条 JSON 值读取。
- SQLite 在写入事务中保存成果快照、精确的来源版本和幂等回执。已接入依赖的成果为面积备忘和面积报告。上游产生新版本时，运行时沿依赖链将旧的下游成果标为 `stale`，当前读取会报告失效，重新生成时要求来源版本有效。`read_artifact` 默认读取当前有效版本，显式传入 `historical: true` 可读取可用的旧快照、依赖和失效状态。历史查询用于比较，完成校验使用当前有效版本的专业证据。
- 项目库从 V2 表迁移时保存当时仍存在的版本，并从有效的成果数据恢复已知依赖。此前已覆盖的版本只能利用已有外部副本恢复。所有通过升级后写入的版本均保留快照。

## 专业反馈与复验

- Reviewer 完成核验后，Core 在交接回执里传递 `feedback` 和适用的 `revisions`。反馈包含稳定的问题编号、来源角色、受影响对象、成果版本、严重程度、建议处理角色、状态，以及实际工具调用标识。大量缺项的明细仍从报告按需读取。Lead 根据已授权工具决定后续步骤。
- 检查当前清单时，对照同一来源此前两个不同版本的已发布报告。复验区分问题解决、缺项减少、内容变化和未改善。相同问题连续两个修订版本均无改善时标记 `stalled`，Lead 据此换策略或报告仍待解决的约束。重复发布同一来源版本只计一次。清单版本改变后，旧报告在等待新一轮 Reviewer 核验期间处于失效状态。
- 这条流程使用真实面积检查。需求清单的修订来自有权限的项目写入，Reviewer 负责独立复验。Analyst、Topology、Layout 的专业规则及 GCN、Rhino 工具接入属于后续阶段。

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

模型和工具 span 从当前图状态设置各自的追踪上下文。父子 span 共享 `thread_id`，子任务的 `task_id` 与 `agent` 取自实际执行状态，`parent_task_id` 指向上一级任务。每次申请完成时，`finish` 下的 `validate_completion` span 记录任务类型、证据数量和校验结果。合成验收可以回读拒绝原因和结构化结论。

## 验收记录

四项协同机制的面积审查流程通过 41 项本地测试，覆盖并行分支重叠与部分失败、跨角色反馈、历史版本回读、依赖级联失效和拒绝循环依赖，以及连续两轮修订无改善后标记 `stalled`。使用合成资料与 `gpt-6.1-sol` 实跑两个 Reviewer 子任务，LangSmith 显示模型调用重叠。主清单返回 A-01 缺项，备选清单核算为 65 m²。提交主清单第 2 版后，旧报告标为失效，Reviewer 重查并发布新报告，确认净面积 50 m²、未解决问题由 1 项降为 0 项。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，并分别验证历史第 1 版和当前第 2 版读取。[并行审查 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/93967e95-6ba5-4737-a748-2da482a1107a/run/93967e95-6ba5-4737-a748-2da482a1107a?start_time=2026-12-05+16%3A10%3A23.661325%2B00%3A00) [独立复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/44f14c2c-cf29-446d-a8f7-999de01de097/run/44f14c2c-cf29-446d-a8f7-999de01de097?start_time=2026-12-05+16%3A11%3A07.102627%2B00%3A00)

单对话工作记录与相关性选择通过 35 项本地测试。测试覆盖工作记录的原文校验、任务暂停与恢复、同线程后续任务继承设计决策、线程隔离，以及压缩时优先保留与任务范围匹配的较早成果。`gpt-6.1-sol` 使用合成资料续跑时，模型请求从 274,553 字节降至 111,714 字节。模型沿用北侧入口要求，读取合成清单、更新工作记录并清空已完成待办，通过完成校验。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，保存了用户确认的原文并读取清单第 1 版。[单对话续跑 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/4ee48f66-35d3-4552-a9d4-517a1833d1a6/run/4ee48f66-35d3-4552-a9d4-517a1833d1a6?start_time=2026-12-05+15%3A33%3A12.204129%2B00%3A00)

上下文管理通过 33 项本地测试，覆盖大型成果回执精简、长历史压缩后从 SQLite 恢复、原始回执参与完成校验，以及必要上下文超过上限时的保护。使用合成空间清单和 `gpt-6.1-sol` 续跑时，模型请求从 225,706 字节降至 118,968 字节，收拢了 10 条旧消息并通过完成校验。隔离的 Studio `/ok` 和 `/runs/wait` 返回 HTTP 200，读取了合成清单第 1 版。[上下文压缩续跑 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/6f70c034-04f3-4d2a-b243-1651af923163/run/6f70c034-04f3-4d2a-b243-1651af923163?start_time=2026-12-05+15%3A07%3A59.501309%2B00%3A00)

角色注册与委派分离后，30 项本地测试通过。已注册但未授权的三个角色在委派调用中均被拒绝，能力齐备的角色仍需显式授权。LangSmith 回读 43 个 span，确认真实 CLI 运行中 Lead 的委派选项仅含 Reviewer，Reviewer 核实备选清单净面积为 62.5 m²。Studio 的 `/runs/wait` 返回 HTTP 200 并完成项目资料查询。[角色注册与委派复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/256dcd2b-5334-44d8-8ee3-74cbe2981929/run/256dcd2b-5334-44d8-8ee3-74cbe2981929?start_time=2026-12-05+14%3A44%3A42.474917%2B00%3A00)

同轮 Studio 验收完成了主清单审查。Reviewer 发布了报告第 1 版，Lead 按成果引用读取了重复编号问题，来源清单仍为第 1 版。

角色提示词调整后，27 项本地测试通过。真实 CLI 运行中，Lead 按用户授权委派 Reviewer 审查合成主清单，发现重复编号后委派核验备选，保存了备选第 1 版的 62.5 m²。LangSmith 回读 82 个 span，确认 Reviewer 执行只读核算，Lead 使用通用写入工具保存成果。Analyst、Topology、Layout 分别用合成情境检查了需求推导、候选关系调整和几何修复建议，三项为提示词情境复验。[角色提示词调整 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/0ed8e065-18f2-429d-83dc-7cf91dd49a97/run/0ed8e065-18f2-429d-83dc-7cf91dd49a97?start_time=2026-12-05+14%3A37%3A22.447766%2B00%3A00)

成果引用交接通过 27 项本地测试。真实模型使用 900 条合成缺项发布了 67,652 字节的审查报告。LangSmith 回读 67 个 span，Lead 的交接数据为 534 字节，随后按同一版本读取了两条明细。Studio 的 `/runs/wait` 返回 HTTP 200，发布并读取了含重复编号问题的报告第 1 版。[成果引用与分页 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/9fc6a0e6-2bde-4d02-b174-b65b26616292/run/9fc6a0e6-2bde-4d02-b174-b65b26616292?start_time=2026-12-05+14%3A25%3A11.189958%2B00%3A00)

任务完成校验使用合成清单进行了真实模型复验。Lead 没有写入备忘时申请完成，收到 `completion_unverified`。Reviewer 核实备选清单第 1 版为 62.5 m²，Lead 保存第 1 版面积备忘后重新申请完成。LangSmith 回读了 56 个 span，核对了 Lead 初次拒绝、Reviewer 校验通过、Lead 交付通过三个完成校验节点。Studio 的 `/runs/wait` 也完成了只审查主清单的任务，返回 `issues_found` 和重复编号 `A-01`，项目库没有写入面积备忘。[任务完成校验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/33e8a441-dacc-4baa-a003-579424bc15dd/run/33e8a441-dacc-4baa-a003-579424bc15dd?start_time=2026-12-05+14%3A07%3A23.204810%2B00%3A00)

本地 Studio 的 `/ok` 和 `/runs/wait` 返回 HTTP 200。真实模型通过 Studio 保存了合成备选清单的 62.5 m²，并附带了可选的 `evidence`。省略该字段的有效写入由本地脚本化图测试覆盖。

共享成果校验复验通过 14 项本地测试。真实模型委派 Reviewer 核实合成备选清单第 1 版为 62.5 m²，随后提交故意填错的 61 m²，收到 `invalid_artifact`。Lead 按回执修正后用同一个期望版本 0 提交成功。回读 SQLite 检查点确认两次回执，项目库只有一次持久化写入，保存的是 62.5 m² 的第 1 版备忘。[共享成果校验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/cabad98d-9af5-45e4-83bd-ecb18eff254f/run/cabad98d-9af5-45e4-83bd-ecb18eff254f?start_time=2026-12-05+13%3A59%3A19.572290%2B00%3A00)

角色归属追踪复验共通过 12 项本地测试。真实运行核实备选清单第 1 版净面积 62.50 m²。LangSmith 回读了 41 个 span，两个角色共 6 次模型调用、6,386 Token。`delegate` 标记为 `lead`，`check_area` 标记为 `reviewer`，会话与父子任务 ID 均已核对。Studio 重启后完成真实只读查询。[角色归属复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/c36b111c-bf0e-4fdc-8abe-4569d1d9c7af/run/c36b111c-bf0e-4fdc-8abe-4569d1d9c7af)

目录与组装入口调整后，11 项本地测试通过。CLI 通过 `mediplan.py` 委派 Reviewer，核实备选清单第 1 版总净面积 62.50 m²。本地 Studio 重新加载同一组装入口后完成只读查询。[组装入口复验 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/1696197f-ddd1-4ccf-97f8-548897fd47af/run/1696197f-ddd1-4ccf-97f8-548897fd47af)

首次验收使用 `area_review` 作为临时运行标识，其提示词已是方案审查。现行角色标识为 `reviewer`，历史 Trace 和回执保留原标识。

角色归位后，10 项本地测试通过。真实复验中，Lead 两次委派同一个 Reviewer 角色，Reviewer 分别检出主表的重复编号、核实备选第 1 版的 62.5 m²，Lead 保存成果。首次验收的已完成任务也能在新图下按原任务 ID 复用成果。本地 Studio 已载入 `specialist_reviewer` 节点并完成一次真实只读查询。该历史 Trace 的工具 span 继承了根追踪的 `agent=lead`，用 `reviewer` 子图的调用层级可定位两次 `check_area`。[Reviewer 真实委派 Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/fa5f0367-0aea-411b-8746-ffb5cd413327/run/fa5f0367-0aea-411b-8746-ffb5cd413327?start_time=2026-12-05+13%3A33%3A07.618830%2B00%3A00)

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

本机的合成验收项目库为 `workspace/acceptance/live.sqlite3`、`workspace/acceptance/missing.sqlite3`。Studio 项目状态库为 `workspace/state/studio.sqlite3`，调试线程保存在同目录的 `.langgraph_api/`。这些数据库均由 Git 忽略。CLI 正常任务建议由单个进程推进同一线程。共享产物的修订检查可拒绝来自其他任务的过期写入。

## 第一阶段范围

真实调用只覆盖净面积审查这项专业能力。完整需求分析、GCN、拓扑、几何生成、Rhino、前端及发布验收属于后续阶段。Lead 可写入面积备忘，Reviewer 可通过专用工具发布面积审查报告。专业模块核验成果的来源、版本与计算结果，备忘里的补充说明由模型整理。高风险写入、项目用户隔离和生产服务需要后续独立设计和验证。
