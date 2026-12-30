# MediPlan V2

[React 前端与本机预检](frontend/README.md) · [知识库加工、冻结 MLP 与历史实验](research/README.md) · [研发记录](docs/开发进度.md)

本目录维护唯一的应用后端。浏览器端可以独立演示四角色协作，也可以提交真实文件进行离线检查。演示进度不代表正式任务状态。模型权重与训练仍由同级 [MediGraph](../m-MediGraph/README.md) 管理。

**Windows 和 macOS 均支持缺项委派及四角色完整设计。** 两种任务分别授权。见[个人研究安装](#个人研究安装)。开发目录默认离线。已安装的任务继续使用各自审核时的构建和权限。

## Core 与 Shared 如何分工

| 位置 | 职责 |
| --- | --- |
| [core/handoff.py](core/handoff.py) | 委派身份、可见成果、已读证据、回执核验和待处理反馈 |
| [core/engine.py](core/engine.py)、[core/runtime.py](core/runtime.py) | 按授权与当前任务决定可用工具，调度角色与执行工具 |
| [core/store.py](core/store.py)、[core/receipts.py](core/receipts.py) | 预扣、原子提交、换版、等待、恢复和回执回读 |
| [shared/](shared/) | 委托解析、知识索引、MediGraph 聚合预测、场地与几何、独立复核、绘图 |
| [agents/analyst/](agents/analyst/) | 策划假设、服务量与工位核算、房表和行程核验 |
| [agents/layout/layout_engine/](agents/layout/layout_engine/) | Layout 专属的候选搜索。Lead 和绘图通过 [shared/spatial/verification.py](shared/spatial/verification.py) 复核，复核不重新求解 |

绘图命令统一为 `python -I -B -X utf8 . draw RECEIPT_ID`。[应用入口](app/drawing.py)读取原库的选案回执并保存 SVG。[公共绘图能力](shared/drawing/)只处理已核验的数据，不加载四角色或调度器。已安装的旧构建沿用各自的入口。

### 从任务书到空间组织

Topology 的 `predict_access` 默认采用 MLP。显式传入 `method` 可改用 GCN 或 Frequency。前两者调用仓库内 MediGraph 的冻结推理入口，在 Windows 使用 `.venv/gcn-win/Scripts/python.exe`，在 macOS 使用启动 V2 的 Python 环境及其中的 Torch。两端均使用 CPU 和 `experiments/phase09-independent/frozen/20261207/` 中的相应权重。启动前核对入口和运行记录，推理端核对冻结权重、词典和先验。缺少依赖或核验不通过时停止本次预测，不切换模型。单独复制 V2 时，神经网络推理仍需配套研究环境。

MLP、GCN 返回冻结入口按全局排名选出的候选，`ranking_logit` 是原始排序分，可为负数或大于 1。Frequency 保留已核验的全对平滑频率与样本支持数。两种分数不能直接比较。原始模型摘要、版本与分数含义随预测成果留在本机。候选不决定门位和通行权限。Topology 评议后发布组织，Layout 对照实际几何和行程检查，Lead 根据证据决定退修和验收。

## 从原始任务书开始

在 V2 根目录用 Python 3.12 执行。前端也可直接调用 [app.commission.intake](app/commission.py) 和 [app.launch.launch](app/launch.py)，共用同一个 `project`。签发授权、读取服务凭据及执行正式任务归本机操作端，前端只传文件、已核输入和任务标识。以下 macOS 示例只在本机检查，不调用模型。

```sh
mkdir -p workspace/temp/intake
python -I -B -X utf8 . intake --brief "$brief" --site "$site" > workspace/temp/intake/project.json
python -I -B -X utf8 . view --stdin < workspace/temp/intake/project.json
python -I -B -X utf8 . check --design --stdin < workspace/temp/intake/project.json
python -I -B -X utf8 deployment verify --stdin < workspace/temp/intake/project.json
```

先将 `brief` 和 `site` 设为待审原件路径。最后一条在独立临时副本实际签名、验签，并核对四角色请求摘要。它不安装服务、不访问正式账本或发送凭据。

Windows 也可以单独检查文本、另附工程试验场地、检查已导入的本地资料或定位证据。

```powershell
$python = 'C:/ProgramData/anaconda3/python.exe'
$brief = Read-Host '本机委托文件路径'
& $python -I -B -X utf8 . check --brief $brief
& $python -I -B -X utf8 . check --brief $brief --site examples/site_engineering_only.json
& $python -I -B -X utf8 . knowledge status
& $python -I -B -X utf8 . knowledge search '综合医院 5.2.4 单人诊室'
```

将最后一条命令的命中 ID 传给 `knowledge read ID`，可在本机查看版本、PDF 物理页、原件相对路径和加工转录。表格、设备、数字和适用条件仍需打开原页核对。`knowledge search` 使用空格分词、各词均命中，最多返回五个定位。无匹配为 `no_match`，资料缺失或摘要漂移拒绝读取。

首次从获准的本地数据包执行 `knowledge import 数据包目录`。包内应有 `documents/` 下的 PDF、`processed/metadata/inventory.json` 及其 products.chunks 指向的 `processed/chunks/.../units.jsonl`。仅处理通过质量检查的活动版本，核对 PDF 摘要、文档标识、批次和物理页，拒绝目录跳转。导入保留原件和转录索引于已忽略的 `workspace/knowledge/`，全包成功才切换活动清单。缺少某一原件时不要用空文件补齐。更新、撤回用重新审核的数据包导入，旧文件仍可留存，只有活动清单提供检索与引用。运行时不加载原库代码、数据库或加工环境。校验不能替代资料版权、转录质量和规范效力核准。

- `intake` 接受 UTF-8 Markdown、文本、DOCX 或有文字层和常规线框表格的 PDF。PDF 按页保留正文和表格行，换行不改变表格列。页码和明确标识的矢量总图有单独提示，场地几何仍须另传。扫描件、缺字映射、合并单元格等无法可靠转录时，请使用可核对的 Word 或文本。Word 仅抽取正文和表格，保留单元格与段落边界，不解析内嵌图纸。`source_sha256` 对应读入的 UTF-8 正文字节，Word 和 PDF 的哈希对象是转录结果。同一委托的不同格式应先对照策划事实，不能互换已签准的输入。场地可用米制 JSON，或包含唯一闭合 `SITE`、`OP-LIMIT` 和可辨认 `ENTRANCE` 三角标记的米制 ASCII DXF。靠近设计边界的箭头记为 `suggested`，实际门位仍需设计和核验。图层、单位和边界不明确时停止。
- `view` 显示可送审的委托与场地。地名、标准编号和换行处理仅影响模型可见文本。必须核对这份内容，特别是仍可能识别项目的线索。如处理前后业务事实有差异，设计预检拒绝发送。`check --design` 将 `project_view` 摘要纳入新授权。每次发送同时核对原始项目和送审视图。此范围支持各有 3 至 256 个顶点的闭环，不补点。旧授权沿用各七点含闭合点的限制。额外柱网参数仅限本地检查。
- 缺场地时可先用 `check` 做策划检查。正式执行应选缺项即停或任务书发布即停。项目摘要、审核视图或构建改变后，应按新的授权范围复核。
- 表格按列提取用途、参考数量、分层客流及行程场景。Analyst 可用 `plan_demand` 的空提案读取用途短引和来源。服务负荷取 `service=true` 时独立核工位，不重复计入到访总量。场景行程须以 `scenario_source` 关联，分支按主体及站序核对。覆盖数不能证明不同科室可共享、路径无交叉或门位合规。

只核需求与知识时，签名范围须明确指定 `stop_after=wait_for_user`（准备继续）或 `stop_after=gaps`（最终封存）、`parallel=false` 和可披露的片段 ID。Lead 仅有 `delegate`，Analyst 仅有 `read_commission`、`search_knowledge`、`read_evidence`、`report_planning_gaps`。不授予发布或其他角色工具。预检核对资料和披露条件，不产生授权。无标题的段落以经过原件版本和内容核对的 ID、物理页与段偏移定位。检索和读段均省略空标题，正文仍需通过隐私检查。

缺项须来自同一委派、同一版本，并有至少一个获准片段先检索、后读取且实际进入本任务序列化输入。Lead 在本地核验回执，不另发请求。Core 在同一事务记录缺项与等待或封存状态。核验通过只说明交接和来源可追溯，缺项判断及依据适用性仍需复核。

## 用户补充资料后如何继续

用 `usage --stdin` 提交 `{"job_id":"原任务号"}`，先核对全局版本 `revision` 和状态。

| `state` | 可执行操作 |
| --- | --- |
| `waiting_user` | 查看 `feedback.gaps` 和 `project_version`。仅此状态可新增补充资料。等待期间不扣次，无终态回执 |
| `paused` | 核对 `pause` 的原因。按[额度恢复流程](#本轮额度用完后如何继续)继续原委派，保持已接收的资料不变 |
| `sealed` | 用 `receipt --stdin` 只读回查。包括 `gaps_reported`、阶段发布、最终决策、阻断和总额度耗尽。不能重开 |

未标出上述状态时，检查活动会话和最后一次送达情况。不要把异常中断当作正常暂停。若缺项报告正好用完明确签准的任务总额，Core 封存为 `gaps_reported`，保留反馈。

1. 保持原始 `project` 不变。在顶层与 `project` 并列放置完整的 `supplements` 数组。原项目为第 1 版，首次补充从第 2 版开始。以下仅示范数组格式。

   ```json
   [{"version":2,"text":"内科日量64。"}]
   ```

2. 用 `check --stdin` 核对原项目摘要、补充资料摘要 `supplements`、新输入版本和需求。每次等待仅能在原数组末尾追加一条，不能重复、跳版或改写旧条目。支持 UTF-8 文本，不替换场地、原文或来源摘要。冲突条款保留待核，不能用补充覆盖原硬约束。
3. 重新取得签名。沿用原 `job`、`project` 和 `build`，使用新 `decision`、`action=resume` 和 **补充前** `usage.revision`。签名中的 `scope.supplements` 使用 `check` 返回的全量数组摘要。重新批准工具、证据、披露、有效期与本轮额度。至少需要 Lead 的 `delegate` 和 Analyst 的 `read_commission` 或 `audit_program`，并满足所选阶段权限。
4. 将同一份输入附上授权，执行 `preflight --stdin`，通过后再执行 `resume --stdin`。正式准入才核对任务库、等待凭据和历史版本。失败时事务回滚。补充成功后，`revision` 与 `project_version` 各加 1，Lead 按新输入重新委派。后续恢复须重送已接收的完整数组并核准摘要，可用 `usage` 比对。

旧成果的版本号保留用于追溯和递增。凡依赖旧项目的草稿、任务书、关系候选、拓扑、布局和退修意见都从可用数据中隐藏。只有当前 `data` 中的成果可参与工具调用。新输入不恢复旧任务的聊天内容，也不重置累计用量。

## Analyst 需求策划

新委托若要在请用户确认前先算出分科需求，执行检查时显式加入 `--plan-demand`。在确认片段可披露后，按[个人研究安装](#windows-个人研究安装)登记这份新审核清单。旧项目仍保留原工具范围。

```powershell
python -I -B -X utf8 . check --brief $brief --wait-evidence $id1 --wait-evidence $id2 --plan-demand
```

首次检索未命中时，允许按获准文档名或标题重新检索。目录词不计作读过的依据。Analyst 读到依据后可调用 `plan_demand`，核算完成才能提交缺项。通过 `usage` 读取 `feedback.planning`。该记录随本次等待回执核验，不发布草稿或任务书。

| 字段 | 如何理解 |
| --- | --- |
| `facts`、`sources` | 从用户委托和逐版补充中识别的明确数据。每个值指向输入版本和从 0 开始的条款序号 |
| `derived` | 用明确条件算出的工位效率和工位下限。分科占比仅以列出且日量齐全的科室为分母 |
| `scenario`、`confirm` | 模型提出的待确认方案。假设限于缺少的开诊时长、单次接诊分钟数，另可引用同轮读过的单间诊室日服务量区间。房间区间只供策划，不能直接写成硬约束 |
| `needs_user`、`open_categories` | 分科仍缺的条件，以及本轮允许向用户提出的问题类别。`feedback.gaps` 是 Analyst 实际选择的类别 |
| `evidence` | 本地片段 ID、版本、页码、段偏移和正文或说明属性。按 `slot` 与引用关联，不复制整段原文 |

例如，委托写明“内科日量192，首诊峰时22，其他峰时6，开诊8小时，每人次15分钟”。每工位每小时接诊 4 人次，日量至少需要 6 个工位，合并峰时负荷至少需要 7 个工位，取两者较大值。工位数不直接等于诊室数。也可提供“每工位每小时4人次”。缺项不能用零替代。相互冲突的分科条件阻止该科核算及跨科占比推导，未识别的条款仍需人工核对。正式发布还会重新核对委托中的服务时长和效率。

### 按用途分批交付房表

经审阅的表格委托里，Analyst 可从 `plan_demand` 的 `departments_for_proposals` 读取可试算的科室原名和条款编号。临床服务时间仍须有依据并注明是否待核。

同一任务、同版委托和相同权限下，Analyst 可从当前回执或 `planning` 回读最近一次成功核算。`prior_trials` 保留本版其他科室最近的待核方案。失败、可恢复暂停和同版重新委派不会清空试算。换版后重新核算。系统只保存工具返回的结构化结果，未提交的构思无法恢复。

首次 `audit_program` 可先存总量、至少一个服务组的负荷、来源与假设，也可同时交一小批 `room_batches`。仅保存负荷时允许留有未分配量，续批只能保留或缩小差额。按 `data.draft.pending_review` 核对当前问题和差额，按 `unlisted_functions`、`room_shortfalls` 补齐用途和间数。每批注明草稿版本、科室、用途、原文短引、数量、编号前缀、每间面积范围、工位数和通行主体。工具按数量展开为逐房清单。

只有正式发布的 `brief` 能供 Topology 使用。跨区同名用途要逐区落实或说明共享。调整首层或分科估算须注明原量、试算量或合并去向、理由和待核事项。场景行程核对能从原文识别的有序站点。带 `review_required` 的叙述仍须复核分支和专业适用性。Lead 可用 `request_revision.topic` 将问题类别交给责任角色，原始理由保留在本地。

## 分层策划如何传给 Topology

Analyst 沿用 `audit_program` 和 `publish_brief`。有院级或单层指标、分组、面积目标、观察位或室外要求时，程序从原始条款和当前房表派生 `spatial_program`。草稿和任务书在本机的 `audit.spatial_program` 留存同一结果。获准读取对应文档的角色在 `data.draft.spatial_program` 或 `data.brief.spatial_program` 查看重算核对后的摘要。模型不能直接填写或替换这个摘要。

| 位置 | 填写和回读 |
| --- | --- |
| `rooms[].group` | 可选的科内组团。按科室和组团名共同识别。未声明时归入该科室的未分组项，共用房间只计一次。不据此规定边界、位置或连通 |
| `rooms[].observation_places` | 本房短时观察位数，单独核对。工位 `positions`、全院床位均不抵数。明列用途待核且不得分配接诊能力的房间必须保留，工位填 0 |
| `basis.area_targets[]` | 科室 `department`、可选组团 `group`、使用面积区间 `min_area` 与 `max_area`、依据 `source`。修订时交完整目标表，省略则沿用。拒绝重复或倒置的目标，未匹配的目标不能随任务书发布 |
| `hospital` 和 `floor` | 分别列出全院床位与总建筑面积、本层室内数量、使用面积合计、工位、观察位及单层建筑面积目标。来源下标从原委托的第 0 条开始。建筑面积未核实时保留 `gross_status=unverified` |
| `departments[].groups[]` | 通过 `room_indices` 回到本版房表。按科室和组团各自汇总 `use_area_m2`。有目标时，`area_review` 标出目标下标、区间关系及相隔面积。区间重叠只表示仍可协调 |
| `outdoor` | 单列室外用途、数量、来源、参考面积。多项合计参考值只记录一次，不分摊到各处，不作为室内面积或强制尺寸 |

发布前，`unconfirmed_capacity` 指向待核房间被计入供给的工位字段。`observation_mismatch` 表示总量或单房位数错误，`observation_distribution` 表示分配范围未覆盖或分科总数不符。回查 `floor.observation_allocations` 的来源、成员和实际位数。条款识别范围见[来源解析](shared/program_facts.py)。仅识别有明确表述的要求，未抽取的业务条件仍须核对原文。

Topology 发布时从本版组团、关系和接驳推导 `group_interfaces`。其中 `link_indices` 指向跨组实体接面，`indirect_link_indices` 单列间接通路，`entrance_indices` 指向本组的接驳。均从 0 起算。角色无须重复提交。分批换房仍用 `draft_version` 和 `replace_ids`，汇总按当前完整草稿重算。依赖旧版的任务书、拓扑和布局随之失效。

默认矩形求解器只表达室内矩形。明确要求保留室外功能时，必要条件通过后仍会返回 `unknown / outdoor_geometry`。按[未决复核](#layout-未决后的复核)处理。仅有建筑面积目标时，室内候选必须保留 `gross_area_review`。另有[室内外划分研究入口](#室内外划分研究入口)，仅供隔离离线实验使用。

## 专业角色直接沟通

在签名的 `tools` 中给至少两个专业角色分别加上 `discuss`，保留各自获准的委派目标所需工具、Lead 的 `delegate`，设置 `parallel=false`。只有委派中的专业角色能发消息。Lead 负责正式委派、重大变更和最终验收，不替专业角色转述。

专业角色单独调用 `discuss` 后交回 Lead。Core 在收件方下次获委派时直接提供 `discussion`，Lead 无须转述。仅发送方、收件方和 Lead 可见。待答消息允许跨暂停恢复。规划问题绑定项目版本，涉及房间时还绑定任务书版本。发布预测不会移除同版房间问题。上游改版使任务书失效时，旧房号下标随即退出当前收件箱，历史消息留在本地回执。

- `to` 指定获准的另一专业角色，`project_version` 取本版项目号。答复用 `reply_to` 引用上一条消息的 `id`，沿用主题与范围，收发双方对调。每条消息只接受一次直接答复。禁止自由文本、私有证据和代发委派。
- 策划议题沿用需求类别。Topology 与 Layout 还可在当前 `brief_version` 下核对空间问题。`room_indices` 从本版 `data.brief.rooms` 的 0 开始。门、窗、相邻、分离、面积和通行仍用一至两个下标，答复保持顺序。
- 房间集合 `room_set`、功能组团 `functional_group`、候诊服务 `waiting_service` 和公共交通 `public_circulation` 须列出至少两个不同下标，答复可换序，不能换成员。整体议题 `building` 引用本版任务书全体空间，省略下标。这五类议题均填 `basis`。发起用 `clarify` 或 `feedback`，可用 `agree` 确认或 `escalate` 升级。不能填 `option` 或用两房仲裁。答复不发布关系，不证明设计要求已落实。

收到待答消息后，Lead 可在 `delegate` 的目标枚举中选择收件方的专门答复任务。这个选项仅向获准接收且确有待答消息的专业角色开放。此时收件方只能用 `discuss` 引用原消息答复，不能代发委派、改写成果或求解。答复结束后，Lead 再决定如何分派设计工作。

### 反建议、分歧与正式退修

当多个方案各有取舍，且另一个专业的判断可能改变选择时，角色可主动发起协商。证据充分时可直接发布，不要求每项任务都有消息。

1. Topology 和 Layout 就两房关系发起 `propose` 时，可用 `option` 表明具体做法。沿用既有关系类型 `door`、`controlled_door`、`window`、`wall` 或 `indirect`。房间下标取本版任务书，不能把未经核验的提议当成硬约束。
2. 接收人可以同意、提出异议、给出反建议或升级。反建议 `counter` 必须同时提供不同的 `option`、`basis` 依据类别和原消息编号。依据类别仅允许通行权限、行程、接面、分离、面积、入口、场地和业务。不得以改换理由重复同一讨论中已提出的做法。
3. `disagree` 保留异议，允许继续提案或提请 Lead 处理。`agree` 表示达成专业意见，`escalate` 表示需要 Lead 决定。明确同意的具体关系必须落实到当前有效的拓扑，候选仍需独立复核。
4. 当争议有具体备选关系且尚无候选时，Lead 可以使用 `request_revision` 的 `arbitration` 枚举。用 `review_id` 指向异议或升级消息，`adopt_id` 指向同一讨论中的原提案或反建议。目标限 Topology，`affected` 填原两房 ID。引用当前任务书、拓扑或布局版本。裁决只给出修订方向，不能替代 Topology 发布，也不能放宽硬约束。涉及用户委托的变更先请用户确认。
5. Core 在工具声明和最终写入时分别拦截未答问题、未解决分歧和未落实的具体意向。Lead 的裁决须在其后的有效拓扑中落实。只有当前布局有候选时才提供检查、选案和明确退回操作。封存后不可重开。

Lead 收到任务书时，若 `brief.draft_version` 等于 `versions.draft` 且冻结内容和原草稿逐项相同，披露检查完成后只发送任务书和版本引用。本地草稿、依赖和发布回执不变。出现新草稿时重新显示有效草稿，过期任务书退出当前数据。

### Topology 如何比较空间组织

新构建的 `check --design` 将 `compare_organizations` 列入 Topology 的可申请权限。角色只会看到已获准且前置成果齐备的工具。比较和预测需要当前任务书。按预测发布时还要有同版候选。相同语义可按房表下标组成 `semantic_groups`，每房只能出现一次。Topology 负责取舍，允许拒绝候选和提出模型未列出的连接。相同起点、授权、类型和理由可用一组终点，逐对展开核验。

只有 Lead 明确委派独立设计且本版尚无预测时，才可使用 `publish_design_organization`。说明依据后接受相同的场地、权限、接面及行程检查。成果标明 `AI_design`，不生成预测记录。已有预测时不得绕过评议。旧任务的签名及安装副本保持原样。

比较时提交 `brief_version` 和至少两份 `options`。每份含完整 `links`、`entrances`，可附 `journey_routes` 与 `waiting_services`。程序逐案核对房号、入口、逐门授权、面积、行程、候诊范围和矩形接面。无需先生成预测。比较不改写共享成果，不代表正式发布或几何可行。

| 回执 | 含义 |
| --- | --- |
| `necessary_checks_passed` | 当前必要条件未检出矛盾。先核对 `assigned_entrances` 指定接驳的行程数和 `waiting_pairs` 服务房对数，再比较 `journey_doors` 与 `waiting_doors` 的门段总数。二者可重叠，不能相加当总行程。核对 `outdoor_pending` 和 `circulation_pending` |
| `rejected` | 保留不通过的类别。继续检查其他提案，不把失败从比较中删去 |
| `unresolved` | 当前表达无法完成检查，不给出通过或不可行结论 |
| `same_as` | 对应同一任务书下等价提案首次出现的零起始下标。换理由、倒转无向边或重排列表不算新组织。有序途经点的顺序仍有意义 |

正式选定组织后仍须通过 `predict_access` 和 `publish_topology` 的原有版本及预测评议检查。比较不会自动选门数最少的一份。Lead 保留正式委派、重大变更和候选决定权。

### 指定到达与候诊服务

以下两组参数在比较与发布时含义相同。未声明的室内行程仍从原首站开始，不补造室外段。各路径只用该主体获准的普通门和受控门。

- `journey_routes[]` 的 `journey` 引用任务书行程 ID。指定 `entrance` 时，从接驳绑定的建筑门所在房间起算。可用 `via` 依次列出到首站前的中间房号，不能脱离入口单独声明。可另用 `avoid` 列出整条行程须避开的房号。每条行程至多一项。
- 委托中可精确匹配的有序行程如“患者从候诊厅到诊室，避开设备间、处置室”，按主体和站点匹配。程序按功能名找出全部对应房间，和 `avoid` 取并集。省略可选字段不能撤销原文要求。能找到避让路径只证明这条路线可用，不证明所有主体物理隔离。
- `waiting_services[]` 的 `room` 是候诊房号，`serves` 是服务房号集合，可跨组共享。每个目标均须有患者通路。若该候诊室是患者行程的非末站，至少一个后续站点须在申报范围内，无须直接开门。原文明确要求各候诊区都有服务对象时不能漏掉任何一处。
- 完整行程保存在本地 `measurements.journey_paths`。有明确先后站点的候诊服务从已核验行程中截取对应段落，保留途经站点和禁穿条件。`waiting_journeys` 列出同一服务房对对应的所有行程 ID，`waiting_paths` 展示第一条对应路径。若没有匹配行程，则单独检查患者连通性，行程引用留空。未落实到房号的文字分流要求保留原条款下标 `circulation.review_sources`，回执标注 `circulation_review` 待复核。

### 拓扑发布前的几何预检

[`publish_topology`](agents/topology/__init__.py) 先核对依赖版本、候选评议、通行授权和入口，再与 Layout 共用[必要条件检查](shared/spatial/precheck.py)。发现第一项可证明冲突时返回 `invalid_organization`，保留原版本及其有效下游成果。未发布的草案不会触发 `topology_ready`。程序不替角色改关系或面积。

| 冲突码 | 检查依据与处理 |
| --- | --- |
| `minimum_exceeds_buildable` | 房间最小面积之和超过可建多边形面积。Topology 可在获准时向 Analyst 反馈本层范围问题，由 Lead 协调复核任务书。改变硬条件须先请用户确认 |
| `journey_no_door_path` | 指定主体在行程相邻站点间没有授权门路。核对所指行程和缺失的那一段 |
| `arrival_not_authorized`、`arrival_no_path` | 指定接驳为出口或没有该主体权限，或按途经点到首站没有合格路径 |
| `journey_avoidance` | 有通路，但避开指定空间后无可用路径。保留禁穿要求，复核门和交通组织 |
| `waiting_service_missing`、`waiting_service_mismatch`、`waiting_service_no_path` | 缺失候诊服务范围、与患者后续站点不符，或没有到目标的患者门路 |
| `indirect_no_path` | 排除房对间的直通门后，无法满足声明的间接通路。逐门核对沿途权限 |
| `room_without_entry_path` | 所列空间没有任何同一授权主体从入口到达。核对入口绑定及连通关系。场地 `role=exit` 的接驳保留实际出口，不能作为到达起点 |
| `rectangle_contact_conflict` | 四个空间两两需要有长度的接面。在每房一个轴向矩形的表达下，四房必共享一点。内部不重叠时四房各占一个象限，对角两房只能共点。门、受控门、共墙与传递窗都占接面，间接通路不计入 |

本地错误回执 `precheck` 关联项目、任务书、预测版本及原始冲突。只有签准同角色纠错时，原委派才能在 `details` 看到具体位置。`room_indices` 和 `journey_index` 是本版任务书中从 0 起的房间与行程下标，`path` 指向提交字段。每次最多展示 8 条明细，每条最多 8 个房间下标。关系类型和主体取工具枚举，面积差额按平方米显示。其他授权只给冲突类别，不回送草案、自由文本或完整证据。

预检不搜索坐标。通过发布仍需 Layout 求解和独立复核。已发布的旧组织进入 Layout 时仍受同源检查，保留有证据的正式退修。

### Layout 如何局部试排

矩形求解时，可在当前组织已有接面上用 `trial_layout` 指定一组相对方向。每项由本版房表下标 `anchor`、`room` 和相对侧 `side` 组成。用 `x_min`、`x_max`、`y_min`、`y_max` 指定后者靠前者的哪一侧。工具回报是否排成、实测共墙毫米数及搜索进度，不发布版本。Layout 可以换侧比较，采用时将同一组决定交给 `solve_layout`，正式求解后仍须独立核验。试排失败不证明整份组织无解。多边形实验入口不使用这些矩形方向。

### Layout 未决后的复核

同时获准 `autonomous`、`repair` 和 Lead 退修时，首次求解或上次正式退修后责任角色已换版的求解，可以把下列 `unknown` 摘要交回 Lead。此时 `blocked=false` 表示可以继续协调，候选列表仍为空。仅有普通授权时保持原阻断行为。无效输入、求解器异常、复核失败和未识别故障不进入这条路径。

| `conflicts[].category` | 依据和处理 |
| --- | --- |
| `search` | 尝试耗尽、累计工作量受限或本轮没有找到可复核布置。启动过搜索时提供 `attempts` 和 `deepest_placed`。不据此判无解 |
| `representation` | 原型开口与柱跨的限制、非整毫米生成尺寸或当前表达不支持的内容。原始字段路径保留在本机 |

Lead 只能基于独立证据，以 `source=layout`、当前版本和实际房号提请 Analyst 复核策划或 Topology 复核组织。接收方在 `revision.unresolved` 查看未决摘要，已证明冲突仍用 `revision.conflict`。当前未决布局有效期间，委派列表隐藏同输入求解。无有效路径时由 Lead 报告阻断。重复无进展仍会熔断，不得据此删房、删边或降低硬要求。

用 `usage` 核查两个层级。自主任务的 `monitor.roles` 分角色列出累计预扣、服务端实报用量、请求耗时、最近一步和最近有效进展。有协商时，`coordination.messages` 列出当前消息，`pending` 是待答编号，`decisions` 是答复链的结束消息编号，`lead_review` 是仍需处理的分歧或裁决，`awaiting_implementation` 是已同意但尚未落实的具体方案。编号对应原账本的步骤号。个人用量没有独立的固定上限。

### Layout 怎样尝试闭合接面

[求解入口](agents/layout/layout_engine/__init__.py)调用[同一套搜索](agents/layout/layout_engine/search.py)。共墙、门和传递窗都需要有长度的接面，同一房对只计一条邻接，间接通路不计。候选顺序分两步。

1. 当接面房对数不少于房间数时，先试墙端对齐。起排参考可建范围与对应的入口来向，随后优先处理同时接触多个已放房间的空间，再考虑较早形成的待接界面。每个局部位置先试两个不同尺寸组合。此轮共用每房四个面的试探额度，所有房间从同一个额度中取用。
2. 若尚未找到完整布局，在剩余额度内继续原有滑移、错位、尺寸枚举和回溯。首次广搜从面积带中部取样，扩大分支时也从面积下界附近尝试。面积带、短边、场地、门墙柱及行程要求始终生效。两种搜索均以本版房表顺序打破同等条件下的平局，不用房号作为空间偏好。只换房号与重新排列房表是两种不同的试验。

每次求解至多 6,000 次局部尝试。每次实际调用几何构造前按当前试放房间数的平方累计工作量，沿用原最坏规模估算 `6,000 × 100²`。这是两两几何核对的工作量估计，不能换算成秒数、内存或模型费用。若完整放置一次的最低累计工作量就会超出该值，或实际构造中耗尽额度，返回 `unknown / room_budget`。超过 100 间可以启动搜索。达到尝试上限则返回 `unknown / attempt_limit`。

本机布局回执中的 `measurements` 记录尝试数、最大放置数、工作量及拒绝原因。有对齐尝试时另记 `aligned_attempts`。Layout 与 Lead 仍通过 Shared 分别复核候选。外发仅使用获准的摘要。专业协商由 `discuss` 传递，Core 核对角色、版本和意见落实情况，正式委派与选案由 Lead 完成。

### 室内外划分研究入口

默认应用、已安装任务和模型可填的工具参数保持原样。用 [agents.study_roles](agents/__init__.py) 在独立测试进程中成对装配 Topology 和 Layout。`rectangle` 使用原单矩形证明和接面搜索。`partition` 与 `propagate` 按正交多边形检查必要条件，后者增加前向检查和按冲突回溯。两者都要通过原有权限、行程、面积和版本核验。示例见[隔离交接](tests/test_layout_region_handoff.py)。

只研究几何时，向 [explore](agents/layout/layout_engine/study.py) 传入与矩形基线相同的 `site`、`brief` 和 `topology`。可选 `pitches` 按毫米列出横纵划分步长。省略时从本题面积带、短边和跨度推导。候选必须逐房复核，不能由网格大小代替房间尺寸。

新增两种离线装配方式，均遵守现有的几何预算和复核条件。

| 方法 | 适用范围 |
| --- | --- |
| `study_roles("adaptive")` | 研究均匀网格和可移动墙线。按已知尺寸、面积区间、开口及场地两端推导墙线。显式传入 `pitches` 时只核对指定的均匀网格 |
| `study_roles("auto")` | 根据室外要求、矩形接面反证和可用预算选择搜索。可用矩形时先尝试接面搜索，受阻后只用剩余额度尝试其他方法。实际选择见 `measurements.dispatch`、`trials` 及成功时的 `strategy` |

矩形路径仍是正式应用默认值。在研究入口中，`single_cell_mesh` 只排除所列候选域。`wall_capacity` 按原型开口核算可用墙长，Lead 退修时须包含对应房号。`square_capacity` 只对正交短边定义下被迫为正方形的房间成立。这些结论都不能证明任意建筑形态无解。

- `faces=[(0, 0, "r")]` 要求任务书第一个室外条目的第一个实例与房间 r 共享有长度的边。下标从零起。只表示接面，不能证明采光、开门或人员可达。
- `faces=[(0, 0, "r", 1500)]` 另要求同一条直边连续接触至少 1,500 毫米。该数字仅为试验输入。多个短段不相加。逐处实测见 `measurements.partition.outdoor` 中的 `longest_face_mm`。
- `revise` 使用同样的格式。在同次求解中追加接面意图，先尝试只移动对应室外区域。按具体冲突释放其他边界。在累计预算内找不到复核通过的新候选时返回未决，不交付旧解。
- `measurements.partition` 分列室内并集、内庭、外轮廓围合、各室外实例及实际接面。实际建筑面积缺乏依据时为 `null`。室外功能待审项为 `outdoor_use_review`。当前矩形图纸拒绝此类候选，研究入口不用于正式出图。

在 V2 根目录运行 `python -I -B -X utf8 . test`。参见[第四轮研发方案及对照数据](docs/第四轮Layout几何求解算法专项.md)。

### 多尺度联合试排

研究用的 [allocate](agents/layout/layout_engine/field.py) 从当前场地、房表、组织意图、可承担共享交通的空间和开间候选开始。由 [Topology 提案函数](agents/topology/contacts.py) 根据本轮接面及人员权限形成门图，保留原组织明列的接驳、联系和行程。每个候选都要重新通过 [Shared 复核](shared/spatial/verification.py)。不用于覆盖已发布的拓扑。程序级用法见[试排与反例](tests/test_layout_field.py)。

本轮 [A3 测试平面图](../docs/平面生成/2026-12-30/01-多尺度非均匀划分与组团交通联合生成/测试平面图.pdf)从独立研究回执绘制。常规已安装任务和原有绘图入口没有切换。混合开间原题的分区复验使用 `explore(method="adaptive")`，不调用矩形回退。

### 结构轴线和房间分隔

同一离线入口 [allocate](agents/layout/layout_engine/field.py) 在显式提供 `dimensions` 时采用独立的结构轴线与隔墙。保留原有 `site`、`brief`、`organization`、`connectors` 与提案回调。所有输入来自当次任务。未提供 `dimensions` 时保留旧对照方法，正式角色默认求解路径未切换。

1. [功能尺度建议](agents/analyst/scale_study.py)按用途和服务角色返回备选面积带、短边与目标尺寸，允许传入经核实的相对尺度统计。它不改动传入房间。研究时在建立独立草稿后重新核算 `spatial_program`。正式委托不能用试验值覆盖已确认约束。
2. `dimensions` 按房号给出两个目标尺寸，单位为毫米。每套 `pitches` 列出横纵两组候选轴距，单位为毫米。[propose_spans](agents/layout/layout_engine/bay_design.py)可按当次需求生成不同的备选序列。已有场地跨度限制始终生效。`outdoor_goal_m2` 只在没有室外面积参考时提供试验目标。独立柱网与旧方法的 `wall_span` 不能同时指定。
3. [分区](agents/layout/layout_engine/frontage.py)同时保留真实接面、通行和交通余量。跨内可再分隔，房间也可跨轴。封闭房间不得覆盖内部支点。相邻房间的[可移动隔墙](agents/layout/layout_engine/dividers.py)可以在两侧面积和尺寸条件允许时偏离原划分线。改动后仍须按实际开口复核全图。
4. 候选的 `frame` 记录结构轴线和允许内柱的共享空间。`column_grid.columns` 仅记录实际支点。独立复核会重新计算轴距、相交网格、边部支点和门柱关系。结果见 `measurements.structure`。轴距与房间宽度是不同的量。轴线交点、沿墙跨度或几何回读均不能证明受力和规范合规。

## 原有样例与安装

**V2 可独立离线核验五专科原题。开发源码未绑定宿主，真实调用使用独立安装。** [五专科纯数据委托](examples/commission_five_specialties.json)保留内科、外科、骨科、眼科、耳鼻喉科和共享业务，约 800 床及全院总建面背景、本层 3,000–5,000 m² 策划目标、合成 M 场地、六边退线、道路、四个接驳和场地预留。文件不含房表、供需答案或候选方案。[普通示例](examples/commission.json)仍为社区门诊、两处接驳和两组四点矩形。

原题取自本轮双源核对后指定的纯输入，按原始字节保存。文件 SHA-256 为 `8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891`，规范编码的 `project` 摘要为 `7383608556a509b7df244776f3322c7c57e263a7a175083bfcaabfbd396c7827`。两环各六个不同顶点，首尾闭合后各七对。计算视图只去掉一次闭合尾点，原始数据、版本摘要和出站字段不删点、不舍入。四处场地接驳及委托中对应的道路点均保留，不能替代实际建筑门位。

## 本机复验

在本目录使用独立 Python 3.12 和 [requirements.txt](requirements.txt) 中的依赖。本机已有解释器，以下命令无需下载、激活其他工程环境或配置模块搜索路径。

```powershell
$python = 'C:/ProgramData/anaconda3/python.exe'
& $python -I -B -X utf8 . check
& $python -I -B -X utf8 . check --example five-specialties
& $python -I -B -X utf8 . test
'{}' | & $python -I -B -X utf8 . preflight --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . preflight --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . run --stdin
'{"authorization":{}}' | & $python -I -B -X utf8 . resume --stdin
'{"job_id":"unit"}' | & $python -I -B -X utf8 . receipt --stdin
```

- 默认 `check` 应显示 `offline_checked`、`attempts=0`、`authorized=false`、`host=untrusted_host` 和 `outbound.reason=seven_points_required`。这只证明四角色和本地依赖已装配。最后五条命令均应以退出码 2 拒绝，第一条缺授权为 `authorization_required`，其余在未绑定宿主时为 `untrusted_host`。均不读发送凭据、不占用正式库、不发请求。
- `check --example five-specialties` 只在离线模式读取指定纯数据，核验原件摘要后走与 `check --stdin` 相同的解析、版本和出站检查路径。两者的项目摘要及各角色请求摘要应一致。误改命名样例将以 `example_changed` 拒绝。样例和本机检查都不授予发送权。
- `test` 在本地发现 `tests/test*.py`。关键证据见[原题保真与场地反例](tests/test_app_original.py)、[独立副本与资产拒绝](tests/test_app_entry.py)、[宿主拒绝](tests/test_app_host.py)、[排他与预算](tests/test_core_admission.py)、[出站字节和选案回读](tests/test_core_outbound.py)、[工具集成](tests/test_agents_integration.py)和[出图回读](tests/test_drawing_journal.py)。临时库与正式库隔离，数学六边形仅用于测试工具结果，测试不签发授权或生成模型答复。
- `check --stdin` 接收 UTF-8 JSON，顶层为 `project` 和可选的 `supplements`。其中 `commission` 是委托文本，`layout_site` 含 `units="m"`、`redline`、`buildable` 和 `entrances`。每处接驳含 `id`、`role`、`point`，室内行程另从实际建筑门位起算。入口允许本地检查附加 `column_grid` 参数，当前披露范围不允许它们出站。可序列化时，`outbound` 仅列每个角色初始请求的长度和 SHA-256。检查使用确定性的匿名编号，实际每次委派另建匿名号。

## 个人研究安装

本机操作入口为 [deployment](deployment/__main__.py)。每项安装绑定审核时的缺项或设计权限。开发目录的 `python -I -B -X utf8 . check` 仍会报告 `untrusted_host`。用下面的只读命令查看已安装项目，均不调用模型。

```powershell
python -I -B -X utf8 deployment usage
python -I -B -X utf8 deployment --project 7383608556a509b7df244776f3322c7c57e263a7a175083bfcaabfbd396c7827 usage
```

第一条查看这台电脑首次安装的项目。第二条仅适用于已另行登记内置五专科模拟委托的电脑。其他项目使用 `add` 返回的完整项目摘要。首先核对 `state`、`revision`、`attempts` 和 `steps` 中的工具、HTTP 状态、送达情况与用量。模型返回的 token 计数不能直接换算为账单。仅已封存任务可将 `usage` 换成 `receipt`。

### 为新委托准备安装

1. 使用项目的 Python 3.12 环境。Windows 操作端另需 pywin32，本机已安装。仓库根目录的 `.env` 使用独立的 `BaseURL`、`AGENT_MODEL`、`API_KEY` 三行。仅支持当前核准服务的 HTTPS `/v1` 地址和固定模型。操作端使用 `/chat/completions`，不加载其他配置，不开启追踪。不要将密钥写入命令行、报告或 Git。
2. 缺项委派用 [`check --wait-evidence`](#联网前核对首次缺项委派) 生成 UTF-8 检查结果，保存在本机 `workspace`。确认委托、片段和模型均可用于本次调用。首次安装执行 `python -I -B -X utf8 deployment install --review 审核文件路径`。已有安装时，对独立新委托执行 `deployment add --review 审核文件路径`，复用同一发行公钥、状态目录和请求账本。完整设计按[四角色审核步骤](#审核完整设计委托)操作。不能重新登记同一项目。
3. 操作端将审核过的程序复制到 `workspace/local-host/` 的私有目录。绑定清单摘要、本机知识库和 MediGraph 研究仓库位置，仍从活动索引核对证据。操作端独立持有本机签名密钥，Windows 用当前用户 DPAPI 保护本地记录，macOS 用当前用户钥匙串中的随机密钥加密本地记录。目录权限限当前账户。应用副本只包含发行公钥。变更应用副本或清单会拒绝启动。保留整个目录和原用户的 DPAPI 配置或钥匙串条目，禁止用删除目录、替换密钥或换库重开已封存任务。

### 审核完整设计委托

仅当委托本身足以支撑任务书且附有可披露的场地时，选用 `--design`。先在 V2 根目录预览。以下[两房独立工程样例](examples/commission_consultation.json)可以重复离线检查。实际运行过的项目只能查原账本或按状态接续。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$payload = 'examples/commission_consultation.json'
$review = 'workspace/design-review.json'
$json = Get-Content -Raw -Encoding UTF8 -LiteralPath $payload | python -I -B -X utf8 . check --design --stdin
if ($LASTEXITCODE -ne 0) { throw '检查失败' }
[IO.File]::WriteAllText((Join-Path $PWD $review), $json, $OutputEncoding)
$json | ConvertFrom-Json | ConvertTo-Json -Depth 8
```

核对原委托、场地、项目和构建摘要、模型、`requirements`、`scope_preview` 和四个 `outbound` 摘要。预览不签名。未解决的条款应在运行前核实。预览通过不保证任务书能够发布。

只有用户明确允许自主试算缺失的开诊时长和服务效率时，才在 `check --design`、`deployment verify` 和 `deployment add --design`（首次建库为 `install --design`）分别加上 `--service-trials`。审核文件与安装选项必须一致。正式预检应显示 `service_trials=true`。权限随项目签名保存，运行和恢复时不能临时扩大。`--autonomous` 单独使用不授予试算权。Lead 和 Analyst 能看到授权，具体取值、计算依据及待核项由 Analyst 写入草稿，已明确的条件仍按原委托执行。

有送审视图时，Analyst 首轮预览采用当前仅有委托时可委派的最长目标。Lead 自主选择实际目标。后续每轮会随工具、草稿和回执发生变化，实际正文长度以自主请求账本的 `request_bytes` 为准。续批只修订假设时须带项目版本、草稿版本和完整 `assumptions`。同一服务组改用小时率或单次分钟数、日量或占比时，本次单填一个口径会替换旧的另一口径，同时填写仍须相符。

- Lead 依据当前可读成果委派。只有原委托时先给 Analyst。有效任务书开放 Topology 预测，任务书与有效组织同时具备才开放 Layout 求解。上游换版或退修未完成时，旧版成果不能继续用于下游。
- 新签准的 `project_view` 设计任务可由 Lead 根据 Analyst 当次缺项回执调用 `wait_for_supplement`。此时 `usage` 显示 `waiting_user`、原缺项序号和确认方。补充须按当前版本追加，再用已签准的原任务恢复。已封存任务不能走这条路径。
- Lead 正式委派、决定重大变更、按冲突退修并评议候选。Analyst 核算、发布任务书或报告缺项。Topology 自主调用统一预测并决定关系。Layout 求解并交回候选或冲突。
- 三个专业角色可用 `discuss` 直接澄清和协商。每轮已提供同版委托和可见退修意见，设计权限不再提供 `read_commission`。每次只允许调用一个工具。原角色可在同一任务中接收受限参数纠错。完整设计不授权外发知识片段，不能叠加 `--wait-evidence` 或 `--plan-demand`。
- 审核通过后，新增项目用 `python -I -B -X utf8 deployment add --design --review $review`。仅首次建库用 `install` 替换 `add`。操作端按[独立授权清单](core/authority.py)复核，缺项与设计审核文件不能互换。后续执行沿用已安装范围，不接受临时追加角色或工具。

### 发起和恢复本机委派

在 V2 目录执行。`$project` 为 `add` 返回的项目摘要，`$payload` 指向只含原始 `project` 和可选补充数组的 UTF-8 JSON 文件。首次安装的项目省略 `--project` 及其值。对新安装的串行任务，用 `--autonomous` 明确签署自主运行权限，启用 [Core 监控](core/monitor.py)。无需预填请求次数或 Token 阈值。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content -Raw -Encoding UTF8 -LiteralPath $payload | python -I -B -X utf8 deployment --project $project preflight --autonomous --stdin
```

预检不发送模型请求。核对 `autonomous=true`、安装构建、项目及各角色摘要后，经授权将 `preflight` 改为 `run`。每次执行均签发短时授权并重新预检，通过后仅向应用子进程注入模型密钥。

仍可明确指定 `--limit` 本轮请求额度、`--task-limit` 任务总额或 `--token-pause` 本轮用量阈值。未签署自主运行时至少提供其中一项。原安装按原构建执行，不能中途切换模式。运行中可在 `workspace/local-host/` 放置 `PAUSE` 保留待办，移除后才可恢复。`STOP` 用于紧急阻断，不保证能恢复。

### 监控自主任务与处理熔断

自主模式的非流式请求共用原有 180 秒传输时限。连接和写入仍各限 60 秒，等服务返回响应头可用剩余总时间，读取正文最多 60 秒且不超过总截止时间。签准到期仍优先停止。旧非自主调用保留原 120 秒响应头时限。请求已写出而未收到响应时，送达及用量均不能确定，禁止重发。

运行中或结束后执行 `python -I -B -X utf8 deployment --project $project usage`。此命令只读，不唤醒角色。查看 `monitor` 的当前角色、步骤、工具、输入版本、最后进展和服务端实报用量。`objective_first_seen` 是该角色在当前委托下首次收到同一目标的步骤号。`elapsed_ms` 合计已记录的请求耗时，不含本地求解与暂停等待。`unreported` 统计尚无用量的步骤。发送中暂时显示 `delivery=unknown` 时不要另发请求。

前端须先查看返回的 `status` 和 `state`。已准入、经账本及终态回执交叉确认的网络失败会返回 `blocked`、`sealed` 和原 `receipt_id`，同时给出角色、请求序号、发送阶段、送达状态及是否可恢复。命令成功输出这一结果只表示已取回阻断记录。若 `delivery=unknown`，即使没有收到响应头，也不能据此判断服务端未执行或未计费。旧安装遇到 `refused/timeout` 时，用同一安装的 `deployment usage` 和 `deployment receipt` 核对，不重新发起原请求。准入失败仍按原约定返回拒绝。

Core 在下一次预扣前比较角色目标、实际可见成果、工具权限、反馈和证据。单纯增加版本号不会消除重复，新的冲突证据、不同候选和有实质变化的修订可以继续。检查依据是结构化内容，不能替代 Lead 的建筑判断。若任务暂停，先核对 `pause`、`monitor.trigger` 和 `monitor.interruptions`，再决定是否重新授权。

| 原因 | 核对与处理 |
| --- | --- |
| `no_progress`、`handoff_loop`、`design_cycle` | 对比 `same_as` 指向的旧步骤和被拦截的输入。下一次请求尚未扣次。重新授权后由原角色接续，并收到受限的纠偏提示 |
| `unresolved_feedback` | 同一目标下，发布者再次提交了相同的未解决问题。核对 `remaining`、问题对象和实际差额。上游依据发生变化或差额缩小时可以继续。接收冲突的其他角色仍可正常处理 |
| `repeated_discussion` | 重复发送同一消息，或将未答问题反向重开。已收到的模型响应计入用量，重复消息不入收件箱。保留原问题，核实后由原角色恢复并引用原编号答复 |
| `usage_anomaly` | 检查服务端用量缺报、分项与合计不符，或同一失败反复发生且耗用增加。正常累计用量增长不会单独触发熔断 |
| `service_unavailable` | 连接阶段失败且账本确认未发送。保留已预扣记录，待服务恢复后重新授权。不会自动重试 |
| `authorization_expired` | 请求间发现签名到期，核对待办后取新授权。传输中超时按实际送达状态处理 |

只有 `state=paused` 时才按上述方式接续。核对原输入、项目、当前全局版本和触发原因后，用 `preflight --revision $revision --autonomous --stdin` 复查，再用 `resume --revision $revision --autonomous --stdin` 继续。按本轮授权补上明确指定的额度选项。遇到 `state=sealed` 只读回查，尤其是 `delivery_unknown`，禁止盲目重发。

### 异常定位

新构建的自主任务在 `usage.steps` 记录预扣时间 `reserved_at_ms`（Unix 毫秒）和请求正文长度 `request_bytes`（字节）。可结合发送阶段和用时与服务日志核对。预扣时间不能证明服务端收到请求，正文长度也不能换算成实际计费用量。送达未明时禁止重发。

先核对 `usage` 的 `state` 和 `terminal`。已预扣的请求查看 `steps[].diagnostic`。发送前拒绝没有新预扣，查看 `stop.role`、`stop.reason` 和 `stop.diagnostic`。已封存任务还可用 `receipt` 比对同一记录。旧安装的历史记录不会补写诊断。

| 类别 | 如何判断 |
| --- | --- |
| `arguments` | 工具参数不符合声明。按 `field` 和 `kind` 核对类型、必填项或枚举。未声明的字段名不记录，根对象用 `$` 表示 |
| `authorization` | 核对签署主体、构建与任务范围，或核对本轮角色是否获准使用该工具。越权工具的未知名称不写入账本 |
| `disclosure` | `tool_arguments` 表示工具参数中的文本未通过检查，`outbound` 表示出站前被拒绝。嵌套字段只保留已声明的路径，如 `links[].reason`。不记录行号或被拦截的文字 |
| `business` | 参数检查已通过，由专业工具退回。按 `issues` 中的固定类别处理。例如 `entrance_mismatch` 表示入口集合与场地不一致 |

Analyst 引用有明确房数的委托条款时，`basis.scope[].source` 必须是连续的原文短引。引用能唯一确定一项明列房数的用途时，`function` 须与该用途一致。引文不符按 `missing_evidence` 核对，名称错配按 `source_function_mismatch` 核对。名称不符的草稿不保存，避免同一用途改名后被合并成两组。原有已签任务与旧版草稿不自动迁移。

## 通用部署要求

如果 `check` 返回 `untrusted_host`，表示 V2 还无法确认本机应信任哪份服务配置。程序在连接模型前停止，此时没有验证 API 密钥、网关连通性或模型能力。先看 `deployment.manifest_present`（是否有清单）和 `deployment.digest_pinned`（当前程序是否已绑定清单摘要）。两项都为真时仍须通过清单内容核验和任务签名核验。不要把密钥写入委托、清单或命令行。

| 责任方 | 需核准或准备的实物 |
| --- | --- |
| V2 受信部署方 | 受保护的 V2 安装及稳定本地状态目录，核准的执行主体、现有 Ed25519 发行公钥和 `tokease.cn` 的完整 HTTPS 请求路径。服务路径不从模型名推断。模型固定为 `deepseek-v4.1-flash-1214/bd3`。正式凭据由宿主按已有方式注入进程，本工程不保存凭据 |
| 委托与现有授权方 | 原题已核对并可离线复验。正式执行仍需按既有授权机制绑定准确的项目摘要、构建、主体、服务、角色工具、披露、次数和有效期。仅凭坐标数量或文本筛查无法证明任意新输入的身份、场地来源或脱敏充分 |
| V2 应用 | 自行组装角色、工具和 `prompts/` 下的提示词，核对本地 Frequency 聚合参数，计算 `build`、`project`，按授权预检并在正式执行时创建状态子目录及账本。无须连接旧工程、原始研究库或云端追踪，不从 `.env` 选提示词 |

[宿主读取代码](core/host.py)只认部署时固定的 `core/host.json`。公开清单只含 `publisher`（32 字节公钥的十六进制）、`subject`、`endpoint`、`model`、`state_root`（已存在的绝对目录）。受信构建用 `HOST_SHA256` 绑定已审清单原始字节的摘要。当前值为 `None`，单独放入清单无法取得信任。`check` 的 `deployment.manifest_present` 和 `deployment.digest_pinned` 分别表示清单文件存在和构建已设置摘要。以 `host` 字段判断实际核验结果。清单和程序的写权限应由受信部署方保护。任务载荷、环境变量、工作目录均不能替换以上值。宿主负责将执行身份映射至固定主体，应用核对签名中的主体。应用不建立发行方，不签发授权。

[版本核对](app/launch.py)与安装器共用文件清单，覆盖入口、依赖表、应用代码、全部本地提示词及 `shared/assets/frequency.json`。聚合参数摘要为 `6d7c7f043de555ef1f8c3a4a6d97493074cd8e889f5a01f027178001da1d582f`，缺失或漂移拒绝。部署绑定改变构建摘要，应按实际安装重新检查。

### 联网前核对首次缺项委派

在 V2 目录，用 `knowledge search` 定位片段，再用 `knowledge read ID` 对照原件和页码。选定可以送审的片段后，在 `check` 上为每条片段传一次 `--wait-evidence ID`。下面的变量分别指向本机委托文件和已核对的片段 ID。

```powershell
python -I -B -X utf8 . check --brief $brief --wait-evidence $id1 --wait-evidence $id2
```

也可用 `check --stdin --wait-evidence ID` 核对含补充资料的 JSON。检查只读本机文件，不建任务、不扣次、不读发送凭据。重复、撤回、版本不符或未通过披露检查的片段会使本次检查失败。

- `scope_preview` 列出待审核的项目与构建摘要、模型、证据 ID、获准工具建议和停止条件。该清单没有签名，不含任务号、主体、服务路径、额度或有效期，不能用作执行授权。正式部署后重新生成，以实际构建为准。
- `roles` 与 `outbound` 分别列出首轮可见工具和请求长度、摘要。预览使用可重复的匿名编号，Analyst 使用 Lead 可以委派的唯一目标。恢复已有任务时，实际请求还取决于库中成果、已有回执和委派编号。
- 在 `wait_for_user` 模式下，Lead 只能委派 Analyst。串行请求显式发送 `parallel_tool_calls=false`，本地仍核对返回的工具数量。Analyst 首轮只能核对委托、检索资料。检索命中后，`read_evidence` 只提供同一委派已命中且未读的获准 ID。全部获准片段命中后收起检索工具。读到依据后才出现 `report_planning_gaps`。最终提交仍要核验同一委派、版本、实际请求和证据顺序。额度暂停后按相同授权范围恢复。

首次检查只覆盖需求和证据。片段能通过本机核验，不代表可以未经许可外发，也不证明该条款适用于本项目。

## 输入与执行顺序

1. 先用 `check --stdin` 得到当前 `build`、`project` 和初始出站检查结果。项目摘要按 [core.data.encode](core/data.py) 编码含 `project` 的顶层对象后计算。外部核准范围须覆盖精确内容。
2. `preflight --stdin` 接收 `project`、可选的 `supplements` 与 `authorization`。授权对象只含 `scope` 与 `signature`，签名是既有发行方对同一编码规则下的 `scope` 给出的 Ed25519 签名十六进制。完整字段见下表。成功返回 `preflight_checked`、`admitted=false`、`attempts=0`。只核准签名、范围、根路径及各获准角色初始序列化，不打开账本、不核验凭据或服务可用性，也不承诺恢复版本可用。
3. 仅正式获准后，宿主才可把同一份已审 JSON 字节交给 `& $python -I -B -X utf8 . run --stdin` 或对应的 `resume --stdin`。应用重新验证授权、执行排他与版本检查后，才读取进程 `MEDIPLAN_V2_API_KEY`。恢复须有新授权，原任务、构建、项目和全局版本相符。已封存任务拒绝恢复。
4. `receipt --stdin` 仅接收 `job_id`，取授权中的 `job`。返回同库终态、版本、次数、槽位及不含路径的 `receipt_id`。本地 [app.results.read_selection(receipt_id)](app/results.py) 仅接受该摘要，在原受信库和同版构建中定位唯一候选。它不接收数据库路径或外部几何，不重新启动任务。出图方还须重新核验几何。待审项原样保留，`completed=false`。

| 授权范围字段 | 核对含义 |
| --- | --- |
| `job`、`decision`、`action`、`revision` | 匿名任务号、单次决定号及 `run` 或 `resume`。初次版本为 0，恢复用原全局版本 |
| `project`、`build`、`subject`、`endpoint`、`model` | 精确项目与构建摘要，匹配受信主体、服务和模型 |
| `disclosure`、`tools`、`parallel` | `role_context_and_tools` 或 `role_context_tools_same_role_validation`。按角色列获准工具名数组，并显式说明是否允许并行 |
| `expires`、`limit` | 到期 Unix 秒与本轮允许的请求数。`limit` 为正整数，或在已签准 `autonomous=true` 或正整数 `token_pause` 时显式为 `null` |
| 可选 `autonomous` | 仅布尔值。为真须关闭并行，服务、项目、构建、角色和工具仍须逐项授权。原任务恢复时保持此模式 |
| 可选 `task_limit` | 首次准入时确定的任务总请求上限。恢复时可省略，由原账本继续执行，不能换号、放大或重置 |
| 可选 `token_pause` | 本轮服务端已报告 token 数的暂停阈值。达到阈值后不再发下一次请求。单次返回可能超过阈值，不能当作金额上限 |
| 可选 `evidence` | 签名逐项授权的本地证据 ID，最多 64 个。Analyst 只可查阅其中获准的片段，仍需明确授予 `search_knowledge`、`read_evidence`。未授予时不要列这两个工具 |
| 可选 `stop_after` | 仅核需求缺项时，`wait_for_user` 等待补充，`gaps` 最终封存，权限和回读方式见上文。选择 `brief` 或 `topology` 时仅授予目标阶段及此前角色，保留 Lead 委派及目标发布工具。成功在同一事务封存为 `brief_ready` 或 `topology_ready`，禁止继续扣次。任务书可在同版受信安装用 `app.results.read_brief(receipt_id)` 本地回读 |
| 可选 `repair` | 默认为假。为真时还须授予 Lead 的 `request_revision` 和 Layout 角色。首次求解可以交回已核实的面积、门图或接面冲突。自主任务另支持[未决复核](#layout-未决后的复核)。只有 Lead 已按上一版布局正式退修、责任角色已换版，才可继续交回新反馈。非自主任务仍只允许首次已证冲突反馈 |
| 可选 `supplements` | 有补充资料时必填，与完整数组摘要一致。只接受 `resume`，参见[补充资料流程](#用户补充资料后如何继续) |

使用证据、阶段停止、退修或专业沟通时需关闭并行。要把关键缺项类别交给 Lead，另授 Analyst `report_planning_gaps`。该动作不发布任务书，也不回传自由文本。获准的专业角色提交本阶段成果后，Core 直接把原生发布回执交回 Lead。需要交付首张候选时，不能选提前封存模式，需另行明确授权完整链路。用 `usage --stdin` 传与 `receipt` 相同的任务号 JSON，可在原受信库查各角色预扣、失败阶段、各轮额度及封存状态。预扣不证明服务端已收件。

## 本轮额度用完后如何继续

如已签署自主运行权限，另见[监控自主任务与处理熔断](#监控自主任务与处理熔断)。已有签名和安装继续按原规则执行。

先用 `usage --stdin` 在同一受信库读取任务号。若有 `state=paused`，按 `pause` 区分本轮授权用完（`admission_limit`）、操作端主动暂停（`user_pause`）、已达本轮 token 阈值（`token_pause`）和启用了阈值但缺少用量（`usage_unknown`）。本机使用 `--token-pause` 指定阈值。若 `terminal` 为 `limit_reached`，说明已达明确签准的任务总上限，不能恢复。较早的已安装构建按原代码和授权继续执行。

使用原项目、原构建、原任务号和最新全局版本，取得新的 `resume` 授权。可以更新决定号、有效期与本轮额度。角色、工具、证据、披露范围、并行权限、退修权限和停止阶段须保持一致。顺序可以变化。授权范围改变时返回 `resume_scope_changed`，不预扣请求，待办仍保留。预检不会读取待办，正式恢复时才核对。

Core 先接续尚未完成的委派。已完成的并行任务保留回执。检索命中和知识片段通过获准的证据索引回读。下一次预扣或终态封存与清除待办在同一事务内完成。此机制只覆盖请求之间可安全保存的暂停。它不恢复已封存的缺项报告，也不自动重发中断时送达情况不明的请求。

## 发送和终态边界

[出站检查](core/disclosure.py)在[唯一发送点](core/provider.py)序列化时核对角色、提示词、工具声明、版本和当前允许字段。范围包括获准的脱敏委托、项目版本、提供的场地接驳和两组按授权核准的米制局部点、当轮假设与策划、房间面积和工位、候诊与行程、关系和开口接点、必要纠正和复核摘要、匿名任务号。知识读取还要核对当前原件、签准的片段 ID 和同任务工具回执。Analyst 每次仅读一段，最多 480 字符。下游任务书携带采纳和拒绝依据，不附转录原文。布局只取经核对的 `layout.summary`。不回送模型原文、原始参数、错误路径、原图、数据库、完整几何、选案回执或追踪数据。未授权字段和可识别的隐私标记在扣次前拒绝。签名明确允许时，参数错误只给原角色原任务一次受限字段纠正机会。

[状态库](core/store.py)位于受信根的 `state/v2.sqlite3`。同库同时只允许一项任务，同一项目换任务号不能重领额度。四角色共享已签准的请求预算，失败、纠正和重试均占用次数。扣次提交并回读后才可发送，失败不退款，不自动重发或跟随重定向。异常遗留活动任务时停止，禁止删库、换根重启。受信根下的 `STOP` 可阻断执行。

普通 `request_revision` 仅处理尚无候选的内部退修。Lead 成功选案、明确退回或报告阻塞时，Core 在同一事务中封存决定和回执。不可纠正错误、阻塞和总次数耗尽同样停止后续发送。选案回读核对库身份、任务、输入版本、内容摘要、空冲突、候选 ID 和零基槽位。退回、受阻或达限仅可读终态，不能出图。`lead_returned` 只说明 Lead 已返回。以上离线检查不证明模型已自主执行、建筑设计通过、正式发布或 Rhino 验收。
