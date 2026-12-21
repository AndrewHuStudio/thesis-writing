# MediPlan V2 前序开发交接

交接日期为 2026-12-08。核对时 Git HEAD 为 `1e64e537`，已包含 Core 续办修复、实例级拓扑交接、研究证据、Analyst 与 Topology 双向反馈，以及 Topology 03-A 多模型预测。下一位开发者可以从本文件定位模块，按具体任务深入对应契约、代码和验收证据。

## 接手顺序

1. 从仓库根目录查看 `git status --short`，阅读 [仓库规则](../../AGENTS.md) 和 [MediPlan V2 规则](../../z-MediPlanAgent/AGENTS.md)。交接时已有其他资料、旧版系统、03-A 报告和图片目录的工作区变更，保留这些改动。
2. 从 [应用组装与 CLI](../../z-MediPlanAgent/mediplan.py) 确认当前角色、工具、成果和完成标准的注册。Studio 走同一应用组装，入口在 [studio.py](../../z-MediPlanAgent/studio.py)。变更角色行为时，同时检查工具权限、角色提示和完成标准。
3. 根据本轮目标选择下表对应模块，先跑相关测试或重放合成验收，再改代码。新测试应能断言实际成果、规则、版本或交接行为。完整的系统及实验记录见 [验收记录](../archive/acceptance.md)，历次缺陷修复见 [统一修复记录](fix-log.md)。

## 已交付工作与代码入口

| 工作 | 当前可用行为 | 代码入口 |
| --- | --- | --- |
| Core 续办与状态恢复 | 用 `resume_from` 继承可用工作记录和成果。原任务被成功承接后从可续办清单退出，再次提交旧 ID 返回 `invalid_continuation`。续办再次暂停时可使用最新子任务 ID。旧检查点通过已持久化的委派回执识别承接关系。 | [continuity.py](../../z-MediPlanAgent/core/continuity.py) · [runtime.py](../../z-MediPlanAgent/core/runtime.py) · [task.py](../../z-MediPlanAgent/core/task.py) · [续办回归](../../z-MediPlanAgent/tests/test_core_continuity.py) |
| 成果、版本与权限 | Store 原子发布、保留历史、检查当前来源版本并递归标记下游失效。Core 拒绝循环依赖。正常读取当前有效成果，历史复查可显式读取旧版本。 | [store.py](../../z-MediPlanAgent/core/store.py) · [dependencies.py](../../z-MediPlanAgent/core/dependencies.py) · [artifacts.py](../../z-MediPlanAgent/core/artifacts.py) · [协作回归](../../z-MediPlanAgent/tests/test_collaboration.py) |
| Analyst 需求与任务书 | 支持分析、创建和局部修订任务书，工作草稿与正式任务书分别维护。正式成果保留稳定的房间和组团 ID、数量面积、要求及关系，完成标准检查当前发布回执和已确认条件。 | [角色](../../z-MediPlanAgent/agents/analyst.py) · [完成标准](../../z-MediPlanAgent/agents/requirements_completion.py) · [任务书契约](../../z-MediPlanAgent/tools/design_brief.py) · [草稿及发布](../../z-MediPlanAgent/tools/design_brief_draft.py) · [草稿读取](../../z-MediPlanAgent/tools/read_brief_draft.py) |
| 研究证据交接 | 正式条目上的 `knowledge_evidence` 保存采用的发现、项目用法、适用限制和可回读引用。发布核查新增引用的文献版本、证据位置和支持类型。同一委派续办提示最多六处已读位置，角色按需回读；正式成果收录主动采用的结论。 | [知识服务](../../z-MediPlanAgent/knowledge/service/service.py) · [专业知识工具](../../z-MediPlanAgent/tools/professional_knowledge.py) · [证据绑定与续办](../../z-MediPlanAgent/tools/knowledge_evidence.py) · [证据回归](../../z-MediPlanAgent/tests/test_knowledge_service.py) |
| Topology 概念、实例和几何交接 | `spatial_topology` 第 3 版保留概念层，用稳定实例 ID 保存明确的通行、禁止直通、流线和经由路径。数量未知时可发布概念成果。`require_geometry_ready` 可将实例交接检查作为完成条件。历史第 1、2 版可读取，第 2 版升级沿用实例 ID。 | [角色](../../z-MediPlanAgent/agents/topology.py) · [拓扑验证](../../z-MediPlanAgent/tools/spatial_topology.py) · [发布](../../z-MediPlanAgent/tools/publish_topology.py) · [实例分配](../../z-MediPlanAgent/tools/space_instances.py) · [实例计划](../../z-MediPlanAgent/tools/topology_instance_plan.py) · [完成标准](../../z-MediPlanAgent/agents/topology_completion.py) · [拓扑回归](../../z-MediPlanAgent/tests/test_spatial_topology.py) |
| Analyst 与 Topology 双向反馈 | Topology 即使交付受阻，也可发布 `design_issues`。Lead 选择补证、上游修订、拓扑自修或用户决策。Analyst 发布时可用 `issue_responses` 回应，Topology 比较新旧任务书并在新版成果上复验。按需使用 `respond_to_issue_ids` 和 `recheck_issue_ids` 提高完成标准。 | [Lead 角色](../../z-MediPlanAgent/agents/lead.py) · [结构化问题](../../z-MediPlanAgent/tools/design_issues.py) · [任务书版本比较与复验](../../z-MediPlanAgent/tools/topology_collaboration.py) · [协作提示](../../z-MediPlanAgent/prompts/lead.md) · [反馈闭环回归](../../z-MediPlanAgent/tests/test_design_issue_loop.py) |
| Topology 03-A 多模型预测 | 统一 `predict_topology_access` 默认 Frequency，可选 MLP 或 GCN。初建传 `brief_revision` 和可核实的 `room_semantics`，已发布拓扑可传 `revision`。三个模型独立加载冻结检查点。筛选保留原候选预算、不补位，预测只读，正式关系另经发布校验。 | [工具实现](../../z-MediPlanAgent/tools/topology_gcn.py) · [发布前实例输入](../../z-MediPlanAgent/tools/topology_prediction_inputs.py) · [词典接口](../../z-MediPlanAgent/tools/topology_semantics.py) · [冻结推理入口](../../m-MediGraph/training/predict_access.py) · [预测回归](../../z-MediPlanAgent/tests/test_topology_prediction.py) |
| 论文第三章对照通道 | 03-A 从只有正式任务书的同一基线启动无模型、Frequency、MLP、GCN 四组。预测包预先用同一输入生成，角色看到盲化的筛选后候选。独立测试集、多种子研究与合成系统试跑各自保留原实验口径。 | [03-A 四组脚本](../../z-MediPlanAgent/experiments/topology03a.py) · [09 阶段原有应用实验](../../z-MediPlanAgent/experiments/phase09_topology.py) · [03-A 验收报告](../topology/Topology03A阶段验收报告.md) · [研究独立评估归档](../../m-MediGraph/experiments/phase09-independent) |

## 后续开发沿用的契约

- **委派**。由 Lead 根据当前任务和证据选择角色。Analyst 维护正式需求与房间计划，Topology 组织组团、流线和实例关系，Core 管理权限及状态。拓扑反馈经 Lead 判断后再决定是否需要 Analyst 返工。角色提示分别在 [Analyst](../../z-MediPlanAgent/prompts/analyst.md)、[Topology](../../z-MediPlanAgent/prompts/topology.md) 和 [Lead](../../z-MediPlanAgent/prompts/lead.md)。
- **来源和依赖**。问题编号、旧拓扑版本及证据进入 `design_issues` 和任务书 `revision_feedback`，用于解释修订。正式任务书通过 `project_revision` 登记实际项目来源，拓扑通过 `brief_revision` 依赖正式任务书。任务书更新后，旧拓扑失效并保留可追溯历史。 [协作规范](../../z-MediPlanAgent/docs/development.md#analyst-与-topology-的反馈闭环)
- **关系语义**。`access` 是直接通行，`via` 是经由路径，`separate` 表达禁止直通。可计算检查按关系类型和版本执行。布局按实例层显式的 `access` 对读取开口关系。 [拓扑成果契约](../../z-MediPlanAgent/docs/topology.md)
- **完成证据**。概念完成、几何交接 `ready`、专业审查通过分别有自己的依据。Topology 完成回执中的 `geometry_review` 当前为 `not_reviewed`。下游审查应绑定实际几何及拓扑版本。
- **冻结研究**。继续使用 `m-GCN模型/` 中已有的词典、74 维编码、05-B.1 先验和检查点。03-A 部署试跑使用冻结种子 `20261207`。正常设计侧选择模型是专业决策；对照通道保留同一输入、候选预算、步骤预算和提示，并归档模型指纹、原始候选和筛选日志。正式论文评价沿用独立测试集和多种子实验。 [03-A 验收报告](../topology/Topology03A阶段验收报告.md)

## 已知边界与下一步入口

| 待开发内容 | 当前行为与验收建议 |
| --- | --- |
| 规范要求的正式表达 | `design_brief` 的 `required` 当前只接受 `user_confirmed` 或 `project_record`。`knowledge_evidence` 已能绑定来源及专业结论，但适用规范成为硬要求的正式路径尚待定义。改这个契约前，先确定适用性如何记录、如何确认，以及未验证项在哪个交付阶段阻塞。 [任务书规则](../../z-MediPlanAgent/tools/design_brief.py) |
| 约束登记与落实 | 拓扑已检查正式结构化的 `direct_access`、`separate` 和已提交路径。只写在自然语言里的硬要求可完成引用登记；旧式 `professional_evidence` 仍接受仅有定位文字的引用。可优先为少量明确条件建立结构化检查结果，分别保存对象、依据、通过或失败、未验证及阻塞阶段。 [发布校验](../../z-MediPlanAgent/tools/spatial_topology.py) |
| 发布前诊断与指定入口 | 当前连通性报告判断能否从任一入口到达，两个组团连到对方入口仍可能通过这一项。建议首个回归成对覆盖各自接对入口、交叉接错入口，并保留合法独立网络。预检和正式发布共用确定性规则。 [连通性](../../z-MediPlanAgent/tools/topology_connectivity.py) · [实例交接检查](../../z-MediPlanAgent/tools/topology_instance_plan.py) |
| 图谱工作草稿与 Layout | 03-A 提供了只读的发布前预测输入。独立的增量图谱草稿及 Layout 实际消费尚未接通。接入时先锁定当前有效版本并读回明确的实例关系，再迁移到几何生成。Layout 已注册角色，尚未列入 Lead 可委派的角色。 [发布前投影](../../z-MediPlanAgent/tools/topology_prediction_inputs.py) · [Layout 角色](../../z-MediPlanAgent/agents/layout.py) · [Lead 权限](../../z-MediPlanAgent/agents/lead.py) |

如果下一轮继续深化 Topology，优先处理可独立验收的「指定入口可达性」或「发布前结构化检查」。先复现接错入口或登记但未落实的对照，再复用现有发布校验和 Design Issues 返回受影响对象。具体改动和优先级以接手后的任务要求为准。

## 验收与证据位置

从 `z-MediPlanAgent/` 执行全量回归。交接时重新运行通过 118 项测试和 18 个子测试。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -p no:cacheprovider -q tests
```

- **真实 Analyst–Topology 反馈案例**。R12 缺少科内候诊，真实模型完成反馈、需求修订、拓扑更新和复验。最终为 `design_brief@3`、`spatial_topology@4`、`design_issues@3`。 [独立核对](../../z-MediPlanAgent/workspace/acceptance/analyst-topology-feedback-20261208/run-01/independent-check.json) · [工具回执](../../z-MediPlanAgent/workspace/acceptance/analyst-topology-feedback-20261208/run-01/events.jsonl) · [LangSmith 指针](../../z-MediPlanAgent/workspace/acceptance/analyst-topology-feedback-20261208/run-01/trace.json)
- **03-A 四组与冻结推理**。四组都在首次发布前读取候选并完成概念拓扑。三个真实模型分别单独加载通过，冻结指纹亦通过核对。 [固定协议](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/protocol.json) · [原始候选和筛选结果](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/predictions.json) · [冻结验证](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/retained-frozen-validation.json) · [四组核对](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/pilot-check.json) · [正常入口](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/normal-entry/normal-entry.json)

`workspace/acceptance/` 下的运行证据是本机产物，由 Git 忽略。在另一台设备接手时，单独交接所需证据目录，或按对应验收报告复跑。当前验收范围为本地 V2，Rhino 插件发布与当前 Rhino 宿主运行不在上述验收范围内。
