# MediPlan Layout 多尺度门诊平面生成实验报告

离线生成器在三个**人工实验场景**中生成了包含 23、63、154 个空间实例的候选，11 次尝试中有 7 次通过 Layout 02A 几何校验。154 实例的两个合格候选完整保留了 171 条直接通行、304 项指定入口目标和 202 条流线路径。三份原有正式拓扑均在生成入口触发了图结构限制。结果支持继续比较具备明确交通层级的分组布局，医疗流线隔离、复杂拓扑嵌入和建筑质量仍有实质缺口。 [完整数据](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/summary.json)

## 1. 实验输入

首先读取本机验收记录中的当前有效第 4 版 `ready` 拓扑。最接近本次尺度的三份正式成果是 17 实例、420 m² 目标，21 实例、940 m² 目标，以及 35 实例、1,350 m² 目标。未找到同时满足三个目标规模的既有正式成果。因此先保留这三份成果开展原样探针，再建立三个有完整房间清单、明确场地接驳点和实例通行的人工场景。原成果从只读数据库复制到临时库，假设场地独立保存，任务书和拓扑版本与内容摘要写入回执。 [探针 17](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/formal17/case.json) · [探针 21](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/formal21/case.json) · [探针 35](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/formal35/case.json)

| 人工场景 | 单层正式实验输入 | 功能与交通 |
| --- | --- | --- |
| 小型独立门诊 | 23 实例，其中 17 个有房间面积目标，680 m² 建筑面积目标。 [输入](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/small/inputs.json) | 内科和外科两个诊疗单元、接待、门诊药房、公共卫生间、处置、治疗准备和辅助用房。2 个出入口，分别指定患者及医护路径。 |
| 医院门诊功能组团 | 63 实例，其中 53 个有房间面积目标，2,350 m² 建筑面积目标。 [输入](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/departments/inputs.json) | 4 个门诊科室、1 个影像单元、分级候诊、药房、公共服务和洁污辅助。3 个出入口，患者、医护、洁物和污物各有实例路径。 |
| 大型综合医院门诊 | 154 实例，其中 139 个有房间面积目标，7,000 m² 建筑面积目标。 [输入](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/inputs.json) | 8 个门诊科室及影像、门诊检验两个医技组团，另有集中接待、门诊药房、患者服务和后勤空间。3 个出入口、10 条科内支廊。通过校验的候选，最大非走廊空间为 85.001 m²。 |

三个场景的台阶形用地、可建范围和入口接驳点为预先设定的测试条件，房间、关系、进出要求通过 `design_brief` 和 `spatial_topology` 契约写入独立数据库。治疗与准备空间等室对保留明确直通，洁污对保留禁止直通。每个场景以正式实例 ID 展开房间和终点覆盖。1.15 m 是本轮自定义的**开口段试验阈值**。 [人工场景定义](../../../z-MediPlanAgent/experiments/layout_scale_cases.py)

## 2. 算法与建筑组织

采用分层构造式搜索。先从实例通行图抽取主交通、局部连通组与入口接口。对有科内廊的组团，按正式房间面积计算可布置尺度，将有直接关系的室对分配到同一侧并保持它们的共墙。沿主交通组织各组团，独立调整边缘服务房间、分支深度和组团顺序。程序在真实可建多边形上最多比较 25 个平移位置，按越界面积和入口接驳距离排序。仅在正式 `access` 端点形成实际共边的位置计算开口段。不能满足的候选继续交给 02A 记录问题。 [生成工具](../../../z-MediPlanAgent/tools/layout_generation.py) · [02A 校验](Layout02A阶段验收报告.md)

候选变量为组团横纵尺度、沿街进深、候诊厅凸出部、组团间开放距离和主次交通宽度。局部深度、组团位置和全部开口坐标由程序求得。候选未使用人工目标平面、预排房间坐标或静态示意图。离线实验固定比较范围，任一正式引擎或智能体日后可独立选择这些计算工具。 [实验入口及策略](../../../z-MediPlanAgent/experiments/layout_multiscale.py)

| 第三章组织先验 | 在实验中的体现及边界 |
| --- | --- |
| 厅式 | 科室候诊作为公共主街与科内廊之间的分流空间。庭院候选的候诊多边形具有宽厅身与窄接驳段。全院公共大厅的多向分流还未测试。 |
| 街巷式 | 主街、候诊和支廊形成三级组织。医护从后侧进入科内廊，患者由公共侧进入。 |
| 医院街式 | 挂号、药房及共用设施沿公共主街接入。主街的等候承载、停留和导向需要进一步实测。 |
| 庭廊式 | 组团间留出边带，前后交通连接自然围成内部开敞空间。可量化围合空地面积和临外边界长度。 |
| 板块式 | 紧凑候选以较短的连续交通面连接相邻组团，用于对照交通面积与临外界面。 |
| 组团式 | 诊疗、影像和检验分别形成可定位的小区。局部入口、候诊和内部用房由同一布局单元处理。 |

真实门诊研究提供了先组织诊疗组、再布置组内房间的实例。医院分区和交通联合求解可用于下一步比较。现阶段选择不加求解器依赖的构造基线以衡量规模与输入适配性，复杂关系后续可用限时局部约束修复，与当前方案采用同一验收口径。 [第三章组织研究转译](Layout开发方案.md#3-可供-layout-选择的空间组织先验) · [门诊分层布局研究](https://pmc.ncbi.nlm.nih.gov/articles/PMC6896490/) · [医院分区与交通联合求解](https://research.utwente.nl/en/publications/optimal-design-of-new-hospitals-a-computational-workflow-for-stac/)

## 3. 全部尝试

面积取所有室内空间几何的并集。括号内以 10% 的墙体及其他未建模面积预留估算建筑面积，公式为占用面积 ÷ 0.90。几何并集、墙体预留、正式建筑面积目标分别保留。耗时为本机单进程的生成和独立校验各自墙钟时间，单位毫秒，独立的 CPU 时间记录在逐案回执。流程无随机种子、GPU 和模型调用，全部 11 个已生成候选独立重跑后几何摘要及生成回执一致。 [时间及比较原始数据](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/summary.json)

| 场景 | 候选 | 占用面积（估算建面）m² | 生成 / 校验 ms | 02A 及主要失败原因 |
| --- | --- | ---: | ---: | --- |
| 小型 | 紧凑 | 614.5（682.8） | 21 / 33 | 2 个空间超可建范围，面积 28.77 m² |
| 小型 | 庭院 | 653.1（725.7） | 20 / 31 | 2 个空间超可建范围，面积 27.38 m² |
| 小型 | 深进深 | 676.8（751.9） | 27 / 47 | 2 个空间超可建范围，面积 18.08 m² |
| 小型 | 浅沿街紧凑 | 600.3（667.0） | 23 / 34 | 通过 |
| 小型 | 浅沿街庭院 | 608.6（676.3） | 26 / 44 | 通过 |
| 组团 | 紧凑 | 2,106.1（2,340.1） | 45 / 90 | 通过 |
| 组团 | 庭院 | 2,236.3（2,484.7） | 51 / 97 | 通过 |
| 组团 | 深进深 | 2,229.2（2,476.9） | 56 / 99 | 通过 |
| 大型 | 紧凑 | 5,791.1（6,434.6） | 89 / 247 | 通过 |
| 大型 | 庭院 | 6,084.0（6,760.0） | 101 / 196 | 通过 |
| 大型 | 深进深 | 5,965.7（6,628.5） | 96 / 224 | 13 个空间越退线，共 346.18 m²。1 个外部入口失效，98 条正式流线未实现。 |

原有正式拓扑的 6 次尝试未形成几何。17 实例包含当前两条主走廊之间的正式直接边，构造器仅支持通过局部组团连接两条主廊。21 实例的影像候诊、影像及采样，35 实例的候诊与慢病诊室子图，以候诊直接组织房间，缺少现有构造器要求的局部廊。失败记录保留全部冲突 ID 和原始输入摘要。这些回执反映本算法的可表达范围，正式拓扑本身仍为 `ready`。 [三份正式基线探针](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/summary.json)

## 4. 建筑专业评价

7 个合格候选均实现全部目标房间及其正式直接门洞，空间越界和重叠面积为 0，所有指定入口目标可达，各尺度最小几何开口段为 1.20 m。全部有面积目标的实例均在 ±1% 内，跨合格候选的最大单间绝对偏差约 0.006 m²。02A 的严格面积比较仍记录毫米网格离散造成的偏差。医疗路径量测采用门洞和室内代表点的几何见证，出入口以场地接近点检查。 [评价计算](../../../z-MediPlanAgent/experiments/layout_scale_metrics.py)

| 场景与通过方案 | 直接通行 / 指定入口目标 / 流线 | 走廊面积占比 | 患者路径均值 / P90 | 有临外墙的诊疗、检查、处置空间 |
| --- | --- | ---: | ---: | ---: |
| 小型浅沿街紧凑 | 25/25 · 35/35 · 21/21 | 36.4% | 21.0 / 31.3 m | 4/6 |
| 小型浅沿街庭院 | 25/25 · 35/35 · 21/21 | 37.2% | 23.2 / 34.3 m | 6/6 |
| 组团紧凑 | 71/71 · 117/117 · 67/67 | 33.7% | 41.6 / 70.8 m | 2/16 |
| 组团庭院 | 71/71 · 117/117 · 67/67 | 37.5% | 55.0 / 91.2 m | 16/16 |
| 组团深进深 | 71/71 · 117/117 · 67/67 | 37.3% | 58.6 / 97.9 m | 16/16 |
| 大型紧凑 | 171/171 · 304/304 · 202/202 | 30.2% | 78.6 / 127.9 m | 9/61 |
| 大型庭院 | 171/171 · 304/304 · 202/202 | 33.6% | 102.0 / 168.4 m | 61/61 |

- 小型场地的限制来自建筑进深。保留房间、场地和入口条件后，减小独立沿街房间的进深并调整主廊宽度，才使两份候选落在可建范围内。浅沿街紧凑候选更适合控制距离和占地，庭院候选为两个额外的诊疗房间提供临外界面。辅助房间的家具摆放、门扇及等候净宽仍需精细复核。
- 组团紧凑候选把诊疗单元靠近主街，患者路径均值比庭院候选短约 13.4 m。庭院候选得到 493.1 m² 的围合开敞空间，增加了可处理采光及导向的界面，同时占用更多交通面积。深进深候选的经行距离更长，在本组中缺少优先选用的证据。
- 大型候选具备可识别的公共主街、后勤主廊和科内分区，庭院候选的临外界面改善明显。紧凑、庭院两案最长患者路径分别为 146.2、186.8 m。庭院候选把沿街服务线整体居中，挂号与预检距患者入口较远。后续应把首诊接待、次级分流和科室运营权重纳入排位。紧凑候选的尽端与不临外墙房间也需要结合用途控制。
- 大型紧凑、庭院两案的洁物和污物见证路径分别共用约 **507.5 m、652.0 m**，按不同流线集合的共用线段累计。独立入口和组团内禁直通成立，后侧交通仍有实质共享。强制隔离、门控、分时运送和消防均需新增真实约束及验证。单凭点路径可达和零几何错误，不能判定本方案专业通过。

## 5. 图件、环境与复现

| 场景 | 代表性图件与归档 |
| --- | --- |
| 小型独立门诊 | [浅沿街紧凑 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/small/shallow_frontage/plan.png) · [浅沿街庭院 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/small/shallow_courts/plan.png) · [全部候选清单](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/small/case.json) |
| 医院门诊功能组团 | [紧凑 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/departments/compact/plan.png) · [庭院 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/departments/courts/plan.png) · [全部候选清单](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/departments/case.json) |
| 大型综合医院门诊 | [紧凑 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/compact/plan.png) · [庭院 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/courts/plan.png) · [失败候选 PNG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/deep_rooms/plan.png) · [四类流线 SVG](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/compact/flows.svg) |
| 结构化成果与计算 | [大型紧凑几何](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/compact/floor_layout.json) · [大型紧凑校验](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/compact/audit.json) · [大型失败回执](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/deep_rooms/result.json) · [大尺度对比](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/general/case.json) |

候选目录保存 `floor_layout.json`、`criteria.json`、`audit.json`、`result.json`、`plan.svg` 与 `plan.png`，有可达流线时另有 `flows.svg`。平面图按功能组团着色，青色标识主廊，浅蓝标识支廊，黄色标识入口。房间名称、实测面积和实例 ID 在几何报告中逐项可查。SVG 的房间标题显示名称及实例编号。 [无界面渲染清单](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/svg-render.txt)

在 Windows 11、Intel Xeon w7-3465X、Python 3.12.7、Shapely 2.2.0、GEOS 3.14.1 环境，从 `z-MediPlanAgent/` 使用新的输出目录复跑。全量回归通过 196 项测试和 21 个子测试，覆盖原有 Layout 01 与 02A 小规模案例，以及三个尺度的拓扑完整性、重跑一致性和几何失败。大型紧凑候选另用 02A 原 CLI 重放，结果通过且几何摘要一致。 [回归日志](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/pytest.txt) · [CLI 重放回执](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212/cli-replay.txt) · [完整实验包](../../../z-MediPlanAgent/workspace/acceptance/layout-multiscale-20261212.zip)

```powershell
./.venv/Scripts/python.exe experiments/layout_multiscale.py workspace/temp/layout-scale-replay
./.venv/Scripts/python.exe -m pytest -q
```

## 6. 取舍及下一阶段

先扩展候诊厅直接服务诊室、主廊对接、多重服务接口三类嵌入，并优先重跑同一批 17、21、35 实例的正式版。人工场景的多个科室采用同类单元作为量级对照，下一轮需补充差异化专科流程和不规则地块。对大型场景，先从拓扑和现场运营要求分清哪些洁污界面须隔离，再比较短主街、折转主街和多入口局部落位。把局部约束求解用于冲突组团和走廊接口，并用相同上游版本比较几何合格率、首个合格时间、路径量测和专业评价，保留超时及不可表达结果。距离、尺寸、采光、临床流程和设施配置需分别核验。当前结果是离线候选，正式 Layout 委派、Rhino 与 React 接口沿用既有阶段边界。
