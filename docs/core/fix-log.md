# MediPlan V2 修复记录

本页仅保留归档前的修复记录，不再追加。系统验收与研究实验见[验收记录](../archive/acceptance.md)。

## 2026-12-07 · Core 重复续办同一暂停任务

### 问题与影响

Analyst 发布任务书后达到角色步数上限。Lead 用 `delegate.resume_from` 续办，Analyst 完成后，Lead 仍能使用同一个原任务 ID 再次续办。三个独立线程均复现 `limit_reached → completed → completed`。两次续办各创建一个子任务。重复续办让总任务预算用量从 7 步增至 9 步，Lead 和 Analyst 各多用 1 步。任务书始终为第 1 版。

### 根因与修复

Core 原先只追加续办子任务的交接记录。原任务仍处于 `limit_reached`，续办清单和 `delegate` 校验因此继续接受它。

成功续办后，新交接记录保存 `resume_from`，原任务状态与历史仍可查询。清单和 `delegate` 校验根据承接关系排除原任务 ID。再次提交旧 ID 返回 `invalid_continuation`，不会启动专业子任务。如果续办子任务再次暂停，Lead 可以续办该子任务。范围校验失败时，原任务仍可正常续办。

旧检查点通过当前根任务内已持久化的 `delegate` 调用与成功回执识别承接关系，可直接读取现有 SQLite 检查点。[续办判断](../../z-MediPlanAgent/core/continuity.py) · [交接写入](../../z-MediPlanAgent/core/runtime.py)

### 验证与发布状态

- 在基线提交 `f0532700` 上验证三处回归场景均能触发失败。修复后通过重复续办拦截、再次暂停时只显示最新任务及旧检查点兼容测试。原范围、只读权限和当前成果引用的继承也通过回归。 [续办测试](../../z-MediPlanAgent/tests/test_core_continuity.py)
- Windows 本地使用 LangGraph 1.2.25、真实 Runtime、临时 SQLite 检查点和仓库脚本模型。全量 Python 回归通过 106 项测试和 15 个子测试，覆盖 Reviewer 启动、并行委派、工具权限和上下文管理。
- 隔离 Studio 的健康检查、助手查询与图接口均返回 HTTP 200。图中包含 Analyst、Topology 和 Reviewer。未调用外部模型服务或运行线上 LangSmith Trace。
- 修复已应用于本地 V2 源码。V2 Rhino 宿主尚未接入 Core，未发布 Rhino 插件，当前 Rhino 实例未验证此修复。 [V2 Rhino 宿主说明](../../z-MediPlanAgent/rhino/README.md)

在 `z-MediPlanAgent` 目录运行回归：

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests
```

## 2026-12-07 · Topology 缺少可交给 Layout 的实例关系

### 问题与影响

概念节点可以代表多间房，发布程序已生成稳定实例 ID，但正式通行关系和流线只使用概念节点 ID。合成任务中的三间诊室和两处候诊能够完成概念发布，成果没有表达每间诊室实际连接哪处候诊。候诊数量未定时也可完成概念阶段。

### 修复

`spatial_topology` 第 3 版保留概念层，新增 `instance_plan`、`instance_connectivity` 和 `geometry_readiness`。实例层显式保存通行、禁止直通、流线及经由路径。发布时校验活跃实例、已确认的直接通行和分隔、路径连续性及入口可达性。概念成果允许部分实例关系，程序按缺口报告阻塞。任务使用 `require_geometry_ready: true` 时，几何交接未就绪会阻止任务完成。

概念完成、几何交接就绪和专业审查分别记录。当前 Topology 回执中的审查状态为 `not_reviewed`。通过结论需由绑定拓扑版本和几何版本的独立审查记录提供。第 1、2 版可继续回读，第 2 版升级时沿用稳定实例 ID。 [交接契约](../../z-MediPlanAgent/docs/topology.md#实例关系与-layout-交接)

### 验证与发布状态

- 实际 LangGraph 与本地 Store 使用合成任务和脚本模型完成发布。缺少第三间诊室的实例边与经由路径时，概念可发布，几何交接被阻塞。补齐后，程序核验入口可达，Lead 从指定版本读回全部五条实例通行边。更新概念待确认事项后，旧实例层仍可在历史版本中读取，新版须重新确认。
- 全量 Python 回归通过 110 项测试和 18 个子测试，覆盖退役或未知端点、冲突关系、缺失路径、旧版升级、只读权限和 GCN 候选过滤。隔离 Studio 的健康、助手查询与图接口均返回 HTTP 200。 [拓扑回归](../../z-MediPlanAgent/tests/test_spatial_topology.py)
- 已应用于本地 V2 源码。Layout 宿主尚未接入实际几何生成，当前 Rhino 未运行本次修复的宿主验收。未调用外部模型或运行线上 LangSmith Trace。

## 2026-12-07 · 研究证据随正式成果交接

### 问题与修复

任务书原先主要在 `basis` 自由文本中记录专业依据。已读资料可以出现在运行回执中，但续办和跨角色协作缺少便于复用的研究结论。

任务书的要求、关系、数值判断，以及拓扑 `basis` 中的设计判断，新增可选 `knowledge_evidence`。每条记录保存已采用的发现、在本项目中的用法、适用限制，以及文献版本和证据位置。程序区分原文或图注、来源图像和模型观察三种支持类型。发布会核查新增引用，修改原条目时需重新提交拟保留的证据。历史成果保留旧判断和引用。 [契约与交接](../../z-MediPlanAgent/docs/development.md#研究证据随成果交接)

同一委派续办时，Core 提供最近已读位置供专业角色按需回读。正式采用的结论由成果条目交接。Topology 可以读取 Analyst 的项目化判断，再用完整引用回读原文，无需重新检索。此次校验范围为引用的版本、位置和支持类型。规范适用性及要求优先级仍按现有契约处理。

### 验证与发布状态

- 使用实际 LangGraph、本地 SQLite 知识索引和合成资料，验证 Analyst 读取并发布、Topology 从正式成果取用判断并按引用回读。测试确认中间没有重新检索。错误文献版本被发布校验拦截，同一委派在预算暂停后可找回此前已读的引用。 [端到端回归](../../z-MediPlanAgent/tests/test_knowledge_service.py)
- 全量 Python 回归通过 113 项测试和 18 个子测试。隔离 Studio 的健康、助手查询和图接口均返回 HTTP 200，并已清理本次探针目录。
- 已应用于本地 V2 源码。此次未调用外部专业模型或运行线上 LangSmith Trace。V2 Rhino 宿主尚未接入这一交接，未发布插件，当前 Rhino 未做宿主验收。

## 2026-12-08 · Analyst 与 Topology 双向反馈及复验

Topology 可在发布受阻时提交带版本和对象的结构化问题。Lead 读取报告、自主选择处理方式。Analyst 发布正式任务书时按问题编号记录改动，历史反馈来源独立于正式成果的数据依赖。Topology 比较前后任务书后局部修订，并在问题记录中保存实际复验及所采用的当前版本。整个过程复用 Store、委派回执、检查点和完成标准。 [协作契约](../../z-MediPlanAgent/docs/development.md#analyst-与-topology-的反馈闭环)

真实模型闭环通过。最终任务书第 3 版、拓扑第 4 版，复验确认 R12 的到诊路径成立，原有实例及未受影响的通行关系保留。真实 GCN 预测测试通过。全量 Python 回归通过 114 项测试和 18 个子测试。现有源码已可在本地运行，Rhino 插件未发布，当前 Rhino 未执行本次协作验收。 [完整验收记录](../archive/acceptance.md#23-analyst-与-topology-的双向协作验收)

## 2026-12-08 · Topology 03-A 多模型预测与研究通道

统一预测工具支持 Frequency、MLP、GCN 独立冻结推理，默认 Frequency。增加按正式任务书分配稳定预测实例的入口，并保持正式拓扑发布的独立校验。四组受控试跑均发布初次概念拓扑，归档冻结版本、候选、筛选记录、最终拓扑和运行证据。 [03-A 阶段验收报告](../topology/Topology03A阶段验收报告.md)

## 2026-12-15 · Layout 硬条件映射及交通分配

同一个清单 ID 可能还含其他未测硬要求。原评价把整段当成已核，现改为独立清单句或绑定完整来源、适用规则和清单的单独复核。未核硬条件继续阻断。入口分配原先混淆服务对象与中转空间，现允许无对应功能房间的走廊和厅只作中转，实际可达性和禁止借道仍须满足。

[复现、反例和回归](../layout/layout03-07/Layout05规模验证验收.md)覆盖五间诊室附加要求、合法分配、真实断路、禁止借道和三份归档成果。只更新 V2 后端，未发布插件。
