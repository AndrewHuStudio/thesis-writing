# MediPlan Layout 研发交接｜01 至 02F

**接手点在 02F 完成之后。先看 154 实例的患者、医护、洁物、污物四类全程，再决定怎样改入口与交通组织。** 目前能稳定生成一类双交通体系的门诊候选，尚未证明任意拓扑、换场地或真实运营条件下都可用。02G 是建议的下一轮研究，本次交接没有启动开发。

2026-12-13 核对。仓库根目录为 `D:\AA2024胡时利\thesis-writing`，工作目录为 `z-MediPlanAgent`。02F 从 `1b65815d` 开始实验，代码与报告已随 `7f7b8253` 纳入 Git。交接时另有未跟踪的 `docs/image/`，保留用户现场。后续以实际分支和工作树为准。

## 接手先做这三件事

1. 在根目录检查 `git status --short`，读[仓库规则](../../../AGENTS.md)和[系统规则](../../../z-MediPlanAgent/AGENTS.md)。先确认用户最新任务。若继续原研究，保持离线，在 `experiments/` 和 `tests/` 增量开发，单个源码文件最多 599 行，实验写入新的 `workspace/acceptance/` 子目录。保留所有正式输入、历史成果与 Core 基线。
2. 先看[三张方案比较](02F/同尺度比较.pdf)、[02F 报告](../Layout02F多尺度多形态门诊平面生成与稳定性验证实验报告.md)第 1、6、7、9 节和[验收索引](../../archive/acceptance.md)。需判断实际门位、房名或临外面时，打开[40 页 A3 图册](Layout02F.pdf)和[逐图索引](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/index.html)。
3. 在 `z-MediPlanAgent` 执行下面的只读基线核对。验收标志是专项 6 项通过、主复验 95 条、组合通过 75 条。若缺本机档案，按文末说明恢复，避免用新编输入代替旧证据。

```powershell
$py = ".venv/Scripts/python.exe"
$r = "workspace/acceptance/layout02f-20261213"
& $py -m pytest -q tests/test_layout02f.py
$rows = Import-Csv "$r/trials.csv" -Encoding UTF8
$main = @($rows | Where-Object { $_.phase -eq "main" })
$main.Count
@($main | Where-Object { $_.passed -eq "True" }).Count
$main | Where-Object { $_.n -eq "154" } |
    Group-Object mode,passed | Select-Object Name,Count
```

## 做过哪些工作，为什么保留多条路线

| 阶段 | 主要发现和可复用入口 |
| --- | --- |
| [01](Layout01阶段验收报告.md) 与 [02A](Layout02A阶段验收报告.md) | [只读 Layout 角色](../../../z-MediPlanAgent/agents/layout.py)已注册。[输入契约](../../../z-MediPlanAgent/tools/layout_contract.py)核对任务书、拓扑 v4、版本和场地。[独立校验](../../../z-MediPlanAgent/tools/layout_geometry/audit.py)从实际多边形与门段建立直通及路径证据。正式设计委派仍未开放。 |
| [02B 多尺度构造](Layout多尺度门诊平面生成实验报告.md) | [构造法](../../../z-MediPlanAgent/tools/layout_generation.py)适合有公共、工作两条主交通和支廊的分层图。旧版有重复长条、内孔和居中门干扰使用的问题。仍是最重要的低成本对照。 |
| [02C 自由嵌入](Layout02C自由空间组织与多策略平面生成实验报告.md) | [CP-SAT 与图嵌入](../../../z-MediPlanAgent/tools/layout_embedding.py)处理更多接触组合。17、21 可行。限时未定、受限模型无解、关系本身冲突须分开报告。 |
| [路线反思](Layout平面生成技术路线反思与研究报告.md) 与 [02D](Layout02D建筑空间组织与协同分割实验报告.md) | 核对 110 张医疗平面。仅局部重分割未消除既有内孔。[区域协同分割](../../../z-MediPlanAgent/experiments/layout02d_partition.py)可以消孔，但未同时改善两案的面积与使用性。厅式、街巷式、医院街式、庭廊式、板块式、组团式作为可组合策略。 |
| [02E](Layout02E交通骨架与空间使用约束协同生成实验报告.md) | [直折廊求解](../../../z-MediPlanAgent/experiments/layout02e.py)与[双门诊室及路径检查](../../../z-MediPlanAgent/experiments/layout02e_use.py)保留给 17、21 类型。21 的一类折廊模型医护廊下界 43 m²，目标 32 m²。这个结论只对该模型成立。 |
| [02F](../Layout02F多尺度多形态门诊平面生成与稳定性验证实验报告.md) | [生成器](../../../z-MediPlanAgent/experiments/layout02f.py)从正式图提取组团，枚举进深和两侧分配，以临床尺度反推开间、候诊与交通，最后试方向和场地落位。[门位与使用](../../../z-MediPlanAgent/experiments/layout02f_use.py)调整共墙内开口后独立复审。主算法为有限构造搜索，未调用全局 CP-SAT。 |

## 输入边界与易误判的结果

- **真实案例与算法输入分开。** 110 张图用于研究，未作盲测。17、21、35 是正式交接的合成任务。23、63、154 是同一拓扑家族的人工压力场景。02F 只重测 17、21 的历史几何，未声称用新算法解决两案。
- **面积差额不能直接变成走廊。** 17 已列 278 m²，目标 420，三条交通未定。21 已列 404，内含 90 交通，目标 940。差额 536 需 Analyst 核实边界和漏项。构造按总量预留 10% 仅用于敏感性试算。
- **35 保持为负例。** [冲突证据](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/35/preflight.json)中两间观察和两间处置均直连污物通道、治疗康复候诊、医护洁供通道，形成四个共享边的 K₃,₃。保留全部 56 条直通。经其他空间可达、业务邻近、受控转运与直接开门的语义由上游确认，未经授权不得删边或降级。
- **02F 的成功率有多个分母。** 19 组探索各重跑种子 2026，19/19 逐项相同。2027 至 2031 五种子共 95 次，全部通过 02A，75 次同时通过已测房间、路径、面积及内孔检查，按 10% 构造预留进一步筛选剩 60 次。场地扰动另算，9 次中 7 次落位、5 次组合通过。种子只扰动局部排序与镜像。154 的错列多厅和双侧内街轮廓重合约 97.5%，应视作同族变化。
- **控制变量。** 旧案只移门或调门宽，23 的限定试排由 5/15 到 9/15，63 由 25/43 到 43/43，154 由 54/104 到 104/104。新分割可独立归因的收益包括消除原案 11.00、39.61、144.48 m² 无用途内孔。预留采光庭须与实际孔洞精确匹配，另列未开发土地、凹口、狭长残片。保留[专业依据和未验证项](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/专业资料与使用边界.md)，不能把几何或样板试排通过写成规范合规。

## 下一轮建议从这三份 154 实例对照开始

建议方向为 **Layout 02G　场地接驳、整体组织与医疗流线联合优化**。23 以采光庭和单侧医院街作小规模回归，63 以单侧医院街和中段分流厅作接驳回归。63 中段厅患者室内均程 30.7 m，含接驳后 72.6 m，反而长于单侧医院街的 46.8 m。154 优先解决下表暴露的矛盾。

| 方案与图纸 | 患者 | 医护 | 洁物 | 污物 |
| --- | ---: | ---: | ---: | ---: |
| [02B 原几何只调门](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/154/control/02B-doors/archive/plan.pdf) | 100.09 | 130.12 | 81.73 | 84.29 |
| [横厅分诊 cross](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/154/pilot/cross/2026/plan.pdf) | 74.74 | 189.33 | 135.55 | 130.94 |
| [内勤外诊 staff](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/154/pilot/staff/2026/plan.pdf) | 104.44 | 156.54 | 193.35 | 194.17 |

表内为含室外接驳的平均路径长度，单位 m。旧案为单次移门对照，新案为五种子均值，图示为探索种子。按申报路径等权，未模拟真实流量。横厅的医护入口室外段约 101.7 m，内勤外诊的物流入口室外段约 129.4 m。横厅约 1094.8 m² 廊面积同时服务洁、污，指空间共用，不能直接推断同时交叉。

1. **先固定房间和正式关系。** 在输入副本上复核落位与入口。当前 `siting()` 用入口到锚点的直线距离比较落位，真实室外绕行在后验审查中才体现。优先比较同一几何不同落位、同一场地不同交通组织，保留原锚点组作为对照。
2. **再判断是否需要上游调整。** 仍有较长绕行时，区分几何位置、场地接驳条件、拓扑强制共享三类原因。若需新增独立洁污廊、改变接驳或调整受控服务关系，列出涉及的实例、路径和确认项，等正式输入获批后另开版本。
3. **用分项结果选型。** 同条件报告四类室内和全程、P90、共同使用的廊面积与路径共线、候诊余量、临外及临庭界面、无效内孔、构造后预算。保留不同取舍的方案。沿用 02F 单线程原种子复现与五种子比较，并把换场地结果独立列出。图纸沿用真实开口、入口 ID、红三角、接近路径和统一尺度。暂缓正式智能体、Rhino、React 及训练。

## 证据位置与恢复

- 当前本机根目录为 [layout02f-20261213](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213)。先读 [trials.csv](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/trials.csv)、[复核结果](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/verification.json)及[清单](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/manifest.json)。定位单案用 `154/main/cross/2027/` 这类路径。几何、审查、试排、土地、路径与回执分别在 `floor_layout.json`、`audit.json`、`usage.json`、`land.json`、`routes.json`、`result.json`。
- [执行入口](../../../z-MediPlanAgent/experiments/layout02f_run.py)中的 `SOURCES` 指向旧输入和源库。[移门对照](../../../z-MediPlanAgent/experiments/layout02f_ablation.py)、[场地扰动](../../../z-MediPlanAgent/experiments/layout02f_site.py)、[指标](../../../z-MediPlanAgent/experiments/layout02f_metrics.py)、[复核](../../../z-MediPlanAgent/experiments/layout02f_verify.py)与[专项测试](../../../z-MediPlanAgent/tests/test_layout02f.py)按需查看。完整命令见 02F 报告第 10 节，重跑使用新目录。
- Git 不含 `workspace/`。换设备阅读可携带[实验包](../../../z-MediPlanAgent/workspace/acceptance/layout02f-20261213/Layout02F-evidence.zip)，解压到独立位置以保护当前代码。完整重跑还需原 `layout-multiscale-20261212`、`layout02c-20261212`、`layout02d-20261213`、`layout02e-20261213` 存档及第三章样本库，包中不含源 SQLite 与原图库。项目虚拟环境跑算法，系统 Python 配合 Playwright、PyMuPDF 和无界面 Edge 印图。
- 02F 原验收为 218 项及 21 个子测试通过。本次交接重新跑了 6 项专项测试，核对清单中 1541 份文件均与 SHA-256 一致，未重跑主实验或全量测试。交接仅新增此文档。
