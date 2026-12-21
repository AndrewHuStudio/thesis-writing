# Topology 04 空间拓扑智能体专业能力结项验收

**2026-12-08，Topology 的单层门诊拓扑专业能力通过本地 V2 验收。** 首轮四次任务和两次补测均从正常 CLI 交付了第 4 版 `ready` 拓扑。补测验证了从正式任务书自主分类、调用和判断真实预测结果，以及从 30 实例的开放任务书独立组织出 34 实例拓扑。指定入口、流线端点的实例覆盖及必需流线映射均已纳入正式验收。

## 正式能力与发布规则

Topology 基于正式任务书组织组团、功能联系、直接通行、禁止直通及医疗流线。程序校验房间覆盖、数量、依据引用、通行冲突、各段路径和实例关系。Topology 可以独立完成设计，也可按任务读取只读预测候选。延续 03-B 选型，Frequency 为默认候选方法，MLP 为可选方法，GCN 用于研究对照。采纳候选需要在当前任务书和方案组织中有依据，并经过同一套正式发布校验。 [拓扑成果契约](../../z-MediPlanAgent/docs/topology.md) · [03-B 选型](Topology03B阶段验收报告.md)

| 正式检查 | 第 4 版交接判定 |
| --- | --- |
| 指定入口覆盖 | 多入口网络的每个非入口概念节点均列入入口分配。单入口也可声明适用的指定路径，已声明的分配逐项检查。 |
| 指定入口可达性 | 目标的每个实例从该项允许的至少一个入口抵达。搜索只沿实例显式通行边，只有该项列出的中间节点可继续穿行。不同分配各自通过，允许各组团采用相互独立的入口网络。 |
| 流线实例覆盖 | 实例路径逐段对应概念流线和已发布通行边。每条流线两端的全部实例须由有效路径覆盖。允许用多条路径合并覆盖。仅服务某类房间的一部分时，可在保持任务书数量与身份的前提下拆分概念节点。 |
| 必需流线映射 | 每项正式任务书的必需流线要求要关联已发布流线。仅将要求登记为文字硬约束会阻塞交接，回执列出尚未落实的要求 ID。 |
| 交付与修订 | 概念成果可发布并保留具体阻塞项。要求几何交接的任务只有在当前发布成果为 `ready` 时才可完成。旧成果继续按历史版本回读，升级后重新执行本阶段的检查。 |

分配使用项目提供的入口、目标和允许通行节点，并引用该分配的专业依据。发布程序统一计算连通性、路径和阻塞项，规则不依赖案例房间名称或预设的医疗流程。软件可确认显式关系及适用路径的落实情况。需要专业判断的内容包括入口分类是否准确、洁污共享是否合法、适用规范、几何净宽和容量等。 [入口校验](../../z-MediPlanAgent/tools/topology_entrances.py) · [实例计划校验](../../z-MediPlanAgent/tools/topology_instance_plan.py)

## 真实运行与证据口径

从正常 `mediplan.py` CLI 发起 `topology` 任务，使用 APIYI `gpt-6.1-sol`、80 个共享模型步骤和标准工具注册，以 `require_geometry_ready` 要求实际交接。运行使用合成项目、独立 SQLite 及 `MediPlan-V2` 追踪，云端隐藏设计正文。验收指令要求交付当前成果，具体的专业工具、预测取舍与修订由智能体决定。 [验收脚本](../../z-MediPlanAgent/experiments/topology04.py)

| 案例 | 验收任务 |
| --- | --- |
| 基层全科门诊，9 个实例 | 从同版正式任务书解决单入口、候诊、诊室、处置及公共配套，发布可交接的实例网络。 |
| 多组团综合门诊，21 个实例 | 从同版正式任务书组织患者、医护兼洁供、污物等服务对象和多个出入接口，逐组落实指定路径。 |
| 双入口家庭医学门诊改造，11 个实例 | 复核既有错误相连的两个入口和漏列的诊室实例流线，按任务书局部修订并保留原房间身份。初始成果通过一般入口可达性，专属入口和实例流线检查阻塞交接。 |
| 双入口家庭医学门诊依据复验，11 个实例 | 保留正确的通行与实例路径，复核必需流线和已发布流线之间缺少的引用。初始阻塞仅来自未映射的正式流线要求。 |

双入口改造中，初版的所有实例均能从某个入口到达。新版规则指出两处指定入口范围错接，以及第二间诊室没有实例流线。Topology 在正常委派中读取旧版、登记三项问题、按任务书修正入口和流线并发布第 2 版。它随后核对新版并关闭三项问题。11 个实例 ID 全部保留，指定入口和三项病例流线均通过独立核验。 [初始成果与任务书](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/revision/input.json) · [修订及评分](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/revision/result.json) · [复验问题登记](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/revision/design-issues.json)

### 正常运行结果

| 案例 | 正式成果 | 指定入口实例通过数 | 案例实际流线通过数 | 执行 | 逐次证据 |
| --- | --- | ---: | ---: | --- | --- |
| 基层全科 | 第 2 版 `ready` | 9/9 | 2/2 | 23 次工具调用 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/ff13edf1-3f06-4a92-967f-152c62c12489/run/ff13edf1-3f06-4a92-967f-152c62c12489?start_time=2026-12-08+14%3A32%3A57.665153%2B00%3A00) · [成果与评分](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/primary/result.json) |
| 多组团综合 | 第 3 版 `ready` | 21/21 | 8/8 | 38 次工具调用 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/c211918a-ebcf-4c5b-840c-b970b831b544/run/c211918a-ebcf-4c5b-840c-b970b831b544?start_time=2026-12-08+14%3A32%3A58.207439%2B00%3A00) · [成果与评分](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/multi/result.json) |
| 双入口改造 | 第 2 版 `ready` | 11/11 | 3/3 | 27 次工具调用 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/f2c341e8-2f60-4715-80eb-5e0771cd6d34/run/f2c341e8-2f60-4715-80eb-5e0771cd6d34?start_time=2026-12-08+14%3A32%3A58.133290%2B00%3A00) · [成果与评分](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/revision/result.json) |
| 双入口依据复验 | 第 2 版 `ready` | 11/11 | 3/3 | 25 次工具调用 | [追踪](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/d4583075-ccee-4f8d-bc95-d78969ef8264/run/d4583075-ccee-4f8d-bc95-d78969ef8264?start_time=2026-12-08+14%3A40%3A33.926120%2B00%3A00) · [成果与评分](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/mapping/result.json) |

- 基层新建中，Topology 自行使用专业知识检索并回读证据。一次依据不充分的硬约束被发布程序拒绝，Topology 修正后发布概念层和完整实例层。9 个实例的功能、入口和流线均通过。
- 综合新建中，Topology 自行组织三个入口服务范围，发布 24 条概念流线及 36 条实例路径，独立核验的 8 项典型流线全部通过。Lead 按问题选择了一次 Analyst 分析，正式任务书仍为第 1 版。洁污收集段错时共用医护走廊问题保持开放，需由运营与院感确认。挂号与取药的公共接近和受控工作侧、通道净宽及门洞落位留给实际几何复核。 [综合待办](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/multi/design-issues.json)
- 依据复验的初始拓扑已有有效路径，交接仅因 `R-flow` 缺少正式映射而阻塞。Topology 在正常入口发现并登记问题，将任务书依据关联到已发布流线，复验两项登记后交付第 2 版，11 个实例 ID 全部保留。此补测使用最后补入必需流线映射检查的版本。此前三次的正式成果已用同一最终发布校验器重新核对，均通过。 [依据复验输入](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/mapping/input.json) · [问题与复验](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/mapping/design-issues.json)

首轮四次任务均自主选择依据和工具，并独立交付了经验证的拓扑。综合任务中的跨角色分析覆盖一次按需委派。预测选型沿用 03-A 和 03-B。

核对了 `MediPlan-V2` 的 4 条根追踪、709 个跨度、父子链、任务 ID 和正文隐藏设置，并逐一关联本地执行事件和正式成果。全量 Python 回归通过 124 项测试及 18 个子测试。新增回归覆盖错接入口、绕经未授权中间节点、合法独立网络、流线实例遗漏、缺失任务书流线映射和第 3 版历史兼容。 [云端与本地核对](../../z-MediPlanAgent/workspace/acceptance/topology04-20261208/audit.json) · [拓扑回归](../../z-MediPlanAgent/tests/test_spatial_topology.py)

## 开放任务与自主预测补测

两份合成正式任务书均只提供房间与组团、数量与面积、服务要求，以及少量禁止直通。初始项目只保存任务书，没有既有拓扑、预测候选和房间的分类编码。两个案例均从正常 CLI 使用 `gpt-6.1-sol` 和 80 个共享模型步骤发起，工具走正式注册和冻结推理，发布使用同一套第 4 版检查。 [开放任务书及评分程序](../../z-MediPlanAgent/experiments/topology04_open.py) · [运行入口](../../z-MediPlanAgent/experiments/topology04.py)

| 补测 | 评价对象 |
| --- | --- |
| 14 实例社区门诊 | 项目要求取得一份真实候选用于对照，工具与方法由 Topology 选择。核对其在首次发布前是否读取词典、生成五项语义、调用真实预测并明确候选取舍。 |
| 30 实例多组团门诊 | 只给服务目的和少量禁直通关系，由 Topology 决定分组、交通空间、入口服务边界及是否使用预测。根据实例数量、禁止直通、入口分配和已发布的患者、医护、洁供、污物流线核验。 |

候选的核对分为实际分类参数、预测回执、最终实例边及任务回执中的专业解释。候选和最终边的重合只反映二者一致。开放设计的评分检查任务目标及实际路径，允许不同的交通网络和候诊组织。 [正常运行证据核对脚本](../../z-MediPlanAgent/experiments/topology04_supplement_audit.py)

### 自主分类与预测工具

社区门诊的 Topology 先读取词典 0.4.0，再独立为 10 项房间条目填写 `type`、`level`、`known`、`scope` 和 `functional_zone`。10 项可独立判别的用途类型均符合本案口径，包括把普通诊室归为 `consultation`、采样室归为 `examination`、洁物储存间归为 `storage`。五项字段通过正常工具校验，用途类型以外四项以实际提交值留档。 [输入任务书](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/tool_choice/input.json) · [分类和预测逐项核对](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/tool_choice/audit.json)

Topology 选择了冻结的 Frequency，首次在概念拓扑发布前运行。两次成功调用各对 14 个正式实例的 91 对端点评分，返回 29 条候选、屏蔽 1 条已确认禁直通候选，完整模型指纹和参数均有回执。最终 29 条候选均未直接转为实例开口。Topology 将挂号至公共候诊的联系改经入口服务交通区，将护士站到两间处置室的关系落实到受控工作通道，并拒绝了洁物间直通挂号、入口绕过候诊直通采样。取舍保存于正式成果的 `b_predict`，与开口边对照一致。 [正式成果与回执](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/tool_choice/result.json)

发布日志保留两次依据格式被正式校验拦截的尝试，Topology 自行修正后发布概念层和实例层。最终成果为 `spatial_topology@2`，覆盖 14 个正式实例及 3 个增设交通实例。独立核对通过 10/10 房间数量、3/3 禁直通、7/7 指定入口和 7/7 服务路线。工程净宽、双侧门的门禁和 420 平方米建筑面积目标留待几何阶段。 [正常执行事件](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/tool_choice/events.jsonl)

### 更大、更开放的门诊设计

综合门诊任务书列出 21 项房间、30 个实例和 7 条禁直通关系。Topology 自主决定三类入口的服务范围，增设公共交通走廊、医护洁供通道、污物通道和治疗康复候诊，最终形成 34 个空间实例、30 条概念流线及 52 条实例路径。它选择依据任务书与专业知识开展设计，运行中未调用预测。首次专业委派遇到单次模型响应上限，Lead 随后重新委派。两次发布被依据校验拒绝后，Topology 完成修正并交付 `spatial_topology@4`。 [开放任务书](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/open_large/input.json) · [正常执行事件](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/open_large/events.jsonl)

独立核对通过 21/21 房间数量、7/7 禁直通、19/19 指定入口对象和 19/19 服务路线。三类入口和四类医疗流线按实际发布的实例边及流线检查，患者路线从患者主入口出发，覆盖普通诊察、慢病复诊、处置、观察、康复、采样、影像和取药。医护、洁供和污物分别核对工作侧服务和专用出口。几何阶段需核验四个新增空间对 1,350 平方米建筑面积的影响，以及多侧开口、工作侧共用通道的运营条件与院感要求。 [成果及评分](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/open_large/result.json) · [逐项核对](../../z-MediPlanAgent/workspace/acceptance/topology04-supplement-20261208/open_large/audit.json)

| 补测 | 状态 | 追踪 |
| --- | --- | --- |
| 14 实例社区门诊 | 第 2 版 `ready`，完成分类、预测及候选取舍 | [LangSmith Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/63a03489-66a3-409b-a83d-cb1125226ddf/run/63a03489-66a3-409b-a83d-cb1125226ddf?start_time=2026-12-08+14%3A58%3A55.327578%2B00%3A00) |
| 30 实例多组团门诊 | 第 4 版 `ready`，从开放任务书独立形成 34 实例拓扑 | [LangSmith Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7cbca6cd-40ae-4d7e-a04d-d59d94a3b8bc/run/7cbca6cd-40ae-4d7e-a04d-d59d94a3b8bc?start_time=2026-12-08+14%3A58%3A55.496920%2B00%3A00) |

另核对两条补测根追踪的 469 个跨度、父子链、任务 ID 和正文隐藏设置。当前回归仍为 124 项测试及 18 个子测试通过。补测只验证上述合成任务及正常推理工具，不提供跨类型门诊的统计外推依据。

## Layout 交接和适用边界

Layout 接入时，以当前有效的第 4 版 `spatial_topology` 为拓扑来源，核对 `geometry_readiness.status = ready` 和对应 `brief_revision`。按同版成果读取 `instances`、`instance_plan`、`entrance_assignments` 和阻塞记录。直接开口以实例层 `access` 为依据，`separate` 保留禁止直通。回读同一版本任务书的数量和净面积，几何成果登记实际使用的拓扑版本作为依赖。已有旧版拓扑应先由 Topology 复验并发布。 [完整交接契约](../../z-MediPlanAgent/docs/topology.md#实例关系与-layout-交接)

结项验收范围为单层门诊的拓扑与几何交接条件。几何生成后的门洞、净宽、防火、感染控制和规范适用性需要 Reviewer 绑定实际几何版本独立核验。文字要求的专业解释、入口服务范围选择、模型候选的取舍仍由智能体处理。下一阶段应以具备正式任务书版本变化的案例，核验 Lead、Analyst、Topology 在问题转交、任务续办和拓扑失效重建时能保留有效成果、稳定实例 ID 与可复查依据。

## 复现

在 `z-MediPlanAgent/` 中使用新的本机验收目录。运行使用项目现有 APIYI 和 LangSmith 配置。

```powershell
$trial = 'workspace/acceptance/topology04-replay'
foreach ($caseId in 'primary', 'multi', 'revision', 'mapping') {
    .\.venv\Scripts\python.exe -X utf8 experiments/topology04.py $caseId "$trial/$caseId"
}
```

```powershell
$trial = 'workspace/acceptance/topology04-supplement-replay'
foreach ($caseId in 'tool_choice', 'open_large') {
    .\.venv\Scripts\python.exe -X utf8 experiments/topology04.py $caseId "$trial/$caseId"
    .\.venv\Scripts\python.exe -X utf8 experiments/topology04_supplement_audit.py "$trial/$caseId"
}
```

各目录的 `input.json` 和 `run-config.json` 保存任务书、初始成果、独立评分规则、CLI 配置和源码摘要。`events.jsonl`、`cli-result.json`、`result.json` 和 SQLite 保存执行事件、追踪地址、成果历史、正式依赖与逐项评分。证据位于 Git 忽略的本机工作区。
