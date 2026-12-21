# MediPlan V2 第一阶段

**正式后端已完成八个新委托的首层交付，并在同一两科门诊项目完成局部调整、独立复验及两次历史重选。建议进入第二阶段的 Rhino 数据与绘制联调。** 第一轮先验证单位、坐标、门洞、版本失效和流线叠合。当前输出用于建筑概念设计研究，不能作为施工图、客流仿真或医疗规范符合性结论。

[17 页设计图册](MediPlan-Phase1.pdf) · [验收记录和失败过程](Acceptance.md) · [Rhino 数据交接](Rhino-Handoff.md) · [可复核证据包](evidence/phase1.zip)

## 正式运行

从独立工作树的 z-MediPlanAgent 目录运行。Python 3.12 和依赖沿用[项目运行说明](../../z-MediPlanAgent/README.md#本地运行)。知识查询使用[本地知识服务](../../z-MediPlanAgent/knowledge/README.md)，预测需要同一仓库的 m-MediGraph、冻结权重与推理环境，可用 MEDIPLAN_PREDICTION_PYTHON 指定解释器。Layout17 分区统计和 Layout18 诊区先验从原项目已校验的数据包读取。清理工作区时应保留正式项目库及验收记录。

以下是 Windows PowerShell 5.1 的纯文字新委托，脚本中采用仓库新装虚拟环境路径。现场实测复用主工作区的同版本解释器与仓库根配置，日志、检查点和项目数据仍写独立工作树。运行前按本机环境设置解释器路径及密钥。项目名使用随机后缀，防止误续其他委托。

```powershell
$mp = '.venv/Scripts/python.exe'
$db = "workspace/state/design-$([guid]::NewGuid()).sqlite3"
$goal = '请按约90米乘72米的假设矩形用地，四周退5米，南侧患者入口，试排五间全科诊室和药房的单层门诊。请独立审查各类流线，注明假设。'
& $mp -X utf8 mediplan.py --db $db --events start --task-type ground_delivery --task-scope '{\"operation\":\"design\",\"review\":true}' --task-steps 210 $goal
& $mp -X utf8 mediplan.py --db $db inspect '<task_id>'
& $mp -X utf8 mediplan.py --db $db handoff
```

使用 PowerShell 7.3 及以后版本的标准原生参数传递时去掉 JSON 双引号前的反斜杠。需要给定实测场地时，在 start 前用同一数据库运行 `seed <json>`。证据包内 runs.json 的 B-2 条目提供完整的 seed 对象。该例中的 JSON 文件只应包含 seed 的值。已有项目直接使用原数据库。resume 保留线程，运行中断和后续设计的区别见[交接说明](Rhino-Handoff.md)。

| 目标 | task-type | task-scope 示例 |
| --- | --- | --- |
| 独立策划分析 | requirements | `{"operation":"analyze"}` |
| 开放组团任务书 | requirements | `{"operation":"program"}` |
| 空间组织意图 | topology | `{"operation":"organize","brief_revision":1}` |
| 组团试排与选案 | layout | `{"operation":"compose","organization_revision":1}` |
| 复核当前平面 | floor_review | `{"floor_revision":1}` |
| 新设计与审查 | ground_delivery | `{"operation":"design","review":true}` |
| 局部改案与复验 | ground_delivery | `{"operation":"revise","review":true}` |
| 重新采用历史版 | ground_delivery | `{"operation":"revise","review":true,"restore_revision":1}` |
| 查询当前方案 | read_state | `{"keys":["floor_layout","floor_review_report"]}` |

以项目实际版本替换示例中的 1。交付类型规定要检查的成果，委派与工具选择由模型完成。普通逐房间清单继续用 requirements 的 draft 或 revise、spatial_topology、plan_delivery，面积任务继续使用 area_review 或 area_delivery。单纯提出自然语言问题时仍需调用方区分普通对话与需要正式验收的任务。

## 设计成果的关系

1. Analyst 把已给条件、推导结果和假设纳入 design_brief。开放科室委托附带 ground_program，记录全院配置、首层分配、房间清单、面积依据和待核问题。概念用地带有明确标记，不覆盖真实场地。
2. Topology 以 ground_organization 表达入口服务、临近关系及偏好。模型候选只用作建议。Layout 复用分层策划、场地方位、组团拼接、局部修订和几何评测，形成 ground_study。首层 floor_layout 仍使用同一成果键，以 schema_version 区分 v1 逐房间与 v2 组团。
3. Lead 和 Layout 分别测量选定版本，Reviewer 通过自己的发布权限生成 floor_review_report。按实际任务比较室内行程，室外段另列。完成标准核对角色、工具回执、版本和独立测量。未审查的设计不能引用之前的结论。
4. 局部调整以当前报告和正式平面为依据，保留不可处理项。历史重选重新测量并发布，保留旧版。任务可从当前有效成果继续。上游改变时，旧成果只能作历史参考。

这些依赖只在相关任务中使用。J 的面积冲突只调用 Analyst。B 的对读没有委派，重选仅调用 Layout 和 Reviewer。完整设计才需要覆盖全部专业交接。


## 范围和基线

2026-12-20 从干净的 main 提交 `13ad324cecad5c169fded7549e570ed9516f32aa` 检出独立工作树 `D:/mediplan-phase1`，分支 `dev/mediplan-v2-phase1`。Core 树为 `3b95ebb78af9baed3025f68f198b656682826631`。仅修改 z-MediPlanAgent 后端、测试和交付文档。只读复用同一基线的 m-GCN模型、原 Python 3.12 环境和本地凭据配置。新库、运行记录和缓存使用独立工作树的 workspace。未合并、推送或运行 Rhino。

## 入口与能力审计

| 角色 | 正式入口基线 | 第一阶段的验收重点 |
| --- | --- | --- |
| Lead | CLI 和 Studio 均调用 mediplan()。可委派四个角色，有并行、续办和独立平面测量。任务种类由调用方提供，未分类任务没有交付标准 | 用不同自然语言任务检查实际委派、已有成果复用、失效及续办 |
| Reviewer | 只可读项目、两份面积清单及报告，工具为 check_area 和 publish_area_review，委派范围仅 schedules | 让现有面积任务继续运行。正式平面按版本和真实门洞审查。单独核验反馈、适用范围、原任务保留和复验 |
| Layout | layout_tools、layout_network 和 layout07 注册。floor_layout v1 的交付要绑定候选、核验几何并复算，空间须与拓扑实例一一对应。已有局部门洞修订 | 让 Layout18 新任务进入同一图和成果系统。保留标识、位姿、实测、改案，不把冻结候选当新设计 |
| Analyst | 支持分析、草稿、发布、专业知识和外部搜索。读取 project 和任务书等，无权发布平面 | 核对场地起步、依据、假设、预算和案例检索降级 |
| Topology | 支持空间语义、v4 实例、预测、候选采纳和反馈。精简网络发布仅支持单入口患者路径 | 核对入口服务、软关系与硬约束、几何回退，核查模型调用回执 |

Layout16 负责分层策划和流线，17 负责场地方位与分区拼接，18 使用诊区统计、关系建议、试排和改案。tools/layout18/agents.py 使用独立研究装配。其 program、organization、study、selection 及 review 与正式 v1 成果不等价。Reviewer 两册各 8 页及 HTML 展示的是选案与六案回放。experiments/reviewer/replay.py 读取归档，不能据此证明 Lead 已经自主完成改案。既有实验与正式执行独立记账。

## 执行顺序和公开验收接口

1. 1B 通过 mediplan() 验证 Lead 委派、Reviewer 专属工具、报告发布与交接。用 Store 验证版本依赖和失效。用实际门洞路径、服务对象和室内外长度检查专业计算。脚本模型只验证协议。
2. 1C 在正式图内复用 16 至 18 的能力，核对新输入、候选、局部改案和复验。
3. 1D 至 1G 按真实失败修正 Lead、Analyst、Topology 及成果传递，验证单项委派、连续对话及异常恢复。
4. 1H 在独立库中运行至少六个新设计委托和专项、多轮与失败测试。记录原始输入、模型、版本、调用、耗时、退化和未验证项。
5. 1I 交付接口说明、证据索引和实际图册，逐条判断是否具备后续集成条件。

上述顺序用于研发和测试。实际设计由模型按任务决定委派和返工。阶段记录见 [验收记录](Acceptance.md)。

## 验收结论

| 计划中的验收项 | 本轮判断与依据 |
| --- | --- |
| 1、2　角色注册和自主委派 | 通过。五个角色进入同一正式图，完整设计、分析、只读和重选有不同的真实协作记录。任务完成类型仍由调用方声明 |
| 3　不完整需求策划 | 达到阶段目标。E 在没有科室表时主动策划，I 从纯文字起步。H、H-2 没有尺寸参照时未交付，J 对矛盾条件保留决策请求 |
| 4、5　拓扑与正式平面 | 通过。组织意图、候选与落地几何分别记录。八案各形成三份新候选。L 独立使用 GCN，46 对全局建议只有 1 对实际直接开门，不能据此认定预测改进了几何 |
| 6、7、8　审查、反馈和连续修改 | 通过所测任务。B 组保留 76 条任务，穿候诊从 5 降至 3，洁污接触涉及的污物路径从 2 降至 1，医护均程增加 1.200 m。完成历史重选与独立复验。复杂混合回滚未验收 |
| 9、10、11　规模、用地及系统独立性 | 通过。新委托覆盖 42 至 126 个平面空间、单入口与多入口、狭长、折形、斜向、切角和禁建区。正式运行不调用废弃系统，不读历史候选替代新设计 |
| 12　版本、依赖和恢复 | 通过所测任务。预算追加、模型中断重试、等待输入、上游失效及失效报告拒绝均有记录。多用户并发在线项目尚未压测 |
| 13　Rhino 交接 | 具备后端联调条件。命令行可导出经过复核的真实几何、场景和问题引用，事件沿用正式运行图。未做宿主验收 |
| 14、15　真实联合验收和失败记录 | 通过。归档 8 个独立委托、B2、L，以及异常及专项回执。按指纹重测 10 份正式方案。自动回归、历史回放、脚本回复和在线委托分开记录 |

**主要限制**　八案合计 978 次模型完成回执，其中七案曾续办。大项目和多轮任务的重复读取与存储开销仍高。曾出现模型文字与正式指标不一致，自动导出只采信受检成果。外部案例数据存在单位转录风险。建议第二阶段优先在 B、E、F 上完成几何、坐标和版本一致性联调，继续保留专业人员对工艺、净宽与规范的复核。

## 本地回退节点

| 阶段 | 提交 | 成果 |
| --- | --- | --- |
| 1A | ff1dd1ff | 基线及正式能力审计 |
| 1B | cc0e69e9 | Reviewer02、失效保护、同口径复验 |
| 1C | cba66016 | Layout18 正式接入和组团设计 |
| 1D | 3306c6c2 | 角色授权范围内的摘要 |
| 1E | f41e4b91 | 场地假设、项目保护与证据 |
| 1F | a9e2789f | 按实际服务面修订与复测 |
| 1G | 90716a9f | 历史方案重选 |
| 1H | 0f13bebf、989ac0de、4cf345fb | 统计口径、候选摘要、在线记录与图册 |
| 1I | a22b42fa | 当前及历史场景导出、交接和测试 |

分支只在本机保存，主工作树仍在原始基线。工作树内的项目数据库、知识索引和调试文件不随 Git 提交复制。正式交付位于本目录，离线复算与重建图册的命令见 [Acceptance.md](Acceptance.md)。
