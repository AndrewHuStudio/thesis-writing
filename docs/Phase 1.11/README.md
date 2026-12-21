# MediPlan V2 · Phase 1.11A｜从真实医院到可生成的首层平面

**优先把入口、公共厅廊、候诊与诊疗的服务关系带进组团排布，并让 Layout 在选图前看到实际行程。** 第三章已经给出描述这些问题的语言。当前系统可以选择房间归属、直通门和组团顺序，但正式预测看不到后来生成的绝大多数厅廊，排布也很早就固定了单元形状。即便 69 条行程全部可达，儿科患者仍可能从候诊区走 93 m 才到诊室。

[阅读 24 页可视化研究图册](MediPlan-1.11A.pdf) · [真实图与门向](MediPlan-1.11A.pdf#page=5) · [模型覆盖](MediPlan-1.11A.pdf#page=10) · [首版与离线对照](MediPlan-1.11A.pdf#page=13) · [全样本索引](MediPlan-1.11A.pdf#page=23)

本阶段研究基线为 `cc15c3f1`。证据分为论文与历史试验、原标注复算、Phase 1.10 真实委托回放、本轮固定输入的离线试验。未重训，未更改源数据、模型或生成引擎，未接入 Reviewer 和 Rhino。下述建议留待讨论。没有评价消防、院感、无障碍或实际运营合规性。

## 一　哪些研究可以直接继承

[论文工作稿](<../../w-论文正文/261122 第四章.docx>)文件名写作第四章，内含第三章。核对版本 SHA-256 为 `4e32b6762b17d254e92a35bcaab47dd5ef9677b5781a112fc525758fcd424147`。[旧稿索引](../../w-论文正文/GCN_train/README.md)的 53 图试验仅用于追溯。[第三章先验图工作稿](../../w-论文正文/GCN_train/12_第三章领域先验图构建方法.md)与 [05-B 验收](../../m-MediGraph/datasets/05-B阶段验收.md)可互查。

| 原成果 | 可用的设计判断 | 在米制首层路径中的现状 |
|---|---|---|
| §3.1.1、表 3-1 三大类十四区 | 按主导用途、服务对象及情境区分普通门诊核心、独立医疗业务、建筑共享与运行保障。诊疗单元与公共服务之间要定义交接面 | 有用途、业务、分区字段。委托中的 service 科别参与任务、入口选择等逻辑，未作为五项预测特征。十四区不构成必配清单 |
| §3.1.2、表 3-2 六种空间组织模式 | 先解释交通骨架和功能关系，再组合整体、组团及局部。不同层次可混用 | 现有组团和联系廊能近似表达部分组织。没有显式的院落、服务沿线分布、分叉层级或两路到达要求 |
| §3.1.3 功能配置、空间关系、交通流线、几何布局 | 可将必需、偏好、禁忌、来源和适用范围分开 | 面积、实门和可达性已有确定性校验。服务距离、可见性及空地用途未形成同等可读的决策依据 |
| 表 3-3 至 3-8，标注、语义与图 | 按图号和空间号检索厅廊、开口、服务和邻接。用途与空间粒度分别处理 | 有冻结推理桥。模型只排同层直接人员通行，构图语义不能替代设计约束或实际几何 |
| [Layout12](../layout/layout12/README.md)、[Layout17](../layout/layout17/README.md)、[Layout18](../layout/layout18/research.md) | 已有尺度可信度、诊廊统计、服务关系、双侧门向、外墙接触和按来源划分的方法 | 历史研究版能调整分隔和拼接。当前独立引擎的模块、增长和选案未读这些训练图统计，不应把历史能力计入 D 组 |

### 六种形制分别要解决什么

| 表 3-2 模式及论文案例 | 可交给 Topology 决定的事 | Layout 要返回的证据 |
|---|---|---|
| 厅式 · 南充友豪医院 | 首达厅联系哪些服务、候诊在哪一侧 | 入口前方的去向、分流面长度、扣除通行后的可停留区 |
| 街巷式 · 李庄同济医院 | 哪些是主路，哪些是服务一组诊室的支路 | 分岔点、最深支路、回头段与医护穿越 |
| 医院街式 · 杭州市第一人民医院桐庐院区 | 沿公共主路安排多处服务节点、竖向换乘和分科入口 | 沿线服务间距、连续无目的长段及入口至首次服务的路径 |
| 庭廊式 · 厦门大学附属中山医院 | 确定院的用途、临院房间与绕行关系 | 院界、开敞方向、临院面及绕行增量。单有空白或图环均不足 |
| 板块式 · 上海东方医院 | 医技等紧密业务共享什么、前后场如何交接 | 进深、内区房间、设备服务面和跨区行程 |
| 组团式 · 南通市第一人民医院新院 | 诊区独立到达或共享入口，各自保留哪些支持空间 | 入口归属、跨组距离、后场重复面积及支援通道 |

六个举例项目在本次 manifest 中无同名匹配。保留论文例证，不给 110 图强派单一形制。A/B/C 指样本粒度，与六种模式及委托 B 无对应关系。按嵌图比对推定，表 3-3 的 05、47、81 分别说明三种粒度。表 3-4 最后一组图的描述与图像指向 15 盐城市妇幼保健院，题签重复了 17。图 3-2 的 S126 CT 与 06 数据相合，临近正文仍有牙科示例。本文按稳定编号回查这些对象，未改写论文。

## 二　把全部 110 张图放回各自的尺度

逐一读取[标注试样](../../p-平面标注与数据处理/标注试样/)下全部 annotation.json，与 [manifest](../../m-MediGraph/datasets/manifest.json) 的路径集合相等。每图原图、SVG、JSON、说明共 **440 份文件**的 SHA-256 一致。10,523 个原始空间均能以 sample_id 与 space_id 对齐[五项语义](../../m-MediGraph/datasets/space_semantics.jsonl)及[复核通行图](../../m-MediGraph/datasets/access_review/direct_access.jsonl)，全部 polygon_px 通过几何有效性检查。几何有效只说明多边形本身可运算。逐图统计覆盖全样本，精读围绕有对照价值的局部进行。

楼层明示首层 42，未知 61，其他 7 含单层未编号 1。36 图保留范围待核标识。沿用 Layout12 的整层筛选，42 图中 A 类 24，范围已接受 21，主连续片占比至少 90% 的 13，落在训练集的 11 为 02、03、08、12、15、16、18、21、23、25、51。其余图仍可提供局部关系。下表描述全库，若将观察写成设计偏好，只允许用训练来源估计，并保留缺失值。

| 标注尺度 | 图 / 节点 | 图中位节点 / 入口数 | 厅廊占比中位 | 有分岔 / 有环 / 有院标签的图 | 共用厅廊的普通诊室 |
|---|---:|---:|---:|---:|---:|
| A 医院整层 | 45 / 7,787 | 167 / 8 | 46.39% | 43 / 38 / 21 | 346 / 369 |
| B 独立门诊或诊疗组团 | 22 / 1,680 | 71.5 / 5.5 | 37.54% | 18 / 13 / 6 | 110 / 120 |
| C 小型诊所或局部空间 | 43 / 1,056 | 22 / 2 | 28.94% | 10 / 6 / 11 | 122 / 147 |
| 全库 | 110 / 10,523 | 61 / 4 | 38.89% | 71 / 57 / 38 | 578 / 636 |

- **公共与交通。** 厅廊取 hall、corridor，在每图求原 area_ratio 之和后取图中位，包含部分候诊。它与生成案任务书外交通面积占比口径不同。仅保留厅廊间复核通行边，存在度数至少 3 的点记有分岔，存在无向环记有环。分段详略会改变这些值。61 图中有 210 个厅廊各直连至少三类已知业务归属的空间，提示公共交接需要位置与界面。A 类的分岔和环不能直接套在 C 类。样本 66只有六节点且无上述厅廊标签。
- **入口与大厅。** 原始 652 条 entrance 包括层间或局部边界接口，分布于 105 图。只取 main、main_entrance、outpatient、outpatient_main、outpatient_entrance、main_outpatient 六种明确编码，85 图共 99 条。首达厅 47、入口空间 22、前室 20、廊 7、交通核 2、院 1。若首达为入口空间或前室，允许再走一条复核边到厅。每图从这些厅中取像素面积最大者，73 图可量，最小旋转外接矩形长短比中位 1.635，仅 5 图达到生成厅的 13/3.8。明示首层子集 31 图中位 1.832，2 图达到。厅的分段及复合用途有差异，不能据此规定长宽比。
- **院与空白。** 38 图共 91 个 courtyard，含中庭上空、内院、天井等。量院多边形到最近厅廊多边形的最短距离，以原图对角线归一。阈值 0.2%、0.5%、1% 时分别有 85、87、89 个落入邻近带。此法受图框留白、描线精度和厅廊数量影响，只支持优先核查界面，不能认定有门、可达或采光达标。23 有七个院标签而厅廊子图无环。不能从一项指标命名庭廊式。
- **诊疗组合。** 限普通门诊、房间级、consultation，75 图有 636 间。其中 612 间直接接厅廊，578 间与至少另一间普通诊室接同一厅廊。129 个这样的共用厅廊中 68 个还接检查或处置空间。普通诊室彼此直接通行仅 3 图 15 对。训练图中相应为 409/459 间共享。应先决定服务前区，再判断是否需要房间直通门。
- **候诊与诊室。** 以普通门诊厅廊名称含“候诊”为窄口径，44 图共 120 个。36 图同时有上述诊室，计 364 间。每间只允许经厅廊走到最近候诊，1 步 158，2 步 128，3 步及以上 55，未找到 23。合计 286/364 在两步内，按图看 33/36 至少一间如此，17/36 全部如此。训练子集 188/260。58 的 15 间中有 9 间需 6 步，提示统一阈值会误判。名称会漏掉“等候”和外文，最近候诊未必属于同科，未找到也可能源于标注范围。此项用作案例检索线索，不作配对真值。

### 六处值得转用的空间关系

均来自训练图。编号对照各案 annotation.json 与 direct_access.jsonl。入口独立记录，其后各步才是同层复核边。

| 真实标注 | 可复查的局部 | 对生成的启发 |
|---|---|---|
| 06 鹿邑 | 门斗 S212 至南厅 S211、主厅 S209，分接西东街 S063、S064，由 S066 横联 | 把分流选择与主厅一起排。此处只读骨架，未拿不连续的标注估整层面积 |
| 08 青岛西海岸 | 儿科入口落 S162，通向 S149 儿科候诊通道，接 S140–143、158、159；另有独立 S130 | 分入口应联系指定科的首达空间。一个科也可使用多处候诊 |
| 15 盐城妇幼 | S274 中庭旁 S265、268、279、270 首尾相接，开口 P270、277、278、271 | 先说明院的边界、沿院交通和联系，再校验留空。无须把每块余隙包装成院 |
| 03 晋中 | S002、031 各接 12 间诊室，S050、066 各接 6 间，前者门向相对、后者单侧 | 同楼允许不同单元深度与门向，外侧或临院侧分别处理 |
| 61 多摩家庭诊所 | 门斗 S019 接 S020，候诊直连 S005、006 两诊室和 S004 接待 | 小单元可让候诊承担分配，但需同时看医护穿行 |
| 74 弗朗辛莱卡 | 六处标名候诊，S030 通过 S036 服务南侧诊室，S035、036 各接 5、9 间 | 候诊可作廊侧独立节点。全图 14 间诊室距近邻候诊均为两步，不必强制直开 |

[Layout18 的训练案例研究](../layout/layout18/research.md)已按更严的 Z02 等条件取得 59 图、125 厅廊、439 间去重诊察空间。03、06、12 有双向尺度证据的 56 间给出 3.862 × 5.216 m 的开间、进深参照。历史局部试验 61 间中 53 间改变尺寸，但面积相对原目标的平均绝对偏差从 1.023 增至 1.091 m²。保留其逐图加权、门向与来源检查，不能把轮廓尺寸当作净尺寸下限。

## 三　MediGraph 的贡献在哪里断开

### 训练证据和当前能力

[语义编码](../../m-MediGraph/datasets/04阶段验收.md)按用途 42、层级 6、确认位 1、业务 10、功能分区 15 共 74 维。未知分块全零，明确不适用另有列。训练不读取原图坐标、具体科名、面积或门洞。依据[原始复核](../../m-MediGraph/datasets/05-A阶段验收.md)与[领域规则](../../m-MediGraph/datasets/05-B阶段验收.md)，需区分以下三类数据。

1. 原图有 10,505 条 access、803 条 shared_wall、344 条 service 和 652 条 entrance。8,275 条 access 有定位开口，共计 8,690 点。余下 2,230 条不补虚构门位。
2. 原始通行中保留 10,489 对，补 5、删 8、悬置 8。复核正例 10,494，范围内负例 10,845，未知 924,525。只有在可完整判读的局部，才能把未通行的空间对作为负例。共墙、窗口交接和间接可达不能混入正例。
3. 05-B.1 按同区互补、跨区业务和交通生成 27,034 条消息边，其中 19,954 条为交通边。4,024 个节点无先验邻居。与正例只交叠 3,246 对，另含 966 个已核负例。若把先验当开门白名单，会漏 7,248 个正例。同图重复语义涉及 8,707 个节点，归一化聚合没有区分其中的 47,928 对同义实例。

按[冻结划分](../../m-MediGraph/datasets/06阶段验收.md)保留 88/10/12 图，来源组为 83/10/12。Frequency 平滑回退到用途对和总体率。MLP 与普通 GCN 使用对称解码，后者增加两次带自环的先验传播。历史训练每图一次更新，神经模型隐藏维度 64，Adam 学习率 0.001，30 轮，按验证集 N 档微召回择轮。三种子 20261207、08、09 等权。每图名额 N 等于节点数且不超过空间对总数，独立评价按截止同分均摊。见[模型实现](../../m-MediGraph/models/relation.py)、[独立评价](<../../m-MediGraph/docs/09 最终独立评价报告.md>)和[预测数组](../../m-MediGraph/experiments/phase09-independent/prediction/predictions.npz)。

| 12 图，1,207 个正例 | N 微召回 | 来源宏召回 | 有效域精确率 | 入选未知占比 |
|---|---:|---:|---:|---:|
| Frequency | 15.73% | 20.26% | 65.95% | 74.99% |
| MLP | 12.00% | 22.36% | 69.15% | 81.84% |
| GCN | 8.35% | 17.96% | 62.21% | 85.93% |

本轮核对冻结资产并从既有预测数组复量上述指标。按正例合并与按来源等权时领先者不同。未知对不计错边，也不能用有效域精确率表示所有候选可靠性。该测试分区已使用过，后续不得当作新盲测。**候选表示同一模型内直接通行的相对排序。它不能证明需要开门、符合使用权限、能保证相邻或能缩短行程。**

### 与真实首版逐案对照

[Phase 1.10 真实记录](../phase1.10/README.md)和[图纸](../phase1.10/MediPlan-B.pdf)对应 [B 委托](../../z-MediPlanAgent/experiments/phase110/B.json)。60 × 80 m 场地四边各退 5 m，B1 南、B2 东、B3 北。52 个功能空间、全科四诊、儿科两诊、69 条有序行程。D01–03 是接口收紧前的探索批，未混入首版几何对照。D04–06 为 7c9f386c 的连续三次委托，使用 deepseek-v4.1-flash-1214/bd3，输出上限 9,000、步数上限 110，未锁模型采样种子。本次复验 D01–06 的请求记录，D04–06 的 15 份原件摘要全部吻合，并核对了只读封存库、事件与原案。公开决策重建的三张平面与原案 JSON 全等，基础指纹相同。

| 首版 | 模型请求 / 失败回执 | 有效试排 / 选择 | 预测回读事件行 | 室内通行开口对 / 两端在原 52 房 | 额外 direct 对 | 前 52 对与实门重合 |
|---|---:|---|---|---:|---:|---:|
| D04 | 35 / 15 | 2/3，选 1 | Topology 83 为空 | 66 / 8 | 2 | 未请求 |
| D05 | 35 / 15 | 1/3，选 2 | Topology 58、73 | 78 / 10 | 3 | 2 |
| D06 | 26 / 10 | 1/3，选 2 | Topology 48，Layout 138 | 64 / 1 | 1 | 0 |

事件行从 1 起，路径为本机 `z-MediPlanAgent/workspace/acceptance/phase110/D0*/events.jsonl`，任务书 / 组织 / 选案发布行依次为 26/128/170、21/256/312、16/53/217。取 original.json 的 floor.plan.doors，正宽、剔除 entry 和 window、按无向 ID 对去重。两端属于原 52 房的数量是当前预测能表达的上限，不能视为准确率。D05、D06 至少一端为后生空间的开口合计 131/142。两案与额外 direct 交集均为零。D05 重合的是排名 17、18 的 R015 到 H044 母婴照护及 H046 儿童活动，两条均为 public。没有逐条采用回执，无法将重合归因给模型。

- **谁决定调用。** [入口](../../z-MediPlanAgent/mediplan.py)按场地分支。米制路径由 Analyst 在 [program](../../z-MediPlanAgent/tools/group_brief.py#L69) 决定是否预测，调用时固定 GCN。[角色上下文](../../z-MediPlanAgent/agents/group_design.py#L138)自动展示前十对，完整列表可回读。[一般策划](../../z-MediPlanAgent/agents/general.py)另有默认 Frequency 的可选工具。不能把两个分支合并解读。
- **谁能改变图。** [organize](../../z-MediPlanAgent/tools/group_brief.py#L108)发布意图及预排尺度，未逐条保存预测的接受或拒绝。[generate 与 comparison](../../z-MediPlanAgent/tools/group_design.py#L26)传入任务、意图和控制项，未传入 logits。模型影响可能由智能体判断间接体现。Layout18 的[全楼及科内映射](../layout/layout18/prediction.md)曾记录分数、冲突、分段映射并参与房位匹配，可复用方法。旧版八题在语义组织上单加 GCN 后严格实门率从 2.49% 到 2.68%，患者全程反增 3.63 m。开放改案时加入 Frequency，7/8 题几何改变，全程均值减 8.03 m，中位却增 1.72 m。当前任务尚无同条件模型开关的自主运行对照。

### 本轮新增的冻结推理实验

D05 和 D06 输入摘要均为 `0564c3760529c2103521a4921a4eae458859ec5b5b1543d40584cb9ddb3d3f16`。52 个实例只有 24 种五项组合，45 个处于重复组，21 个实例所属的 10 种组合在训练图没有出现。冻结 GCN 第 5 轮从 93 条先验边建上下文，对 1,326 对打分。原前 52 对仅覆盖 14 个节点，全部涉及 H043、044、046、047、050 中至少一个。前十对正好是五者的两两组合，logit 同为 3.267152。六间诊室在五项语义上完全相同。科别单独保存在房间属性中。

固定 [20261207 权重](../../m-MediGraph/experiments/phase09-independent/frozen/20261207/)和 52 个名额，调用 [score_batch](../../z-MediPlanAgent/tools/medigraph.py) 与[正式预测器](../../m-MediGraph/training/predict_access.py)。现有输入转换将除 hall 外的类型都设为 room，而 88 图中 590 个 vertical_core 均为 core_block。试验一仅切换 R027、028、H051、052 的层级，试验二只增加 X01、X02 两个普通门诊、已确认、开放、Z14 的 corridor，最后合并二者。表内为“覆盖的诊室数 / 入选端点数”，各模型均按稳定 ID 截断。假设诊廊未进入正式数据。

| 输入 | GCN | Frequency | MLP |
|---|---:|---:|---:|
| 原始 52 房 | 0 / 14 | 6 / 31 | 6 / 28 |
| 只改核层级 | 0 / 14 | 6 / 29 | 6 / 28 |
| 只增两廊 | 0 / 14 | 6 / 23 | 4 / 28 |
| 同时变化 | 0 / 14 | 6 / 23 | 4 / 28 |

只改层级时 GCN 保留原集合的 49 对，只加廊时仍相同 52 对。原始 Frequency 和 MLP 都把六间诊室配给两处候诊，12 对中 6 对跨科。增加诊廊后，MLP 在 12 对同分边上只剩 7 席，不能把入选的 4 间诊室解释成设计偏好。**先保留服务归属并制定可用关系，再评估模型在这些关系上的增量。** 补节点提供了表达机会，未证明能自动产生合理的组织。

## 四　从已选图追到生成机制

96 次请求按 Lead、Analyst、Topology、Layout 分为 18、11、43、24，共 641,557 Token、380.73 s。40 条失败中组织意图无效 21、读取失败 14、组织写入被拒 1、完成检查被拒 2、面积越界 1、重复委派被拒 1。三案各只有一版正式试排，九个候选中的五个失败均出在挂接。与上一轮 C10–12 的成本比较见 Phase 1.10，不能单独归因给角色删减。

| 环节 | 已有控制 | 造成的限制及定位 |
|---|---|---|
| Lead、Analyst | 版本、委派、面积上下限、座位和共享原则。候诊面积按每座 1.7 m² 与原目标取大 | 座位为策划假设，未排家具。任务书的服务语义未逐项落到门厅和分科首达面。[角色与完成条件](../../z-MediPlanAgent/agents/group_design.py#L182) |
| Topology | 1–8 组，每组 1–6 段，每段 1–16 房。候诊可作段名，direct 限同段短链，near 仅组名，secondary 为工作门 | 有序分段能表达 61 的候诊枢纽，难以指定环廊、多分支及服务界面。first 约束顺序。分入口 entries 未绑定实际首达空间。[意图](../../z-MediPlanAgent/tools/group_brief.py#L150)与[场地](../../z-MediPlanAgent/layout_engine/site.py) |
| Layout 单元 | [packing](../../z-MediPlanAgent/layout_engine/packing.py)将同段直门链放入单侧或双侧，动态规划分配面宽，[contact](../../z-MediPlanAgent/layout_engine/contact.py)允许错缝 | 单元共享纵向通行带。三案 156 个任务书空间扣墙后长短比均未超过 2.35。长条多出现在附加公共空间和组团相接处。D05 名为公共大厅的段为 3 × 22.1 m，D06 四段同轴 3 m 宽共 54.9 m，中间有门洞分隔 |
| Layout 整体 | [assembly](../../z-MediPlanAgent/layout_engine/assembly.py#L129)按入口起始厅、旋转、端部接口和联系廊增长，代价包含包围框余量、连廊、面宽、厅偏位、组心直距和接触长度 | 每层最多留 52 个排布。每组控制按原柱距、−0.35、+0.35 m 试细化，返回首个通过者。near 未度量穿门后的真实路径。单一无障碍物矩形可建区及无内孔校验限制有院原型 |
| 落门与选案 | [interfaces](../../z-MediPlanAgent/layout_engine/interfaces.py#L44)连接实际共边，[openings](../../z-MediPlanAgent/layout_engine/openings.py#L194)找墙段并避柱，[validation](../../z-MediPlanAgent/layout_engine/validation.py)校验，[profile](../../z-MediPlanAgent/layout_engine/structure.py)摘要 | 主门只在 $hall 上。分门按诊室数取组名，却搜索全部非工作交通单元，医护及污物搜索所有交通单元。先取墙段中点到接驳的直距，再算绕墙路径。摘要已有落点、邻接、面积和临外墙信息，缺门前尺度和分科行程 |
| 发布与修改 | [Layout 提示](../../z-MediPlanAgent/prompts/group/layout.md)要求有可行候选先选交付，[study](../../z-MediPlanAgent/layout_engine/study.py)保留失败 | D05 选图说明已承认误入全科，D04 对南侧到达的描述与实门相悖。局改锁定原组边界与成员，要求内部图和房位变化，难以承接单独移门。应优先改进首版候选比较 |

三案 $hall 均为轴线 13 × 3.8 m，扣墙短边约 3.6 m，净面积依次为 46.0384、46.0224、46.0384 m²，均超过 44.9 m²。程序按面积试 7.0 × 6.9、10.2 × 4.8、13.0 × 3.8 m，最终集中到宽浅一种。D04、D06 主门中心法线到对面实墙轴均为 3.8 m，D05 第一开口对准，第二开口横向范围 34.0–35.8，门轴 x=33.6 在 6.6 m 处才碰墙。这是中心线诊断，未计导视、家具或完整视域。

三案轴线并集没有内孔，外接矩形填充率 55.88%、78.91%、76.08%。程序排除相对面正投影小于 1.8 m 的正间隙，但 D04 仍有 3.7 × 32.1 m 开槽，D05 局部 2.1 × 10.1 m。D06 北向敞槽东缘 x=28.6，沿 y=9.6、34.2、45.3、53、58.9 四段西缘依次为 24.9、25.3、24.4、24.9。逐段矩形与房间并集面交为零，合计 **181.82 m²**。现有数据未说明用途，不能全计作浪费，也不能认定为有效庭院。

## 五　四组离线对照

工具版本为本机 Python 3.12.7、Shapely 2.2.0、NetworkX 3.7、OR-Tools 9.15.6755。局部 CP-SAT 按现有配置单线程、种子 0、确定性时间上限 0.28。没有新建在线委托。以下反事实都由研究脚本构造，不能据此宣称智能体已有这些自主调整能力。

### 1　按实际开口走一遍

复用 [journeys](../../z-MediPlanAgent/experiments/circulation/itinerary.py)、[端点与绕柱](../../z-MediPlanAgent/experiments/circulation/routes.py)和[身份统计](../../z-MediPlanAgent/experiments/circulation/analysis.py)。仅以患者可用门口建立图，窗口只作服务终点，不借道普通房间。端点取接近房间中心且避柱的位置。六段是原六条预约行程中的候诊至诊室片段，分别取一次。预约全程另按原顺序计算室内及室外往返。分项独立舍入。

| 案 | 全科 R001 到 R002、003、004、005，m | 儿科 R015 到 R016、017，m | 六段均值 m | 每段开口数，全 / 儿 | 预约全程 m |
|---|---|---|---:|---|---:|
| D04 | 7.180、6.619、5.404、5.489 | 5.472、6.082 | 6.04 | 1 / 1 | 396.47 |
| D05 | 10.783、10.933、13.768、13.810 | 93.947、92.796 | 39.34 | 2 / 8 | 273.57 |
| D06 | 56.025、52.813、49.535、55.756 | 55.173、58.609 | 54.65 | 6 / 7 | 215.81 |

D04 把候诊直接用作服务段，但污物门也落在 R001。D05 把候诊和诊疗拆组并写入 near，儿科仍需经公共大厅、前厅联系廊、检验联系廊、药房联系廊、药房廊、儿科联系廊和儿科诊疗廊。D06 把两个候诊放进公共组成为尽端房，六条路线都折回 $hall。医护经过 R001 或 R015 的计数分别为 6、32、0，分母各 40。D06 有 31 条经过另一个名为“公共候诊厅”的交通单元。未见该段实际座位布置，不将 31 条并入正式候诊室口径。

### 2　保持轮廓与柱网，只重落一扇门

撤出指定门，调用原生 prepare 与 fit，在给定外墙区间放回同宽开口，保持锚点，调用 resolve_exterior。其他门、空间、柱网逐项相等。三案每个试验均通过基础检查，69 条行程均可达。主门看六条预约，分门只看两条儿科预约。

| 案与门心坐标 m | 室内 m | 室外往返 m | 合计 m |
|---|---:|---:|---:|
| D04 北侧原门 (36.75, 9.6) | 149.01 | 247.46 | 396.47 |
| D04 南墙完整区间 (40.1, 5.8) | 144.42 | 21.40 | 165.83 |
| D04 南墙对齐内口 (46.4, 5.8) | 137.31 | 34.00 | 171.31 |
| D05 分门原入全科候诊 (40, 50.05) | 359.03 | 42.86 | 401.89 |
| D05 分门改接儿科联系廊 (20.8, 53.2) | 327.69 | 140.98 | 468.66 |
| D06 原门 (30, 5.8) | 214.21 | 1.60 | 215.81 |
| D06 对齐内口 (36.5, 5.8) | 216.79 | 14.21 | 231.00 |

D04 北侧、南侧墙段中点到 B1 直距约 8.17、11.43 m。按直距排序会先取北侧，真实接驳单程却有 123.729 m。南墙完整区间避开中柱，仍对墙，却减少 230.64 m 往返。D06 对齐内口反而增加 15.19 m。**对墙、绕行与室内行程要分别量。** D05 的 R015 与外缘仅点接触，诊疗廊外边又已有污物门。把分门改到儿科联系廊虽缩短室内行程，室外多走 98.12 m。这里需要联动组团位置。

另复建 D04 原始未选的第 2 候选。预约全程仅 142.29 m，但接外墙至少 1.5 m 的诊室从 6 间降到 3 间，医护经过正式候诊从 6 增至 19 条，交通占比由 29.40% 升至 31.42%。只改原案主门可保留其临外墙优势。外墙接触本身不能证明采光达标。

### 3　不改变已选组团，继续检查后续排布

固定每案冻结的 parts、组序、面宽、联系廊及柱距偏好，沿原 grow 的末轮输出顺序编号。D05 使用已经扩展工作面的最终模块。每个排布按现有柱距顺序试到第一档通过即停，失败不补位。全部可行结果再按 69 条行程复量。分母是有限搜索保留的内部排布，不是智能体的正式试排次数。

| 案 | 通过 / 末轮排布 | 主门正对首口 | 13 × 3.8 m 厅 | 主门单程范围 m | 预约全程范围 m |
|---|---:|---:|---:|---:|---:|
| D04 | 16 / 23 | 0 | 16 | 114.66–130.05 | 366.87–407.79 |
| D05 | 52 / 52 | 12 | 52 | 3.32–5.41 | 248.67–316.70 |
| D06 | 42 / 52 | 13 | 38 | 0.80–6.41 | 192.59–270.79 |

D04 被门位排序限制，D05 的 52 个分入口中 48 个落全科候诊、4 个落北侧后勤段联系廊。两案都不能指望只靠当前排布重排消除问题。D06 则是早停损失了有价值的选择。第 41 个排布在柱距 +0.35 m 时通过，门厅 10.2 × 4.8 m 且主门正对首口，六段均值由 54.65 降到 42.73 m，预约全程由 215.81 降到 192.59 m。代价是附加交通占比由 27.63% 升至 31.69%，临外墙诊室从 6 间降至 5 间。此案由本轮继续搜索得到，原 Layout 没看过。

### 4　把真实小型诊所的候诊组合移到 D06

用 61 的候诊直接分配方式和 D04 的已实现表达，分别把 R001、R015 从入口组移到所属诊区，设为该组第一服务段，分配四间或两间本科诊室。其余成员留原段。固定任务书、直接门、靠近偏好、组序与控制项，重新求解全案。

| D06 首个可行结果 | 六段均值 m | 主门单程 m | 预约全程 m | 医护穿候诊 / 40 | 洁物室内 m |
|---|---:|---:|---:|---:|---:|
| 原方案 | 54.65 | 0.80 | 215.81 | 0 | 99.81 |
| 只移全科 | 23.41 | 135.09 | 464.19 | 4 | 26.34 |
| 只移儿科 | 27.12 | 2.01 | 268.17 | 31 | 25.35 |
| 两科都移 | 6.44 | 125.54 | 458.34 | 33 | 33.47 |

两科都移后另查末轮 52 个排布，32 个可行，六段均值 6.32–6.44 m，最短预约全程仍有 455.64 m。收益和损失包括后续全局重排的影响，不能归给单一房间。四组试验合起来表明，短候诊链、正确接驳与后勤避让需要一起比较。每道题应允许选择直通、隔短廊、分散候诊等不同解法。

## 六　建议的下一阶段研究顺序

建议先讨论 **Topology 应交给 Layout 哪些能被几何验证的关系**。继续使用当前四角色、共享成果和版本校验。下列均为待验证建议，没有更改接口或正式运行方式。

1. **把首版测量提前。** 让 Analyst 在现有任务书中区分接驳角色、具体科室、服务对象及是否可共享。沿用确定的面积与场地硬条件，另存设计偏好、待核假设及模型建议。Layout 在生成候选时复用已有实门行程工具，先给出最差科室、门轴、外绕、岗位冲突和具体空间号。以 D04 仅移门为最小复现实验，验证单门变体对其他几何不产生副作用。
2. **让 Topology 能选骨架。** 按来源、尺度、诊室数和到达方式从训练图检索可追查的局部，保留原图号、S 编号及适用范围。允许提出共享厅分配、主街分支、独立组团等混合组织。为候诊、公共厅、诊廊和庭院保留稳定身份，分别声明服务、人员通行、窗口交接、靠近和禁止穿越。对 D05 可同时提出 B2 到儿科门厅再经 R015 到诊室，或经独立短廊到诊室。若无外墙面，回传受影响 ID、可用边长与冲突门，不用全科候诊代替。
3. **让 Layout 在固定形状前试界面。** 比较门厅进深、开口面、候诊位置和分支方式，再联合选择单侧、双侧、端部或廊侧候诊。复用既有面积、柱网、真实开口和权限检查。对有明确使用目的的院落单独声明边界与维护、通行条件，未声明的内孔继续阻断。对开放凹槽报告深宽、沿边功能和绕行，不以填充率定优劣。以 D06 排布 41 及两科重组为正反对照。
4. **再量模型增量。** 沿用 Layout18 全楼与科内的分别投影、同分处理、排除理由和原 ID 到新分段回查。分离“输入可表达、进入候选、被采纳、生成开口、行程改善”五个计数。已核硬约束优先，建议分数无权越过分隔。冻结相同输入与搜索预算，依次比较现状、只补候选测量、增加骨架选择，最后在同一骨架能力上分无模型、Frequency、MLP、GCN 四臂。报告有效率、最差科室、室内外行程、医护与洁污交叠、临外墙机会、交通面积和请求代价。逐题给差值、失败与中位数，不丢失失败题。
5. **保留自主性与出口。** Lead 依据实际冲突组织局部修订或退回 Topology。先试同骨架换面或改门，所有候选都错落时再换组团。建议先约定连续两轮无新取舍、达到预算或关键硬条件不可满足即停止，保留最后有效结果和未解冲突。先用离线机制试验，另用真实角色、不同规模与接驳方向的新增委托验证是否能自主提出和选择。当前仅一道 B 题，缺少独立新项目和运营反馈，不能把这些结果推广为医院设计定律。

## 七　复查入口

研究图册包含 110 张标注的矢量复绘索引。真实图各自缩放，未据像素推算米制尺寸。量纲为米的对照均来自生成几何或原研究已核尺度链。

本轮另运行 `tests/test_four_roles.py` 与 `tests/test_independent_design.py`，合计 7 项通过。前者使用脚本化模型核对权限及成果交接，未将其计为真实设计。未运行无关的全套前后端回归。初次测试的临时脚本名与模型包重名，隔离解释器路径后复跑通过。复查时请勿将名为 `models.py` 的临时文件放进预测进程的导入路径。

从仓库根目录可按下列方式运行公开基线与核心实验。第一组直接调用[已有复算入口](../../z-MediPlanAgent/experiments/phase110/evidence.py)，第二组从本 README 读取下方三个 Python 块，按顺序在同一解释器运行。第三块需要已有的本机预测环境 `.venv/gcn-win` 及冻结权重。复算不需要在线对话模型。若只需几何对照，可省略第三块。原事件和运行库只用于核对历史决策，不随本报告复制。

```powershell
Push-Location z-MediPlanAgent
try {
    .\.venv\Scripts\python.exe -B -X utf8 -m experiments.phase110.evidence
} finally {
    Pop-Location
}
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$report = Get-Content -LiteralPath 'docs/Phase 1.11/README.md' -Encoding UTF8 -Raw
$blocks = [regex]::Matches($report, '(?ms)^```python\r?\n(.*?)^```\s*$')
if ($blocks.Count -ne 3) { throw 'Expected three research blocks' }
($blocks | ForEach-Object { $_.Groups[1].Value }) -join "`n" |
    .\z-MediPlanAgent\.venv\Scripts\python.exe -B -X utf8 -
```

核对结果应为 10,523 节点、10,494 对直接通行、578 间共用厅廊的普通诊室。末轮可行数依次为 16、52、42，两科重组为 32。末段各行依次打印模型、变体号、覆盖诊室、端点、与本模型原始集合交叠、截止同分组剩余名额及同分对数。正文记录的未调用情形、失败与采纳边界需要结合原回执解释。

<details>
<summary>复算 1　全量标注、厅廊子图及院落邻近</summary>

```python
from pathlib import Path
from collections import Counter, defaultdict
from statistics import mean, median
import sys, json, math, hashlib
import networkx as nx
from shapely import Polygon

root = Path.cwd()
z = root / 'z-MediPlanAgent'
sys.path.insert(0, str(z))
M = root / 'm-MediGraph/datasets'
def read(path):
    return json.loads(path.read_text("utf-8-sig"))
def rows(name):
    return [json.loads(line) for line in (M / name).read_text('utf8').splitlines()]

catalog = read(M / 'manifest.json')['samples']
assert {Path(r['files']['annotation']['path']) for r in catalog} == set(
    Path('p-平面标注与数据处理/标注试样').rglob('*.json'))
training = read(M / 'splits.json')['partitions']['train']
sem = defaultdict(dict)
for v in rows('space_semantics.jsonl'):
    sem[v['sample_id']][v['space_id']] = v
access = {v['sample_id']: v for v in rows('access_review/direct_access.jsonl')}
primary = {'main','main_entrance','outpatient','outpatient_main',
           'outpatient_entrance','main_outpatient'}
ratios, aspects, courts = defaultdict(list), [], []
totals, steps, train_steps = Counter(), Counter(), Counter()
for item in catalog:
    for file in item['files'].values():
        assert hashlib.sha256(Path(file['path']).read_bytes()).hexdigest() == file['sha256']
    data = read(Path(item['files']['annotation']['path']))
    k = item['sample_id']
    nodes = {v['id']: v for v in data['spaces']}
    assert len(nodes) == len(data['spaces'])
    assert set(nodes) == set(sem[k]) == set(access[k]['space_ids'])
    geom = {i: Polygon(v['polygon_px']) for i,v in nodes.items()}
    assert all(p.is_valid for p in geom.values())
    ty = {i: v['type'] for i,v in sem[k].items()}
    out = {i for i,v in sem[k].items() if v['scope'] == 'outpatient'}
    hc = {i for i in nodes if ty[i] in ('hall','corridor')}
    clinics = {i for i in out if ty[i]=='consultation' and sem[k][i]['level']=='room'}
    waits = {i for i in hc & out if '候诊' in nodes[i]['name']}
    G = nx.Graph()
    G.add_nodes_from(nodes)
    G.add_edges_from(access[k]['access'])
    pub = G.subgraph(hc)
    ratios[item['sample_class']].append(sum(nodes[i].get('area_ratio',0) for i in hc))
    shared = [set(G[i]) & clinics for i in hc if len(set(G[i]) & clinics)>=2]
    totals.update(n=len(nodes), edges=G.number_of_edges(), clinics=len(clinics),
                  shared=len(set().union(*shared)), branches=int(any(d>=3 for _,d in pub.degree)),
                  loops=int(bool(nx.cycle_basis(pub))), matched=int(bool(clinics and waits)))
    halls = set()
    for r in data['relations']:
        if r['type'] != 'entrance' or r['entrance_type'] not in primary:
            continue
        a = r['target']
        totals['primary'] += 1
        pool = G[a] if ty[a] in ('entrance','vestibule') else [a]
        halls.update(i for i in pool if ty[i]=='hall')
    if halls:
        p = max((geom[i] for i in sorted(halls)),key=lambda g:g.area)
        a,b,c = list(p.minimum_rotated_rectangle.exterior.coords)[:3]
        ratio = math.dist(a,b) / math.dist(b,c)
        aspects.append(max(ratio,1/ratio))
    diag = math.hypot(data['image']['width'], data['image']['height'])
    for i in nodes:
        if ty[i]=='courtyard' and hc:
            courts.append(min(geom[i].distance(geom[j]) for j in hc) / diag)
    for i in clinics if waits else []:
        dist = nx.single_source_shortest_path_length(G.subgraph(hc | {i}),i)
        near = min((dist[j] for j in waits if j in dist),default=999)
        steps[near] += 1
        if k in training:
            train_steps[near] += 1
print(totals, steps, train_steps)
print({k:median(v) for k,v in ratios.items()}, len(aspects),median(aspects))
print([sum(x<=t for x in courts) for t in (.002,.005,.01)])
assert (totals['n'],totals['edges'],totals['shared']) == (10523,10494,578)
assert (steps[1],steps[2],steps[999]) == (158,128,23)
```

</details>

<details>
<summary>复算 2　公开输入重建、换门、固定组团遍历及候诊重组</summary>

```python
from copy import deepcopy
from layout_engine import solve, measure, Conflict
from layout_engine.openings import prepare, resolve_exterior, detail
from layout_engine.assembly import grow, materialize
from layout_engine.structure import profile
from experiments.phase110.evidence import public, rebuild
from experiments.circulation.itinerary import journeys
from experiments.circulation.analysis import measure as offline

def move_gate(plan, wall, gate='@main', room='$hall'):
    b = deepcopy(plan)
    _, fit, _ = prepare(p, o, b, plan['pitch'], plan)
    i = next(i for i,d in enumerate(plan['doors']) if d['b']==gate)
    b['doors'].extend(deepcopy(plan['doors']))
    old = b['doors'].pop(i)
    d = fit(room, gate, wall, 'entry', old['width'])
    d.update(anchor=old['anchor'])
    b['doors'].insert(i, b['doors'].pop())
    b['entries'][gate[1:]]['space'] = room
    resolve_exterior(p, b)
    assert len(b['doors']) == len(plan['doors'])
    assert all(b['doors'][j] == t for j,t in enumerate(plan['doors']) if j!=i)
    assert all(b[k]==plan[k] for k in b if k not in ('doors','entries'))
    return b

pairs = [('R001',i) for i in ['R002','R003','R004','R005']]
pairs += [('R015','R016'),('R015','R017')]
legs = [dict(id=i,role='patient',stops=[a,i]) for a,i in pairs]

def metrics(plan, intent):
    result = measure(p, intent, plan)
    assert not result['errors'] and result['reachable']==69
    check = offline(p, intent, plan)
    assert not check['errors']
    paths, errors = journeys(p | dict(trips=legs),intent,plan)
    assert not errors and len(paths)==6
    trips = [t for t in check['routes'] if t['role']=='patient']
    other = profile(plan)['enclosed_rooms']
    return dict(wait=mean(t['indoor'] for t in paths),
                doors=[len(t['doors']) for t in paths],
                patient=mean(t['indoor']+t['outdoor'] for t in trips),
                child=mean(t['indoor']+t['outdoor'] for t in trips[-2:]),
                staff=len(check['issues']['staff_wait']),
                exposed=sum(i not in other for a,i in pairs),
                traffic=result['traffic_ratio'])

def sweep(plan, intent):
    parts = {v['group']:v for v in plan['parts']}
    records = []
    for n, blocks in enumerate(grow(p,intent,parts,c['order'],c['breadth'],c['link']),1):
        q = materialize(p,intent,parts,blocks)
        for delta in (0,-0.35,0.35):
            try:
                detail(p,intent,q,c['pitch']+delta,None)
                resolve_exterior(p,q)
            except Conflict as exc:
                if exc.code in ('disconnected footprint','no secondary face','enclosed gap'):
                    break
                continue
            if measure(p,intent,q)['errors']:
                continue
            if not records:
                assert q['boxes']==plan['boxes'] and q['doors']==plan['doors']
            records.append(metrics(q,intent) | dict(index=n,delta=delta,
                split=tuple(v['space'] for j,v in q['entries'].items() if j.startswith('split:'))))
            break
    print(n,len(records),Counter(x['split'] for x in records),min(records,key=lambda x:x['patient']))
    return n,len(records)

for doc in public()['designs']:
    view = rebuild(doc)
    k,c = doc['label'],doc['control']
    p,o,f = view['problem'],view['intent'],view['plan']
    print(k, metrics(f,o))
    expected = {'D04':(23,16),'D05':(52,52),'D06':(52,42)}
    assert sweep(f,o)==expected[k]
    if k=='D04':
        for wall in [(1,5.8,34.9,47.9),(1,5.8,45,47.8)]:
            print('south',metrics(move_gate(f,wall),o))
        order = list(c['order'])
        order[1],order[2] = order[2],order[1]
        second = solve(p,o,order=order,breadth=46,link=3.2,depth=5,pitch=8.2,weight=2)
        print('second',metrics(second,o))
    if k=='D05':
        gate = next(d['b'] for d in f['doors'] if d['b'].startswith('@split:'))
        link = '$join:'+gate.split(':')[1]
        print('split',metrics(move_gate(f,(0,20.8,51.8,54.6),gate,link),o))
    if k=='D06':
        print('aligned',metrics(move_gate(f,(1,5.8,35.1,37.9)),o))
        for mask in (1,2,3):
            t = deepcopy(o)
            for j,w,num in [(1,'R001',4),(2,'R015',2)]:
                if mask & j:
                    t['groups'][0]['hubs'][1]['rooms'].remove(w)
                    hubs = t['groups'][j]['hubs']
                    h = hubs[0]
                    hubs.insert(0,dict(name=w,rooms=h['rooms'][:num]))
                    h['rooms'] = h['rooms'][num:]
            changed = solve(p,t,**c)
            print('move',mask,metrics(changed,t))
            if mask==3:
                assert sweep(changed,t)==(52,32)
```

</details>

<details>
<summary>复算 3　三种冻结模型和四组输入</summary>

```python
from tools.medigraph import score_batch,FROZEN_RUN
from layout_engine.validation import fingerprint

rooms = read(z/'experiments/phase110/B.json')['rooms']
def project(extra, core):
    nodes = []
    for k,r in rooms.items():
        t = r['kind']
        level = 'open_space' if t=='hall' else 'room'
        if core and t=='vertical_core':
            level='core_block'
        s = dict(type=t,level=level,known='confirmed' if t!='unknown' else 'unknown',
                 scope=r.get('scope','unknown'),functional_zone=r.get('zone','unknown'))
        nodes.append(dict(id=k,semantics=s))
    if extra:
        for k in ('X01','X02'):
            s = dict(type='corridor',level='open_space',known='confirmed',
                     scope='outpatient',functional_zone='Z14')
            nodes.append(dict(id=k,semantics=s))
    return dict(taxonomy_version='0.4.0',instances=nodes)

views = [project(a,b) for a,b in [(0,0),(0,1),(1,0),(1,1)]]
assert fingerprint(views[0]).startswith('0564c3760529c210')
for model in ['GCN','Frequency','MLP']:
    results = score_batch([(v,52) for v in views],model=model,frozen_run=FROZEN_RUN)
    for i,r in enumerate(results):
        pairs = [(e['from_id'],e['to_id']) for e in r['candidates']]
        ids = set().union(*pairs)
        consult = sum(rooms.get(j,{}).get('kind')=='consultation' for j in ids)
        if not i:
            initial = set(pairs)
        print(model,i,consult,len(ids),len(initial & set(pairs)),
              r['cutoff_slots'],r['cutoff_tied_pairs'])
```

</details>
