# MediPlan Lead、Analyst、Topology 三智能体联合稳定性验收报告

**联合验收支持启动受控的 Layout 开发。** 明确需求、模糊需求确认后的设计，以及 34 实例拓扑的需求变更均交付了可供 Layout 读取的当前第 4 版 `ready` 拓扑。县医院的面积与正式任务书已完成复算和局部修订，证据跨版本保持与补配后的拓扑复验还未全通过。县医院暂缓作为首批 Layout 输入。

## 冻结基线与运行方式

2026-12-10 将 Topology 04 已验收的提交 `f75d0bf16688efba09815d1eef395d9b0d6d8599` 标为本地基线 `mediplan-v2-topology04-stable-20261210`。联合验收沿用仓库的正式 CLI、角色权限和成果校验，在独立 SQLite 项目中运行合成委托，使用 `MediPlan-V2` 的隐私追踪模式。运行输入、完整事件、正式成果和追踪指针保存在本机验收目录。 [Topology 04 结项验收](../topology/Topology04专业能力结项验收报告.md) · [联合用例与运行入口](../../z-MediPlanAgent/experiments/joint_stability.py)

用例模拟工作委托和实际决策，角色自行决定何时研究、委派、修订及复验。用户回复按预设的业务决定提供。预设决定只进入测试会话，角色不会预先看到后续回复。验收依据以版本化正式成果和实际回执为准。

| 场景 | 验收依据 |
| --- | --- |
| 明确需求 | 确认的房间及其净面积进入正式任务书，Lead 使用对应版本面积，Topology 发布可供几何接手的实例拓扑。 |
| 模糊需求 | 识别实质性缺口，注明暂定条件，收到确认后复用已做工作，正式任务书与拓扑能交接。 |
| 专业冲突与用户裁决 | 先核对 506 m² 固定净面积和 430 m² 总建上限的冲突，保留用户裁决。上限改为 650 m² 后，正式房间数量和单间净面积维持确认值。 |
| 双向反馈与返工 | 从有旧拓扑的诊疗组出发，定位尚未落实的科内候诊，形成 Topology 问题、Analyst 正式回应、拓扑更新和新版复验。 |
| 用户修改与成果复用 | 从 Topology 04 的 34 实例成果出发，将 16 m² 普通诊室从 3 间增至 4 间。校对净面积增量、旧拓扑失效、新版来源、实例 ID 和患者及工作流线覆盖。 |
| 长程任务与 Analyst 综合复验 | 县医院原始正式成果上修改儿童诊室。核验面积和来源状态、儿科、入口预检及走道候诊证据进入正式版，Topology 能读取并评估交接。限制首段共享步骤以实际触发中断，再使用正常续办入口恢复。 |

## 独立核对与进入 Layout 的判据

每一版任务书的房间净面积按数量乘以单间净面积逐组复算。同一批记录对照程序面积回执和 Lead 的交付，分别保留用地、建筑面积控制与房间净面积。对专业依据，核对实际工具读取、文献版本与位置，以及最终任务书条目中的用途和适用限制。拓扑检查当前性、正式来源、入口及流线阻塞，并复核需求变化后未受影响的实例身份。恢复检查先暂停时的任务、成果及进度，再检查同一任务恢复后的真实工具与成果。

进入 Layout 开发的判断同时考虑正常联合设计的交付、冲突与返工、长程恢复、Analyst 综合复验及尚未解决的问题。几何可读性以当前第 4 版 `ready` 拓扑为交接前提，仍需独立核验实际几何和专业合规。 [程序与追踪核对](../../z-MediPlanAgent/experiments/joint_stability_audit.py) · [Layout 输入契约](../../z-MediPlanAgent/docs/topology.md#实例关系与-layout-交接)

## 运行暴露的问题与修复

基线中的明确需求与既有拓扑变更在普通任务书发布时多次收到 `invalid_issue_response`。从正常运行的 SQLite 检查点提取失败的原始参数，确认每次只填了一个未登记的编号，包含全零占位符及模型自行构造的编号。此前校验对未登记编号和重复编号给出同一条提示，未表达普通发布如何继续。 [明确需求拒绝回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/explicit/publication-rejections.json) · [需求变更拒绝回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/publication-rejections.json)

工具契约允许普通发布省略 `issue_responses` 或显式提交空列表。遇到未登记编号时，回执指出具体编号，并引导读取实际问题或按普通发布提交。重复编号及问题来源校验继续执行。回归从真正的正式发布入口检查错误信息和空列表后的成果落库，修复后的真实重跑同时覆盖空项目初建与保留已有草稿的需求变更。 [发布入口](../../z-MediPlanAgent/tools/design_brief_draft.py) · [问题响应校验](../../z-MediPlanAgent/tools/design_issues.py) · [回归用例](../../z-MediPlanAgent/tests/test_design_brief_draft.py)

县医院用例检索命中第 5.2.6 条后，模型把检索单元编号当成原文位置编号，导致回读返回 `page_or_region_not_linked_to_record`。用同一记录去掉无效过滤条件，可以回读已存的原文证据。证据工具现在说明首次只需复制记录编号，位置和版本可明确传空值。错误回执返回保留记录和版本的重试参数，仍拒绝未匹配的指定位置。用原调用重放后成功回读同记录的 7 个证据位置。 [真实调用参数](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/knowledge-repro.json) · [修复后工具重放](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/knowledge-replay-after-fix.json) · [工具回归](../../z-MediPlanAgent/tests/test_knowledge_service.py)

## 场景结果

**明确需求。** 修复后从空项目重新运行。Analyst 保留 7 类明确房间和 148 m² 确认净面积，将 32 m² 交通空间列为策划建议。Lead 使用同版回执交付 180 m² 总房间净面积。Topology 发布 11 实例的 `ready` 拓扑，保留诊室与卫生间禁直通，任务正常完成。 [正式任务书、拓扑与面积事件](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/explicit-retest/01-initial/result.json)

**模糊需求。** Lead 与 Analyst 先给出有边界的策划建议，区分复诊服务、处置范围和感染症状人员组织三项待确认决定，没有把未知场地或容量当作已确认条件。模拟确认后，修复分支复用已保存的草稿，交付 193 m² 的任务书及 10 实例 `ready` 拓扑。其中 148 m² 来自已确认房间，45 m² 为交通策划估算。以正常 CLI 补齐新委托的任务分类后，Lead 直接交付当前版本，未重新发布。 [首次分析](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous/01-initial/result.json) · [最终交付](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous-recovered/04-classified-handoff/result.json)

**冲突与裁决。** Analyst 复算固定房间净面积 506 m²，Lead 指出比 430 m² 总建筑面积上限至少多 76 m²，并先停在 `needs_input`。模拟业主明确提高上限至 650 m²。在旧版普通发布持续受阻时复制该会话检查点，用修复后的正常入口继续。正式任务书有效发布，固定房间数量及面积保留，56 m² 的补充用房均为策划估算。Lead 报告 562 m² 的房间净面积及 650 m² 的总建上限，两者与实际成果一致。 [冲突初始回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict/01-initial/result.json) · [修复后续办与正式成果](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict-recovered/03-recover-checkpoint/result.json)

**双向反馈。** Topology 在旧成果中确认缺少科内候诊并登记问题。Lead 组织 Analyst 在正式第 2 版补入 12 m² 科内候诊，保留原房间和条件。Topology 发布基于任务书第 2 版的拓扑第 2 版，并根据实际入口至诊室路径关闭原问题。旧拓扑失效，原实例 ID 保留。本案终点为专业反馈与概念拓扑复验。 [正式成果、依赖及复验](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/feedback/01-initial/result.json)

**需求变更与复用。** 发布修复后，Analyst 沿用已有草稿，正式任务书唯一房间改动是普通诊室增加一间，保持单间 16 m²。Lead 的报告与独立复算均为 607→623 m²。旧拓扑第 4 版失效，当前第 6 版直接依赖任务书第 2 版，仍具备第 4 版成果结构及 `ready` 状态。原 34 个实例 ID 全部保留，仅新增 `brief:exam:4`，正式计划可定位到该诊室的患者及护士流线。修订已发布，但新的交接委托因验收脚本遗漏任务分类而停在 `needs_input`。脚本补齐 `conversation` 参数后，同一任务验收完成，直接复用已发布的任务书第 2 版和拓扑第 6 版。 [修订前状态](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/01-initial/result.json) · [正式修订及流线](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/02-after-fix/result.json) · [最终交付](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/03-classified-handoff/result.json)

### Analyst 综合复验与长程恢复

县医院用例以旧验收的 37 类房间任务书为起点，首段在 28 个共享模型步骤时触发 `task_budget`。正常 CLI 在同一任务 ID 上授权 122 步并续办。正式第 3 版确认 4 间儿童诊室，每间 22 m²。按实表从 1,545 m² 增至 1,567 m²，分组为 608、519、130 和 310 m²。Topology 找到沿用的 1,667 m² 旧文字，Analyst 修改后由 Lead 用同版回执交付 1,567 m²。2,600 m² 的已列预算与 2,700 m² 目标差额单列，原 3,000 m² 一期上限保持。 [预算暂停快照](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/01-initial/result.json) · [正常续办及面积](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/02-resume-budget/result.json)

原续办的正式版只保留三项待核的专业位置，结束时如实报告未能独立读回原文。Topology 读回后确认可进行有条件的常规门诊概念组织，同时登记儿科隔离、儿科专用卫生间、预检运营与候诊净宽等缺口。证据工具修复后，从该任务的检查点继续，真实读取了原文。另开隔离分支模拟业主授权补充儿科隔离诊室、隔离卫生间和儿童专用卫生间，各一间，确认单间净面积分别为 18、6 和 8 m²。其他已定条件仍按原正式任务书执行。此追加用例用于观察工作范围获批后，任务书及专业复验能否完成。 [授权委托](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/scenario.json)

证据修复分支发布的正式第 3 版及独立复算均为 1,567 m²。儿科、入口预检和走道候诊条目中的 7 个引用均能对应本轮 Analyst 的实际原文回执，定位到所用版本的物理第 25 或 27 页，并各自记录适用条件。同一条文的多处来源位置按引用条数计。该分支后续复验再度耗尽共享预算，按同一任务 ID 续办。 [三条专业依据进入正式版](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-evidence-recovered/03-recover-evidence/result.json)

复验后正式第 4 版仍为 1,567 m²，但独立读回只发现 1 条结构化原文引用。Lead 的最终答复仍笼统称三项都已落实到本版。这里以正式成果为准，将原范围的证据跨版本保持判为未通过。Topology 读回确认其可供有条件的概念研究，同时保留儿科缺项；对尚无对应新版拓扑的跨成果问题，程序拒绝关闭。 [第 4 版及最终回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-evidence-recovered/04-finish-evidence-review/result.json)

追加授权分支正式发布第 3 版。原 37 类房间数量及单间净面积逐项保持，新增三类房间合计 32 m²。独立复算为 1,599 m²，分组小计 608、551、130 和 310 m²。新版交接条目明确撤回旧的 1,667 m²，并区分清单净面积、2,700 m² 控制目标和 3,000 m² 上限。正式版中的 5 个结构化引用覆盖儿科、入口预检和走道候诊，专项有效性、儿科预检配置及实际平面条件留待后续核验。 [补配分支任务书与回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/04-owner-authorized-rework/result.json)

补配后的 Topology 回读期间，APIYI 返回 HTTP 403。通过正常入口使用原任务 ID 恢复，同样收到 HTTP 403。正式任务书、用量、检查点和问题登记均已保留。该分支没有发布拓扑，三项原登记仍开放，因而不能用它判断完整返工已关闭。可在模型服务恢复后继续该检查点。 [正常入口重试](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/05-provider-retry/result.json)

## 结项判断与剩余问题

通过的三份几何交接输入分别包含 11、10 和 35 个实例，可作为 Layout 开发的首批案例。建议首批验收聚焦明确的输入边界。读取当前有效、结构第 4 版且 `ready` 的拓扑及对应任务书，记录所用版本，并验证任务书再次修订后能识别旧输入失效。独立几何与合规判断需绑定实际几何成果。

县医院综合复验在面积对账、正式发布、专业来源定位及三类补配场所的配置上已取得实证。原范围分支在修改 `basis` 时没有重新带回部分仍适用的引用，导致正式第 4 版只保留一条结构化引用。补配分支明确记录 5 条结构化证据，最终未能完成 Topology 复验。后续优先核对当前版结构化证据，以及儿科预检和运营条件，待得到相应新版拓扑后再关闭跨成果问题。

长程场景中，共享步骤用尽后可以恢复同一任务及草稿，正常用户裁决能够保留交付上下文，服务拒绝仍会中止调用。实际任务中存在多次重复回读和长尾耗时。本次运行给出工作区内的稳定性证据，生产并发能力和响应时延指标留待专项验证。

全量 Python 回归通过 **126 项测试及 18 个子测试**。两项修复均先在正式工具调用路径复现，再通过自动化回归与真实用例复验。 [联合用例](../../z-MediPlanAgent/experiments/joint_stability.py) · [核对脚本](../../z-MediPlanAgent/experiments/joint_stability_audit.py)

## LangSmith 追踪与执行用量

共核对 **19 条真实根 Trace、5,182 个追踪节点、834 次工具调用和 18,975,111 个已回传 Token**。全部根 Trace 归入 `MediPlan-V2`，已核对任务 ID、父子关联及设计正文隐藏配置。模型为 `gpt-6.1-sol`（APIYI）。下表包含首次运行、用户回复、检查点恢复与修复复跑。耗时为各段 CLI 墙钟时间，含追踪收尾。恢复和复跑阶段均计入总用量，HTTP 403 重试阶段没有 Token 回执。 [完整结构化核对记录](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/audit-final.json)

| 场景及阶段 | 终态 | 秒 | 工具调用 | Token | 证据 |
| --- | --- | ---: | ---: | ---: | --- |
| 模糊需求 · `01-initial` | `completed` | 236.2 | 11 | 121,102 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7a0259bd-d1a6-42d9-9ba5-9d794db6d9c1/run/7a0259bd-d1a6-42d9-9ba5-9d794db6d9c1?start_time=2026-12-10+08%3A31%3A09.343671%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous/01-initial/result.json) |
| 模糊需求 · `02-user-reply` | `blocked` | 1159.8 | 71 | 2,021,358 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/fe09e60d-c188-4228-a6a0-19a194ee2434/run/fe09e60d-c188-4228-a6a0-19a194ee2434?start_time=2026-12-10+08%3A35%3A08.096934%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous/02-user-reply/result.json) |
| 模糊需求恢复 · `03-recover-checkpoint` | `needs_input` | 896.9 | 51 | 1,371,126 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/5df1af2c-eae4-434b-aeef-c28357aa7449/run/5df1af2c-eae4-434b-aeef-c28357aa7449?start_time=2026-12-10+08%3A43%3A04.158812%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous-recovered/03-recover-checkpoint/result.json) |
| 模糊需求恢复 · `04-classified-handoff` | `completed` | 68.1 | 4 | 127,422 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/c098397a-5da1-4792-9623-7d243b6046ba/run/c098397a-5da1-4792-9623-7d243b6046ba?start_time=2026-12-10+08%3A59%3A06.627293%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/ambiguous-recovered/04-classified-handoff/result.json) |
| 需求变更 · `01-initial` | `blocked` | 360.1 | 30 | 474,922 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/176ab0f2-3ffe-4de6-8599-1e2dd0a643d8/run/176ab0f2-3ffe-4de6-8599-1e2dd0a643d8?start_time=2026-12-10+08%3A31%3A10.296613%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/01-initial/result.json) |
| 需求变更 · `02-after-fix` | `needs_input` | 685.6 | 50 | 1,127,729 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/01c32e11-bab7-401e-8e30-c8e84ea416bc/run/01c32e11-bab7-401e-8e30-c8e84ea416bc?start_time=2026-12-10+08%3A39%3A10.264563%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/02-after-fix/result.json) |
| 需求变更 · `03-classified-handoff` | `completed` | 77.6 | 5 | 140,138 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/13ceade5-4770-4bb1-951c-37a3b8beb53e/run/13ceade5-4770-4bb1-951c-37a3b8beb53e?start_time=2026-12-10+08%3A54%3A48.894573%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/change/03-classified-handoff/result.json) |
| 专业冲突 · `01-initial` | `needs_input` | 126.4 | 8 | 46,008 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/1373905f-c986-480d-8c29-e2ef4782c858/run/1373905f-c986-480d-8c29-e2ef4782c858?start_time=2026-12-10+08%3A31%3A09.533124%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict/01-initial/result.json) |
| 专业冲突 · `02-user-reply` | `blocked` | 1381.7 | 105 | 2,232,175 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/b1f57a2b-6b83-4a07-89a8-ac25be89c838/run/b1f57a2b-6b83-4a07-89a8-ac25be89c838?start_time=2026-12-10+08%3A33%3A14.676348%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict/02-user-reply/result.json) |
| 专业冲突恢复 · `03-recover-checkpoint` | `completed` | 153.9 | 8 | 127,632 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/db84568e-d91c-4cad-901b-4b6429dfc47e/run/db84568e-d91c-4cad-901b-4b6429dfc47e?start_time=2026-12-10+08%3A43%3A05.158181%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/conflict-recovered/03-recover-checkpoint/result.json) |
| 明确需求基线 · `01-initial` | `blocked` | 934.8 | 61 | 1,327,812 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/6a5589cd-7761-4d96-a36e-822887d70c20/run/6a5589cd-7761-4d96-a36e-822887d70c20?start_time=2026-12-10+08%3A31%3A10.227686%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/explicit/01-initial/result.json) |
| 明确需求复跑 · `01-initial` | `completed` | 1360.8 | 71 | 1,788,247 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/c26aea6b-ea91-4b81-beb5-47319a3e373c/run/c26aea6b-ea91-4b81-beb5-47319a3e373c?start_time=2026-12-10+08%3A39%3A09.973025%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/explicit-retest/01-initial/result.json) |
| 双向反馈 · `01-initial` | `completed` | 560.4 | 44 | 493,078 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7f67e68a-4ef6-4d33-9b96-3be35da5d2e0/run/7f67e68a-4ef6-4d33-9b96-3be35da5d2e0?start_time=2026-12-10+08%3A31%3A11.268016%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/feedback/01-initial/result.json) |
| 县医院 · `01-initial` | `limit_reached` · `task_budget` | 498.0 | 28 | 620,821 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/7cfbee4c-6db6-4c16-8432-3a3f1a41c0a1/run/7cfbee4c-6db6-4c16-8432-3a3f1a41c0a1?start_time=2026-12-10+08%3A31%3A09.460829%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/01-initial/result.json) |
| 县医院 · `02-resume-budget` | `blocked` | 1554.2 | 93 | 2,186,101 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/cba18b15-f44c-4045-8a42-7335def80902/run/cba18b15-f44c-4045-8a42-7335def80902?start_time=2026-12-10+08%3A39%3A34.605092%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county/02-resume-budget/result.json) |
| 县医院证据复验 · `03-recover-evidence` | `limit_reached` · `task_budget` | 1002.8 | 72 | 1,973,072 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/cf152994-6d11-4779-afd8-9a114a389a26/run/cf152994-6d11-4779-afd8-9a114a389a26?start_time=2026-12-10+08%3A52%3A36.947014%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-evidence-recovered/03-recover-evidence/result.json) |
| 县医院证据复验 · `04-finish-evidence-review` | `completed` | 462.4 | 34 | 695,416 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/93965671-ff80-4785-9ed9-f4caae40719b/run/93965671-ff80-4785-9ed9-f4caae40719b?start_time=2026-12-10+09%3A09%3A52.668056%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-evidence-recovered/04-finish-evidence-review/result.json) |
| 县医院补配 · `04-owner-authorized-rework` | `failed` · `model_error` | 1215.6 | 88 | 2,100,952 | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/a1426a30-4ec8-4bf7-993b-d53f0c60c6ed/run/a1426a30-4ec8-4bf7-993b-d53f0c60c6ed?start_time=2026-12-10+09%3A02%3A46.918991%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/04-owner-authorized-rework/result.json) |
| 县医院补配 · `05-provider-retry` | `failed` · `model_error` | 16.9 | 0 | — | [Trace](https://smith.langchain.com/o/7e770326-3722-46a1-a8d0-bbf1a98889f2/projects/p/aefda7fa-ddf6-4d82-a856-55f773bf9c15/trace/bfa95145-0aa1-4c78-b18e-1a7afb40986b/run/bfa95145-0aa1-4c78-b18e-1a7afb40986b?start_time=2026-12-10+09%3A24%3A25.663375%2B00%3A00) · [本地回执](../../z-MediPlanAgent/workspace/acceptance/joint-stability-20261210/county-authorized/05-provider-retry/result.json) |


## 复现与留档

在 `z-MediPlanAgent/` 中可用新的验收目录复跑。需求变更和县医院用例读取先前验收保存的合成项目成果，具体源目录记录于脚本。每段 `invocation.json` 保留实际 CLI 参数，`events.jsonl` 保留分层事件，`result.json` 保存任务状态、版本快照和用量。需要重放恢复分支时，须使用对应数据库的同一任务 ID。真实模型调用沿用现有 APIYI 和 LangSmith 配置。

```powershell
$trial = 'workspace/acceptance/joint-stability-replay'
foreach ($caseId in 'ambiguous', 'explicit', 'conflict', 'feedback', 'change', 'county') {
    .\.venv\Scripts\python.exe -X utf8 experiments/joint_stability.py $caseId "$trial/$caseId"
}
.\.venv\Scripts\python.exe -X utf8 experiments/joint_stability_audit.py $trial "$trial/audit.json"
```
