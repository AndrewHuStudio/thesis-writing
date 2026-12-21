# Topology 03-B 多模型辅助空间拓扑设计验收

**2026-12-08 阶段结论。保留 Frequency 作为 Topology 的默认候选方法，候选读取由 Topology 按任务决定。** 原定 16 次运行有 15 次完成并通过独立交接核验。成功交付的四组拓扑在本轮规则上未出现质量分差。Frequency 在基层案例的候选更贴近任务书。综合案例中，Agent Only 达到同样的交付标准，MLP 提供的相关候选更多，但也带来应避免的直通建议。本轮支持保留可跳过的预测能力，扩大默认使用范围需要更多案例证据。

## 实验设计

本阶段比较同一 Topology 智能体在四种候选供给条件下的表现。Agent Only 读取空包，Frequency、MLP 和 GCN 三组分别读取同一任务书、同一语义输入和同一候选预算产生的冻结模型候选。候选工具向智能体提供实例对，模型名、分数、屏蔽条目和指纹单独归档。两份任务书均为合成的单层门诊，面积和运营要求只适用于本次案例。

| 案例 | 房间类型条目 | 房间实例 | 功能组织 | 原始候选预算 |
| --- | ---: | ---: | --- | ---: |
| 基层全科门诊 | 8 | 9 | 单患者入口，挂号、候诊、全科诊察、处置及公共配套 | 9 |
| 多组团综合门诊 | 18 | 21 | 患者、医护兼洁供、污物三个出入接口，含多个诊察和处置实例、独立检查候诊及门诊取药 | 21 |

每个案例每组独立运行两次，共 16 个预排运行。每次从同一案例的任务书第 1 版复制 SQLite 基线，使用独立 checkpoint 和任务 ID。四组使用 APIYI `gpt-6.1-sol`、相同角色和工具权限、相同用户指令、单次最多 9,000 个输出 Token、60 个共享模型步骤和同一 Topology 完成标准，均要求实例级几何交接。语言模型接口未设置随机种子，运行顺序按重复批次使用 `20261208` 固定打乱，本批并发上限为 8。冻结预测使用仓库既有 `20261207` 检查点。每案例对每种预测方法执行一次真实 CPU 推理，两个重复共享相同候选包。候选筛选沿用 03-A 规则并保留原预算，筛掉的候选不补位。语义分类预先固定，因此本试验衡量给定语义下候选对设计的影响。 [实验入口](../../z-MediPlanAgent/experiments/topology03b.py) · [案例与规则](../../z-MediPlanAgent/experiments/topology03b_cases.py) · [冻结推理](../../z-MediPlanAgent/tools/topology_gcn.py)

## 独立评价

独立程序读取当前正式拓扑、任务书和开跑前固定的案例规则，逐条保存对象及检查结果。评价以确有发布的实例关系和流线为依据，搭配 Core 自带的几何交接回执。专业规则采用任务书约定，并参考美国退伍军人事务部设计指南中的公共与临床分区、医护工作区、候诊和非公共流线组织。洁污转运的具体指定路径来自本次合成任务。评价范围限于拓扑设计。 [VA Interior Design Manual](https://www.cfm.va.gov/til/dManual/dmID.pdf#page=34) · [VA Urgent Care Design Guide](https://cfm.va.gov/cfm/til/dGuide/dgUrgCare.pdf#page=35) · [独立评分程序](../../z-MediPlanAgent/experiments/topology03b_review.py)

| 评价维度 | 判定依据 |
| --- | --- |
| 功能完整性 | 逐项核对房间数量与组团归属 |
| 空间关系合理性 | 在固定的期望联系和应避免的直通集合上检查，如卫生间从公共走廊到达、候诊服务处置、医护与洁供避免借用污物走廊 |
| 硬约束 | 对已确认的直通与禁止直通逐对核验，多间同类空间按各实例核验覆盖 |
| 指定入口可达性 | 从相应患者入口、医护入口或污物出口搜索路径，只允许该流线域的入口、走廊和候诊充当中间节点 |
| 流线组织 | 核对正式实例流线的类型、方向、规定途经空间及全部目标实例。综合门诊另检查检查、取药、医护、洁供和污物转运 |
| 实例拓扑完整性 | 检查实例计划存在、每个实例具有通行关系，以及每条概念直通已落实为实例直通 |
| 几何交接 | 并列记录系统 `ready` 与通过功能、硬约束、指定入口和流线四项核验的 `ready` |
| 执行成本 | 记录模型调用和 Token、工具调用、错误、端到端耗时，以及单独的候选准备耗时 |

默认方法优先考虑跨案例的独立交接成功率，其次比较关键遗漏和空间组织，再结合执行成本与稳定性。完整性百分比可辅助定位问题，不能抵销某个硬约束或指定入口失效。案例数和重复数面向工程选型，样本规模只支持描述性比较。候选与最终边重合只能说明一致，设计可能独立生成相同边。

## 候选质量

用同一病例规则检查筛选后的实例对。任务书要求直通、期望直通及指定路线相邻节点记为「有依据」，评分规则列出的应避免直通记为「应避免」。其余候选由智能体结合任务判断。数量以实例对计，两个重复共用一份预测包。

| 案例 | 方法 | 原始候选 | 禁止直通拦截 | 保留 | 有依据 | 应避免 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 基层全科 | Frequency | 9 | 2 | 7 | 5 | 0 |
| 基层全科 | MLP | 9 | 2 | 7 | 4 | 0 |
| 基层全科 | GCN | 9 | 0 | 9 | 4 | 1 |
| 综合门诊 | Frequency | 21 | 6 | 15 | 0 | 0 |
| 综合门诊 | MLP | 21 | 3 | 18 | 6 | 2 |
| 综合门诊 | GCN | 21 | 0 | 21 | 3 | 2 |

基层案例中，Frequency 提供了最多有依据的候选。综合案例中，MLP 对本案任务的覆盖更好，同时和 GCN 一样提出了检查候诊直通医护或污物走廊的关系。这些边未命中任务书中已结构化的禁止直通，因此仍出现在预测包里。Frequency 在综合案例中保留的 15 条候选均未命中正向评价范围，说明简单案例的候选表现不能外推到多入口和多流线任务。 [基层预测回执](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/predictions.json) · [综合预测回执](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/predictions.json)

## 正式拓扑与执行成本

| 组别 | 基层独立交接 | 综合独立交接 | 预排成功数 | 成功耗时中位数 | 成功 Token 中位数 | 成功工具调用中位数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Agent Only | 2/2 | 2/2 | 4/4 | 386 秒 | 319,224 | 22 |
| Frequency + Agent | 1/2 | 2/2 | 3/4 | 317 秒 | 276,149 | 21 |
| MLP + Agent | 2/2 | 2/2 | 4/4 | 518 秒 | 302,280 | 23 |
| GCN + Agent | 2/2 | 2/2 | 4/4 | 443 秒 | 296,220 | 21.5 |

15 份成功成果的系统几何交接状态均为 `ready`。基层每份成果通过功能 8/8、硬约束 8/8、专业关系 6/6、指定入口 9/9、流线 2/2、实例检查 17/17。综合每份成果通过功能 18/18、硬约束 19/19、专业关系 12/12、指定入口 21/21、流线 8/8、实例检查 37/37。四组的发布和修订均经过真实工具校验，明确任务书与严格交付门槛使成功成果集中在满分，现有量表无法区分这些成果在更开放任务中的专业水准。

基层 Frequency 第 2 次在 Lead 读取任务书后发生模型连接中断，未委派、未读候选、未发布拓扑，保留为失败，耗时 92.396 秒并记录 7,945 Token。同一案例和协议的独立补测成功交付，在 323.6 秒内发布第 2 版并通过全部评分项。综合 MLP 第 2 次在首次成功发布前读取候选两次，中间发生两次发布校验失败。按预排分组保留该成果。只比较遵循候选读取要求的成功运行，仍未出现专业评分差异。成本列只统计预排成功运行，失败和补测单列。15 次预排成功运行的 334 次成功模型调用均带 Token 回执。端到端耗时包含模型等待、自动重试和工具执行，候选包预计算另计。组间耗时还受网络与并发影响。

## 选型建议

- **Frequency 作为默认候选方法**。它在基层提供 5 条有依据的候选，这 5 条均和正式拓扑重合。预排成功运行耗时和 Token 中位数均为四组最低，但仅有 3 次成功且综合案例用量有明显波动。综合两次交付的最终实例边均与 Frequency 的 15 条保留候选零重合。可在简单单入口任务优先参考 Frequency，复杂任务按候选与项目流线的匹配程度决定是否采用。
- **Agent Only 作为明确的回退路径**。两类任务均有 2 次交付通过，说明要求清楚、组团边界明确时，可依据任务书完成设计。综合门诊的两次成功也为候选稀疏、推理不可用或建议与流线冲突的情况提供了直接证据。
- **MLP 用于需要对照候选的综合任务**。综合每次交付均与候选中的 6 条有依据关系重合。它也提出了 2 条应避免的关系，两次都没有进入正式拓扑。保留为可选方法，候选须经过项目级入口、流线和分区检查。本轮未观察到交付质量增益。
- **GCN 保留为研究对照**。四次都交付通过，综合每次交付与其 3 条有依据候选重合。它没有在本轮展现出超过 MLP 的综合候选覆盖，也提出了同样的两条应避免直通。第三章的独立测试和多种子评估仍适用，它们衡量的是预测本身的表现。

Topology 结项时，建议把指定入口可达性与全部目标实例的流线覆盖纳入发布前检查。更开放的后续对照可降低任务书对具体边的预设程度，并采用盲审复核多种可行组织。当前结论适用于两份合成单层门诊及冻结模型输入，几何范围止于实例级交接。

## 运行证据与复现

实验沿用现有 Core、LangGraph 和 LangSmith `MediPlan-V2` 项目。根追踪继承实验、案例、预测方法、模型、重复编号及候选输入指纹。Core 继续记录根任务、专业子任务、工具和模型跨度，独立评分作为相同根任务下的跨度，以汇总分和拓扑版本关联本地逐项证据。云端沿用隐藏设计正文的策略，并保留用量及实验元数据。 [追踪入口](../../z-MediPlanAgent/core/observability.py) · [云端与本地核对程序](../../z-MediPlanAgent/experiments/topology03b_audit.py)

云端复查覆盖全部 17 条根追踪及其 2,302 个跨度。实验根元数据、父子链、正文隐藏策略和独立评分汇总均通过核对。记录含 19 个委派工具跨度、42 个发布工具跨度及 32 个完成验证跨度，尝试和失败保留在各自的追踪中。本批围绕 Lead 与 Topology 的原始设计任务开展，专业问题反馈与任务续办的已验收行为见此前的独立案例。 [云端核对结果](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/audit-verified.json) · [协作和续办验收](../archive/acceptance.md)

每份案例目录包含 `brief.json`、`input.json`、`rubric.json`、`predictions.json` 和基线数据库。每次运行目录保存独立 SQLite、工具事件 `events.jsonl`、任务状态与最终正式拓扑 `result.json`、逐项评分 `evaluation.json`，以及带 LangSmith 运行 ID 和链接的追踪文件。运行产物位于 Git 忽略的本机工作区。 [实验协议及文件指纹](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/protocol.json) · [基层全科任务书](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/brief.json) · [综合门诊任务书](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/brief.json)

| 案例 | 组别 | 运行 | 成果 | Token | 工具调用 | 秒 | 证据 |
| --- | --- | ---: | --- | ---: | ---: | ---: | --- |
| 基层 | Agent Only | 1 | v2 | 265,891 | 22 | 298.3 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/ca1dda77-72ba-4481-a4f7-cf21124b53eb/run/ca1dda77-72ba-4481-a4f7-cf21124b53eb?start_time=2026-12-08+13%3A49%3A47.872802%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/agent-only/run-01/evaluation.json) |
| 基层 | Agent Only | 2 | v2 | 281,714 | 22 | 380.9 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/3cb0044d-24c7-4117-acb0-eb206c5e9c0a/run/3cb0044d-24c7-4117-acb0-eb206c5e9c0a?start_time=2026-12-08+13%3A55%3A02.829507%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/agent-only/run-02/evaluation.json) |
| 基层 | Frequency + Agent | 1 | v2 | 276,149 | 21 | 300.8 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/42e0054c-3ae8-4977-9e92-f95d3af09bde/run/42e0054c-3ae8-4977-9e92-f95d3af09bde?start_time=2026-12-08+13%3A49%3A48.881618%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/Frequency/run-01/evaluation.json) |
| 基层 | Frequency + Agent | 2 | 无成果 | 7,945 | 2 | 92.4 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/d3512ef1-2717-4aed-90e2-f4624a4b8129/run/d3512ef1-2717-4aed-90e2-f4624a4b8129?start_time=2026-12-08+13%3A58%3A22.806343%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/Frequency/run-02/evaluation.json) |
| 基层 | Frequency + Agent | 3 补测 | v2 | 305,396 | 21 | 323.6 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/8d7b9c84-1e1e-4c18-98d6-d038b9552ab1/run/8d7b9c84-1e1e-4c18-98d6-d038b9552ab1?start_time=2026-12-08+14%3A01%3A41.866898%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/Frequency/run-03/evaluation.json) |
| 基层 | MLP + Agent | 1 | v2 | 227,806 | 19 | 672.8 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/feb7c3d6-9015-4b56-99cf-bfddaf7045d7/run/feb7c3d6-9015-4b56-99cf-bfddaf7045d7?start_time=2026-12-08+13%3A49%3A47.374112%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/MLP/run-01/evaluation.json) |
| 基层 | MLP + Agent | 2 | v2 | 286,489 | 26 | 471.1 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/2b37f433-209a-4694-add0-eb090b10803b/run/2b37f433-209a-4694-add0-eb090b10803b?start_time=2026-12-08+13%3A56%3A10.700478%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/MLP/run-02/evaluation.json) |
| 基层 | GCN + Agent | 1 | v2 | 271,451 | 20 | 497.5 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/8651d7e4-c43d-4177-a32f-a97356b7eb41/run/8651d7e4-c43d-4177-a32f-a97356b7eb41?start_time=2026-12-08+13%3A49%3A47.904156%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/GCN/run-01/evaluation.json) |
| 基层 | GCN + Agent | 2 | v2 | 287,312 | 27 | 469.1 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/af9ca1be-e768-42c5-9519-792a8998a3d6/run/af9ca1be-e768-42c5-9519-792a8998a3d6?start_time=2026-12-08+13%3A55%3A16.846304%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/primary/GCN/run-02/evaluation.json) |
| 综合 | Agent Only | 1 | v2 | 356,734 | 21 | 397.8 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/a236c9c7-9225-48e8-b628-ecd70181c24d/run/a236c9c7-9225-48e8-b628-ecd70181c24d?start_time=2026-12-08+13%3A49%3A48.147495%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/agent-only/run-01/evaluation.json) |
| 综合 | Agent Only | 2 | v2 | 387,873 | 22 | 390.4 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/86528587-b936-450c-8769-408daa874b49/run/86528587-b936-450c-8769-408daa874b49?start_time=2026-12-08+13%3A57%3A05.223405%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/agent-only/run-02/evaluation.json) |
| 综合 | Frequency + Agent | 1 | v2 | 251,140 | 19 | 317.1 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/9be18967-4d6b-42b2-a69d-197daa6838f2/run/9be18967-4d6b-42b2-a69d-197daa6838f2?start_time=2026-12-08+13%3A49%3A47.652238%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/Frequency/run-01/evaluation.json) |
| 综合 | Frequency + Agent | 2 | v2 | 547,599 | 28 | 494.0 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/88d8947f-188e-4088-ae1d-eecd68105909/run/88d8947f-188e-4088-ae1d-eecd68105909?start_time=2026-12-08+13%3A56%3A58.974501%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/Frequency/run-02/evaluation.json) |
| 综合 | MLP + Agent | 1 | v2 | 328,137 | 21 | 362.5 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/05aba07b-e9fb-403f-9167-204411422851/run/05aba07b-e9fb-403f-9167-204411422851?start_time=2026-12-08+13%3A49%3A46.810050%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/MLP/run-01/evaluation.json) |
| 综合 | MLP + Agent | 2 | v2 | 318,071 | 25 | 563.9 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/30575bbc-067f-41fc-a827-7267dc63f630/run/30575bbc-067f-41fc-a827-7267dc63f630?start_time=2026-12-08+13%3A55%3A05.236599%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/MLP/run-02/evaluation.json) |
| 综合 | GCN + Agent | 1 | v2 | 305,127 | 18 | 416.9 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/4afa031d-f25d-4b3e-97ae-034567f67504/run/4afa031d-f25d-4b3e-97ae-034567f67504?start_time=2026-12-08+13%3A49%3A46.814965%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/GCN/run-01/evaluation.json) |
| 综合 | GCN + Agent | 2 | v2 | 372,363 | 23 | 329.1 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/44cec970-5b7d-49d6-a211-9d6c7d0de2c5/run/44cec970-5b7d-49d6-a211-9d6c7d0de2c5?start_time=2026-12-08+14%3A00%3A19.948165%2B00%3A00) · [评分](../../z-MediPlanAgent/workspace/acceptance/topology03b-20261208/multi/GCN/run-02/evaluation.json) |

在 `z-MediPlanAgent/` 使用新的验收目录复跑。运行依赖本机 APIYI、LangSmith 凭据和冻结推理环境。

```powershell
$trial = 'workspace/acceptance/topology03b-replay'
.\.venv\Scripts\python.exe -X utf8 experiments/topology03b.py prepare $trial
.\.venv\Scripts\python.exe -X utf8 experiments/topology03b.py batch $trial --workers 8
.\.venv\Scripts\python.exe -X utf8 experiments/topology03b_audit.py $trial "$trial/audit.json" --verify-langsmith
```

全量 Python 回归通过 120 项测试及 18 个子测试。新增检查复现错接入口和重复诊室缺失实例流线的误判。此次变更应用于本地 MediPlan V2 实验和通用追踪入口，Rhino 宿主与 Layout 几何生成未参与验收。 [独立评分回归](../../z-MediPlanAgent/tests/test_topology03b_review.py)
