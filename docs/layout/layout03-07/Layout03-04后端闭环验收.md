# MediPlan V2 平面后端验收 · Layout 03–04

2026 年 12 月 15 日，MediPlan 在一个合成社区门诊任务中从自然语言需求生成了三版可复测的单层示意平面。四个角色使用真实模型，在同一个 CLI 线程中完成新设计、增加诊室和处理候诊限额冲突。第三版当前有效。过程中有人工提供的验收条件、工具修复、预算续办和一次阻塞后重新委派，尚不能据此认定任意新任务可以一次自主完成。

[当前平面](../layout03-04/feedback/plan.svg) · [患者流线](../layout03-04/feedback/flows.svg) · [正式几何](../layout03-04/feedback/floor_layout.json) · [校核明细](../layout03-04/feedback/assessment.json) · [四角色回执与用量](../layout03-04/evidence.json) · [迁移清单](Layout03-04迁移清单.md)

![平面第三版，西侧入口接东西主廊，南侧为资料室、五间诊室、库房和候诊厅](../layout03-04/feedback/plan.svg)

## 验收结论

| 检查 | 结果 | 范围与限制 |
|---|---|---|
| 后端执行 | 通过 | 1 个线程，4 次任务书、7 次拓扑、16 次候选或冲突记录、3 次平面交付。Layout 和 Lead 各有 3 次成功复测 |
| 正式输入 | 通过 | [场地条件单](../layout03-04/site.json) 只有 project。正式任务书、拓扑、选择与几何由各角色在运行中产生。米制新任务不使用原图门洞或 09 号尺度 |
| 几何和本次显式条件 | 通过 | 三版均无几何错误。终版 8 条净面积取整提示，最大偏差 0.002 ㎡，低于本轮 0.005 ㎡ 逐间容差 |
| 使用检查 | 限定通过 | 5/5 诊室有家具和活动区摆放，9 席满足至少 4 席，6 条患者路径均可实现。库房和资料室按 storage 做了[设备块试摆](../layout03-04/feedback/equipment.json)，两项通过 |
| 空间品质 | 有待改善 | 候诊厅位于主廊尽端。从入口空间到候诊厅约 32.38 m，入口至各诊室约 9.33–24.82 m。实际先候诊再就诊有折返风险，未声明或优化该段行程 |
| 综合专业审查 | 未测 | 不含墙厚及总建面核算、门扇和五金、完整家具、排队峰值、医患洁污分流、消防、无障碍和法规审查。Reviewer 仍负责原有面积审查 |

第三版 [任务书 r4](../layout03-04/feedback/design_brief.json) 要求净面积 144 ㎡，含普通诊室 5 间各 18 ㎡、候诊厅 27 ㎡、库房及资料室各 13.5 ㎡。房间实测合计 144.003 ㎡。加上拓扑补充的门斗 9.999 ㎡ 和主廊 93.915 ㎡，占用并集 247.917 ㎡。门斗与主廊约占 41.9%，有压缩交通面积的空间。图中线段表示开口，色块表示试摆，面积取净空间多边形。

## A、B、C 同一线程的实际执行

验收委托人由测试输入模拟。原始自然语言、确认条件、每次续办消息及参数均在 [evidence.json](../layout03-04/evidence.json) 的 `runs.*.arguments`，会话 ID 为 `9210148b-cd9c-4a1c-8c67-2ed9920eee81`。从新库开始，只预置项目条件和任务范围，不写入任务书、拓扑、旧房间几何或开口。场地西南角为原点，向东、向北为正，红线 42 × 20 m，可建矩形 40 × 18 m。固定核心和绿地各扣 16、9 ㎡，可用 695 ㎡。接近点为 (0, 10)，第三版外门中点为 (1, 12.3)，二者之间另验接近线。

| 阶段 | 项目 / 任务书 / ready 拓扑 | 候选集修订 / 选中编号 | 平面 | 实例 / 开口 | 净面积实测 / 占用并集 ㎡ | 诊室试摆 / 席位 / 路径 |
|---|---|---|---|---|---|---|
| A 初始 | 1 / [1](../layout03-04/initial/design_brief.json) / [1](../layout03-04/initial/spatial_topology.json) | 2 / 2 | [r1](../layout03-04/initial/plan.svg) | 9 / 9 | 135 / 225.999 | 4/4 · 12 · 5 |
| B 变更 | 1 / [2](../layout03-04/change/design_brief.json) / [2](../layout03-04/change/spatial_topology.json) | 10 / 8 | [r2](../layout03-04/change/plan.svg) | 10 / 10 | 153 / 254.799 | 5/5 · 12 · 6 |
| C 试行限额 | 1 / [3](../layout03-04/feedback/design_brief-r3.json) / [5](../layout03-04/feedback/spatial_topology-r5.json) | 11 / 1 | 阻塞，无新平面 | 10 个拓扑实例 | 候诊限额 2.5 ㎡ | 座位足迹下界冲突 |
| C 反馈修订 | 1 / [4](../layout03-04/feedback/design_brief.json) / [7](../layout03-04/feedback/spatial_topology.json) | 16 / 5 | [r3](../layout03-04/feedback/plan.svg) | 10 / 10 | 144.003 / 247.917 | 5/5 · 9 · 6 |

**A 新设计。** Lead 委派 Analyst 编制清单。验收续办消息确认红线 840 ㎡并更正可建面积。Topology 在 A2 多次尝试完整发布，发生 4 次模型流超长，任务阻塞。为减少重复输出，增加 `publish_access_network`。在同一线程续办 A3，沿用正式任务书 r1。Topology 明确选择节点类型、额外交通节点、直接通行边和患者路径，程序展开数量并使用第 4 版普通发布校验。Layout 选用 5 m 进深主廊方案，首个几何虽通过，4 间诊室均缺少试摆见证。模型选择沿共墙移门 4 处，未改房间形状，复测通过后发布。

**B 增加一间诊室。** 以正式需求把诊室从 4 间增至 5 间。Analyst 更新任务书，Topology 走常规修订工具，旧拓扑、候选和几何失效。Layout 试过不同进深、紧凑嵌入和折廊。两次局部试修没有新位置。B 因步数用完暂停，补充逐候选可移门数量和续办说明，模型复读摘要后选择第 6 个方案，移门 5 处得到第 8 个方案。[第一版](../layout03-04/initial/floor_layout.json) 的 9 个空间和 9 个开口 ID 全部保留，[第二版](../layout03-04/change/floor_layout.json) 增加一个诊室及其开口。原对象中 3 个空间和 2 个开口改变几何。

**C 专业反馈。** 验收输入先要求把候诊厅限为 2.5 ㎡，同时在测试场景中预先授权仅在出现实测冲突后改为 27 ㎡。这项授权仅用于本次合成任务，不能代替真实项目委托人确认。Layout 在候选集 r11 算得 4 × 0.6 × 1.2 = 2.88 ㎡，仅座位足迹已超过限额 0.38 ㎡。该下界足以否定 2.5 ㎡，不能据此推定可行最小面积。原问题文本中关于更小可行区间的估计未获验证。

Layout 登记[阻塞问题 r1](../layout03-04/feedback/design_issues-r1.json)，Lead 交给 Analyst。任务书 r4 的 `revision_feedback` 保留原来源和修改理由。拓扑 r6 缺失实例计划，r7 恢复 ready。Topology 尝试复核另一角色的问题被拒绝。Layout 在新快照补齐清单映射，选择 4.6 m 进深并局部移门 5 处，发布 r3 后带完整来源重新测量并[复验销项](../layout03-04/feedback/design_issues.json)。B 到 C 保留全部 10 个空间和 10 个开口 ID，整体进深变化使它们的几何都发生了变化。历史 r1、r2 在最终库中均标为失效。各版局部修订单独核实了房间多边形不变。

## 当前支持范围和完成判据

- 正式交付已验证单层、单入口、一个候诊厅类型、独立诊室、辅助用房直连主廊的 9–10 实例任务。正式搜索上限 60 个实例，属于资源边界。多入口新设计、任意曲线场地和大规模医院的完整交付仍待验。复杂既有建筑另走测绘诊断入口。
- Analyst 确定有来源的数量和单间目标。Topology 确定概念边、实例、经由路径、入口分配和流线。Layout 从同一快照调用 [prepare_layout_input](../../../z-MediPlanAgent/tools/layout_contract.py)，扣固定区，选择主廊、紧凑或临街接触策略，生成新开口 ID 与线段。单入口缺省可绑定唯一入口实例，多入口必须按实例给出接近点。明确的外廓用于测绘重排，新设计以占用并集表达轮廓。
- 新设计的 `layout_interfaces` 用独立 ID、两端实例和来源指定相邻、开放通行、服务或禁止直通。开放通行须有有效 access 开口。服务线段不参与寻路。`prohibited_transit` 限制中间空间。正式分配优先，单入口缺省中继限厅、廊。声明流线校验门段和中间空间 1.2 m 宽路径，端点内完整活动轨迹不在该判据内。
- 本轮的 1.75 m 最短包围边、1.2 m 通行、0.9 m 门前避让、单门诊室试摆 3.35 × 4.2 m 及座位足迹均为试验判据。候诊在沿墙单排中选可行座位数，扣除座位后复核门间通行。单门仅检查门内可接近。实际诊室摆放还需满足家具、活动区和开口的位置关系。
- `layout_criteria` 和工具 `criteria` 可附带来源的数值判据。必选文字没有映射时阻止发布。仅重述完整清单的 `other` 条目可由 Layout 显式声明 `schedule_requirements`，程序复核全部房间 ID、确认状态、数量和逐间面积。自然语言与所选映射的等价性仍需专业判断。暂不支持只有区间、没有确定单间目标的自主分配。
- [工具](../../../z-MediPlanAgent/tools/layout_tools.py) 按同一快照最多保存 8 个可比候选或诊断，记录整体参数、父方案、移门 ID 和模型决策。缺输入、面积矛盾、图冲突、方法不适用和限时搜索未得解分别记录。生成和发布使用 Store 的版本检查与幂等操作。短求解仍占用 SQLite 写事务，未验证多用户并发吞吐。
- `floor_layout.geometry_review` 保持 `unverified`。可选的 `delivery` 绑定候选集修订、编号、裸几何和测量 SHA-256、判据、方法 `metric-schematic-1` 及选择理由。发布与复测重新计算并校验绑定。平面依赖正式三项来源，后续探索新候选不会单独作废已选平面。几何 audit 通过只是其中一项。[完成标准](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/agents/layout_completion.py) 还要求本任务有实际生成或修订、选中候选的检查、当前发布、复测和阻塞问题处理证据。`plan_delivery` 额外核对 Lead 的复测回执。仅分析或拓扑任务仍按原标准结束。

## D 固定输入迁移回归

[重算摘要与输入指纹](../layout03-04/regression.json) 记录实际算法、输入哈希、数量及检查结果。历史档案和旧入口保持原意。这些输入都参与过开发，本轮不作独立盲测或泛化声明。

**正式输入。** 既有 10 实例（任务书 r1、拓扑 r4）和 11 实例（r1、r3）都重新生成，几何通过。两者均使用试验场地，含未确认清单、未核总建面、未映射硬文字和无家具见证的诊室，不能计为正式交付。35 实例（r2、r6）主廊法遇到多接口组团，接触嵌入发现 [K3,3 冲突子图](../layout03-04/nonplanar.json)。观察室、两间治疗室与三处交通节点的九条直接接触要求需交 Topology 复核，结论限于单层接触表示。

**测绘输入。** 复用盲测时的场地、固定核心、开口标识、面积和类型，另取已有观测类别，不读原房间轮廓、历史候选或人工组团。四个工具结果的实例账本、核心位置、面积、边界、重叠和固定避让均在原试验容差内，逐空间最大面积相对误差小于 0.00005%，越界、额外障碍相交和重叠各不超过 10⁻⁶ 求解面积单位。界面核对错误均为 0。仅有接触证据的关系仍限制可达率。

| 重排图 | 方法 | 实例 / 核心 / 其他固定 | 外门 / 服务面 / 仅接触 | 任一外门可达实例 | 诊室试摆见证 | 设备块通过 / 失败 / 未测 | 全部厅试排席位 | 用时 s |
|---|---|---|---|---|---|---|---|---|
| [F · 20 号](../layout03-04/F.svg) | 双翼 | 100 / 10 / 6 | 9 / 2 / 11 | 66 | 2/26 | 3 / 6 / 8 | 165 | 1.90 |
| [G · 19 号](../layout03-04/G.svg) | 成对交通带 | 173 / 20 / 0 | 11 / 5 / 19 | 130 | 13/15 | 19 / 8 / 5 | 414 | 2.91 |
| [H · 13 号](../layout03-04/H.svg) | 平行支廊 | 196 / 13 / 4 | 7 / 3 / 6 | 171 | 21/31 | 21 / 22 / 6 | 44 | 4.32 |
| [I · 09 号](../layout03-04/I.svg) | 多庭院与曲线边界 | 231 / 15 / 6 | 4 / 4 / 11 | 207 | 未测 | 未测 | 未测 | 6.71 |

[F](../layout01-02/Layout02H-F尺度校准报告.md)、[G](../layout01-02/Layout02H-G尺度校准报告.md)、[H](../layout01-02/Layout02H-H尺度校准报告.md) 分别按 46.814428、51.983858、62.081188 mm/px 作同图估算。[I 的比例待核](../layout01-02/Layout02H-I尺度校准报告.md)，62 仅是归一化计算因子。两个同厅外门独立保留。该样本不计真实米制家具、净宽和容量。

使用检查的口径与历史选优有差别。本次每个输入固定用一个均衡顺序和 1.08 形状参数，未沿用旧槽位选优。按有效门段和可通行厅廊求可达实例，分母包含隔离空间。F 缺逐边复核类别，11 条空证据不设开口。G、H、I 分别有 2、1、1 条开口待核，另有概念关系。试排覆盖所有 hall，包括普通门厅，F/G/H 各试 8/20/9 处，H 的 S123 无可接受座位。席位合计只作压力探测。旧图按指定候诊区和指定起点统计，两者不能直接比较。受共墙位置、尺度、矩形和门数限制，F 的诊室试摆通过率尤其低。复杂重排当前只能作为几何诊断，不能宣称达到历史最佳使用水平或具备正式新设计交付资格。

## 运行与恢复记录

基线为 `78bc2d3a485c3fda630adb094c0fa670ccd64a4a` 加本工作树实现。Python 3.12.7、LangGraph 1.2.25、LangSmith 0.16.8、Shapely 2.2.0、NetworkX 3.7、OR-Tools 9.15.6755。接触求解单工作线程、种子 2026、网格 500 mm、4 s、首个可行解、面积松弛 0。正式模型沿用本机配置 `deepseek-v4.1-flash-1017/hs14`。CLI 使用 `--local-research --events --trace`，追踪项目为 `MediPlan-V2`，默认隐藏正文。

| 运行 | 执行结果 | 用时 s | 已报告 Token |
|---|---|---:|---:|
| A | 首次 16 步用完 | 54.28 | 287,355 |
| A2 | 追加 110 步，任务书已发布，拓扑阻塞 | 379.33 | 2,428,596 |
| A3 | 同线程带范围再次委派，r1 交付 | 78.87 | 429,735 |
| B | 新变更任务 68 步用完，保留 7 个候选 | 161.68 | 1,179,688 |
| B2 | 追加 42 步，r2 交付 | 46.26 | 286,507 |
| C | 110 步用完，任务书已修订，拓扑待补 | 239.55 | 2,045,264 |
| C2 | 追加 58 步，r3 交付并销项 | 116.69 | 917,309 |

共 1,076.65 秒，约 17 分 57 秒，含 CLI 调用耗时，不含开发间隔。392 次有用量回报的模型调用共 7,574,454 Token，输入 7,470,442，输出 104,012。A2 另有 4 次模型流超限无用量回报。7 个有权限要求的 LangSmith 追踪链接均在 [runs.*.trace_url](../layout03-04/evidence.json)。测试输入表明无需检索或预测，角色实际仍做了 7 次成功的本地专业检索。Topology 在 A2 首次预测预算超限，随后以 Frequency 为 7 个节点的 21 对关系取 7 个候选，种子 20261207，先验 05-B.1，分类 0.4.0，模型与数据指纹见回执。未强制采纳、未训练或修改模型。高消耗主要出现在拓扑失败重试和长上下文，后续应先精简回读与无效重试。

全套测试 `python -m pytest tests -q -ra --tb=short` 通过 359 项及 21 个子测试，118.69 秒，无失败或跳过。三份 SQLite 交付快照完整性、版本历史、测量指纹及独立文件复算均通过。真实任务验证了步数暂停与续办，本轮未在真实模型中另造 Token 耗尽。Studio 用隔离数据库、无浏览器和同一 `studio.py:graph` 检查健康接口及四个专业节点，未在 Studio 重跑模型。保留原 Studio 数据库，无迁移。前端与 Rhino 未修改或发布。

## 复现与证据目录

在 `z-MediPlanAgent` 使用项目环境执行。以下第一条命令只依赖本报告随附的合成数据，无需模型、运行数据库或旧实验。它重新计算三版测量并与交付指纹比较。第二条命令运行自动化回归。

```powershell
python -m experiments.layout_acceptance ../docs/layout/layout03-04
python -m pytest tests -q -ra --tb=short
```

需要真实重跑时，使用已有模型和追踪配置，在全新数据库中仅载入场地。以下 Python 示例复用首条命令的自然语言、范围和首次预算。将其作为脚本在项目根目录运行，标准错误流为事件。重复运行使用不同文件名以隔离证据。

```python
import json, subprocess, sys
from pathlib import Path
root = Path("../docs/layout/layout03-04")
runs = json.loads((root / "evidence.json").read_text(encoding="utf8"))["runs"]
db = Path("workspace/acceptance/layout-replay.sqlite3")
if db.exists():
    raise FileExistsError(db)
cli = [sys.executable, "mediplan.py", "--db", str(db)]
subprocess.run([*cli, "seed", str(root / "site.json")], check=True)
subprocess.run([*cli, "--events", "--local-research", *runs["A"]["arguments"]])
```

后续以实际 task_id、当前版本、问题 ID 和停止原因续办。预算暂停用 `resume <task_id> --extend-steps N --message ...`，新变更用同一线程的 `resume <task_id> --message ... --task-type plan_delivery --task-scope ...`，范围中 operation 取 revise。原始受阻消息和回答可查 A2、A3、B、B2、C、C2，勿对新线程硬套历史版本或二次授权。模型输出和时长会变动。

本机 [验收根目录](../../../z-MediPlanAgent/workspace/acceptance/layout03-04-20261215) 由 Git 忽略。保留 `project.sqlite3`、各运行的 `.events`、`.args.json`、`.out`、`.elapsed`，三份 `published.sqlite3` 及各自的 export 和 flows。[测试日志](../../../z-MediPlanAgent/workspace/acceptance/layout03-04-20261215/release.log) · [Studio 图](../../../z-MediPlanAgent/workspace/acceptance/layout03-04-20261215/studio-check/graph.json) · [固定样本重算](../../../z-MediPlanAgent/workspace/acceptance/layout03-04-20261215/regression-release)。中间回归目录只保留调试经过，表格采用 regression-release。复跑固定样本须有本机原 Layout 01 联合输入和 02H-F/G/H/I 的只读档案。以下后两条输出目录要求尚不存在。

```powershell
$root = "workspace/acceptance/layout03-04-20261215"
python -m tools.layout_geometry --db "$root/feedback/published.sqlite3" --revision 3 --flow patient1 --flow patient2 --output-dir "$root/recheck"
python -m experiments.layout_regression "$root/replay-fixed"
python -m experiments.layout_acceptance "$root/replay-review" --collect $root
```

下一步建议先给候选比较加上入口到候诊、候诊到各诊室的加权行程及交通面积比例，再用独立的多入口任务验收。需要项目方判断候诊靠近入口与靠近诊室的优先级，以及可接受的绕行上限。若要把 09 号用于米制评价，另需可核对的双向标注尺寸和缺失开口证据。
