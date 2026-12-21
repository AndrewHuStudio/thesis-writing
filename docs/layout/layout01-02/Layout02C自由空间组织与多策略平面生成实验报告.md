# Layout 02C 自由空间组织与多策略平面生成实验报告

Layout 02C 在原样的 17、21 实例正式拓扑上分别生成了多份通过 02A 几何校验的平面。17 实例也通过了凹口、孔洞、长窄地块及入口换边试验。35 实例的正式直接通行包含可定位的非平面子图，现有单层契约下无法满足全部真实门洞。研究同时验证了较大的室内占用差异、直接候诊组织、折形交通和可复验的失败证据。 [技术研究与实验方案](Layout02C技术研究与实验方案.md) · [完整实验包](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212.zip)

## 1. 输入与基线

17、21、35 实例的任务书与拓扑修订号分别为 1/2、1/3、2/6。三个初始场地沿用上一轮的面积、假设退界及接驳点。四份场地压力测试只替换 17 实例的测试场地输入，任务书及拓扑摘要均保持相同。实验只读复制原数据库到隔离目录。23、63、154 实例的人工场景也使用上一轮的原样输入和条带基线。 [上一轮实验](Layout多尺度门诊平面生成实验报告.md) · [原样来源和试验汇总](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/overview.json)

条带代码中，主廊数量、局部走廊数量和双侧条带方向先被固定，房间依附于走廊。17 实例因主廊之间有直接关系触发限制，21 和 35 实例因候诊直接服务多个房间触发限制。正式图越过这些假设时，原生成器在几何求解前退出。 [基线源码](../../../z-MediPlanAgent/tools/layout_generation.py)

## 2. 求解方法

| 环节 | 做法与可检验边界 |
| --- | --- |
| 形式前提 | 从正式实例层提取全部 `access` 边，先检查平面性。生成器无需预指定主廊或唯一组团接口。禁直通和间接路径由正式版及 02A 独立执行。 |
| 场地与位置 | 以 0.5 m 单元建立可建掩膜。单元必须被可建面完整覆盖，退界、凹口和孔洞从候选域剔除。每个空间的位置、朝向、长宽在剩余域内与其他空间共同求解，轮廓是最终空间占用并集。 |
| 真实直通 | 四个相对接触方向作为求解变量。相邻面的有效重合长度至少 1.5 m，再从原几何共边中放置 1.2 m 试验开口。正交矩形是基础形状，折形试验把最高通行度的走廊表示为两块有肩部且正长共边的区域，最后合并为同一个正式空间 ID。 |
| 组团、入口及候选 | 优化项包含建筑包络、同组房间包络、面积差和入口接驳。外界面策略增加诊疗、检查和候诊靠外的代理项。第二次求解要求更改至少约四分之一的通行接触轴，同时保留一部分原轴，排除整体镜像或转九十度就能达到的差异。入口优化另尝试内缩门厅，在入口开口正前方留出 2 m 宽室外接驳带。 |
| 面积范围 | 默认探针的普通空间尺寸域为其目标面积的 86%–114%，候诊与交通为 66%–175%。再以已知正式面积的 ±5% 进行硬限制复跑。所有目标值均来自原文，配置只限定本次求解候选域。02A 保留每处实际偏差。 |
| 独立验收 | 任何求解结果均回读到 02A，重新验证有效几何、退线、互不压占、正式门洞、室外接近、指定入口和流线。有限模型的不可行只覆盖该模型域。无解返回状态、预算及已找到方案分别保留。 |

厅式候诊和复合组团由实际通行边参与布置。街巷、医院街、庭廊和板块提供候选评价方向，例如应保留的外界面、组团凝聚和主次通行的长度。整个过程以空间、接触和场地变量表达条件。经典矩形对偶的充分条件只适用于特定分割，通行边还必须通过实际开口复验。 [求解源码](../../../z-MediPlanAgent/tools/layout_embedding.py) · [Kuratowski 原文](https://www.impan.pl/pl/wydawnictwa/czasopisma-i-serie/wydawnictwa-instytutu/fundamenta-mathematicae/all/15/0/92829/sur-le-probleme-des-courbes-gauches-en-topologie) · [矩形对偶与面积约束](https://pure.tue.nl/ws/files/3390742/1474534208601.pdf) · [CP-SAT 状态](https://developers.google.com/optimization/cp/cp_solver)

## 3. 正式拓扑结果

| 规模 | 首轮与限时优化 | 门洞、规定入口与路径 |
| --- | --- | --- |
| 17 实例 | 首轮两案约 1.35、1.51 s。限时优化两案均通过，22 条直通中 17 条改变接触轴，平面占用对称差 218.25 m²。±5% 约束内仍可生成两案。 | 两类候选均完整落实 22 条直接通行、16 项规定入口目标和 21 条流线。 [优先紧凑](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/optimization-17/formal17/compact/plan.png) · [外界面候选](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/optimization-17/formal17/frontage/plan.png) · [折形交通](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/bent-area-17/formal17/frontage/plan.png) |
| 21 实例 | 原场地首轮两案约 9.06、21.92 s。限时优化两案均通过，28 条直通中 7 条改变接触轴。折形交通也生成了可核验平面，另一折形策略到时无解。 | 合格候选均落实 28 条直接通行、28 项规定入口目标和 36 条流线。 [紧凑](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/optimization-21/formal21/compact/plan.png) · [外界面候选](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/optimization-21/formal21/frontage/plan.png) · [折形主廊](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/bent-21/formal21/compact/plan.png) |
| 35 实例 | 非平面，保留正式图证据。观察室与两间治疗室各自均直接连接治疗候诊、医护主廊和污物走廊，取得 (K_{3,3}) 九条原始边。还可用第二间观察室替换其中一间治疗室，得到另一个见证。 | 在单层、每个空间连通且内部互不相叠、开口必须附真实共墙的建模条件下，这些直接边无法全数成立。请按原边的专业含义确认直通与经由的业务需求。 [冲突对象和九条边](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/topology-proof/formal35/compact/result.json) |

首次可行与最优应分开理解。多线程的 17 实例同配置复验仍得到两份可通过的候选，形体摘要发生变化。21 实例的 0.05 s 时间负对照两案均返回 `unknown`。21 实例折形的外界面求解在约 27 s 返回 `unknown`。两者均保留求解器原始状态。 [重复实验](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/repeat-17/formal17/comparison.json) · [预算负对照](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/timeout-control/formal21/comparison.json)

21 实例在正式面积 ±5%、入口固定于相对两端时，单矩形和折形模型均返回 `infeasible`。员工入口、医护走廊、污物暂存、污物走廊和物流入口这一连续链，在当前尺寸域内最大跨距之和只有 43 m，场地要求 45 m。折形域中的医护走廊仍受同一最小带宽与面积上限，最大跨距未增加。放宽入口形体至边界内 8 m 并显式保留室外接驳带后，严格矩形及折形的四次尝试均在 25–30 s 内返回 `unknown`。这些尝试保留原正式任务书、拓扑和接驳点。 [连续链跨距](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/formal21-span-evidence.json) · [入口内缩矩形](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/recess-area-21/formal21/comparison.json) · [入口内缩折形](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/recess-bent-area-21/formal21/comparison.json)

## 4. 场地与规模适配

| 测试场地 · 同一 17 实例正式图 | 02A | 占用 m² | 患者路径均值 | 可观察到的场地影响 |
| --- | --- | ---: | ---: | --- |
| 凹口 | 通过 | 398.50 | 14.58 m | 房间参与求解的单元绕开右上缺口。 [平面](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/sites/notch/compact/plan.png) |
| 20 m² 可建面孔洞 | 通过 | 388.50 | 12.88 m | 孔洞被建设包络围合，两个科内联系面沿孔洞两侧落位。 [平面](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/sites/hole/compact/plan.png) |
| 地块长宽拉伸 | 通过 | 409.00 | 20.55 m | 平面包络为 43.5 × 13.5 m，患者步行代价明显增加。 [平面](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/sites/long/compact/plan.png) |
| 患者入口改到南侧 | 通过 | 371.25 | 14.07 m | 从南侧接近患者入口并重新落位诊疗组。 [平面](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/sites/south_entry/compact/plan.png) |

23、63、154 实例的条带基线均重放通过。通用矩形域的 23 实例生成两案，25 条直接通行中 9 条改变接触轴，两个患者路径均值为 22.85、23.31 m，基线为 20.97 m。房间临外墙由基线的 4/6 改善到 6/6，凸包内空余由 111.35 m² 增至 317.06–361.25 m²。63 和 154 实例在固定极端入口位置的矩形模型中不可行。同一条后廊必须连接西侧物流入口和东侧医护入口，即使取两个入口的最大水平尺寸，后廊仍至少需跨 84.0、160.0 m。原尺寸域分别只允许 37.5、52.5 m，已形成模型内的长度矛盾。 [规模回放](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/scales/summary.json) · [跨距证据](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/scale-span-evidence.json)

## 5. 建筑专业比较

| 方案 | 已定面积平均绝对差 | 患者平均路径 | 2.4 × 3.0 m 试验矩形 | 临外墙诊疗空间 |
| --- | ---: | ---: | ---: | ---: |
| 17 实例 · 限时紧凑 | 0.18 m² | 12.28 m | 9/11 | 3/7 |
| 17 实例 · 限时外界面 | 0.23 m² | 15.64 m | 9/11 | 5/7 |
| 21 实例 · 限时紧凑 | 1.27 m² | 17.05 m | 9/13 | 2/6 |
| 21 实例 · 限时外界面 | 1.13 m² | 16.57 m | 10/13 | 1/6 |
| 21 实例 · 折形紧凑 | 3.60 m² | 24.40 m | 9/13 | 3/6 |

17 实例的限时外界面布置多获得两间临外墙诊疗空间，代价是平均患者路径增加 3.36 m。21 实例的外界面目标采用了距可建范围外接边界的代理量，实际临外墙房间数下降，后续应直接用真实室外共边及用途加权。折形走廊可以拓展形状，但该次候选比 21 实例限时紧凑方案步行更长且凸包内余地更多。21 实例首轮和优化成果的占用约 419–466 m²，正式总建目标为 940 m²。需进一步查清任务书的墙体、设施及面积构成，并协调展宽的交通组织。 [使用性指标与两方案差异](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/overview.json)

试验矩形为几何包络见证，场景未提供按房间核定的家具、医用设备、使用与转弯尺寸。外接短边和长宽比仅用于初筛，临外墙数无法直接推导自然采光。凸包内余地包含庭院及其他可用开敞空间，需结合房间功能判读。正式入口、面积与通行证据、候选优先级和需人工判读的条文保留在报告及 JSON 中。

## 6. 归档、复现及下一阶段

候选目录保存正式输入、原始求解回执、空间及门洞 JSON、02A 审查、专业比较、SVG 和 PNG。35 次新方法尝试含配置复验与负对照，其中 21 次几何通过、6 次有限域不可行、7 次到时无结论、1 次检出非平面。研究运行使用本机 CPU、OR-Tools 9.15.6755、NetworkX 3.7 及 Shapely 2.2.0。耗时包含模型构建，逐案记录墙钟及进程 CPU 时间。多项探针并行运行，数值用于本机试验比较。全量回归通过 200 项测试和 21 个子测试，17 实例的折形几何另外使用 02A CLI 独立重放。无付费模型调用。 [全量测试](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/pytest-final.txt) · [CLI 重放](../../../z-MediPlanAgent/workspace/acceptance/layout02c-20261212/cli-replay.txt)

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-layout02c.txt
./.venv/Scripts/python.exe experiments/layout02c.py workspace/temp/layout02c-formal-replay --cases formal17 formal21 formal35 --seconds 32 --workers 8 --first
./.venv/Scripts/python.exe experiments/layout02c.py workspace/temp/layout02c-bend-replay --cases formal21 --seconds 27 --workers 8 --first --bend-busiest
./.venv/Scripts/python.exe -m pytest -q
```

优先将图平面性检查前移为正式拓扑交接的只读反馈，并由医疗专业人员核对 35 实例的直通语义。21 实例优先明确正式面积构成和接驳要求，再对比折形、多段交通和尺度受约束的门厅。后续用真实外界面代替外接范围的代理项，并加入必要的家具设备试验尺寸与门扇活动范围。大尺度保留构造基线，待局部接口修复能在正式版上复现后，再扩大通用模型范围。
