# MediPlan Layout 研发交接至 02H-A

**02H-A 已完成一次单中庭固定轮廓的离线重生成。几何和正式关系通过，房间使用与构造余量仍有缺口。下一步由用户在新对话中安排。** 若新对话只要求了解进度，读完本页即可。此前提过的 02H-B、双庭院验证和自主外形生成均未立项或启动。

2026-12-13 核对。项目位于 `D:\AA2024胡时利\thesis-writing\z-MediPlanAgent`。02H-A 代码、测试、报告和验收索引已随 `95654713` 纳入 Git。交接时仓库 HEAD 为 `7d8dec89`。原有未跟踪的 `docs/image/` 保持原状。

## 研究到哪里了

- 01 至 02F 的演进见[前一份交接](Layout研发交接至02F.md)。其中提到的下一步 02G 已经完成，详见[110 张真实案例研究](Layout02G真实医疗建筑平面组织规律与生成质量差距研究报告.md)和[02G 方法与对照实验](Layout02G建筑平面生成方法深化与真实案例对照实验报告.md)。
- 02H-A 将规则搜索改为固定建筑轮廓下的内部重生成。用户给的五张截图 H1 至 H5 均有原图、像素标注、矢量边界和叠加图。只有 H5 日文中庭门诊进入求解。H4 是双病区双庭院，尚未生成。
- 主证据见[02H-A 实验报告](Layout02H-A真实建筑外轮廓提取与固定边界平面重生成实验报告.md)和[14 页图册](Layout02H-A.pdf)。图册第 2 至 6 页是五图读图，第 7 至 10 页看方案、冲突和交通，第 11 至 14 页看诊室、采样门、入口与验收。

## 容易误读的结论

H5 无可靠比例尺。33.55 毫米/像素是按目标总量等比缩放的测试假设。外沿有四段较长的断线，外门、墙厚、柱网和实际净楼板待核。合成接驳点来自测试输入。截图外沿、庭院孔、暂定楼板和真实场地红线分开处理，未获得真实红线。求解没有使用原图内部房间和门洞坐标。

| 存档目录 | 试验条件与结果 |
| --- | --- |
| A | 使用 02G 正式测试分支，平面哈希与旧档一致。A 的边界文件未参加求解。 |
| Bmain | 在 A 的 500 毫米直排模型中锁定 H5，模型不可行。B 和 B34 是其他尺度。不可行结论仅适用于该模型和格网。 |
| C | 与 Bmain 用同一边界。预设单庭分翼的功能相对方位，枚举 160 组尺寸与切分参数，12 组通过预筛，选 1 组完整审查。尚未证明能自动处理其他轮廓。 |
| Cdoor | 只把最终方案第 003 号门改回旧位置，采样路径再次阻断。早期 C5c 还改过外门，不能用来单独归因。 |
| Creserve、Cplus | 暂定域内缩 100 毫米后没有候选。放大到 33.94 毫米/像素改善采样室，但已改变总量，不能代替主试验。 |

正式输入沿用 02C 的合成 formal17。C 的 17 个实例、22 条直通、9 条禁止直开关系全部保留，23 道几何开口含 1 道外门，21 条指定路线无阻断。无越界、重叠或侵占中庭与四处核心。这里的开口按共墙线段校验，未涉及门扇、五金和施工净宽。

**使用质量只部分通过。** 02F 原检查通过 5/12，固定门位、仅转动坐标后补证 3 间诊室，合计 8/12。其余 5 个空间没有专用试摆。两间处置室的旧试摆下限 21.525 ㎡ 大于各自 20 ㎡ 任务目标，折形洁物间未获矩形试摆证明，采样室 1 宽度差 60 毫米。与 A 相比，C 交通面积从 83.00 增至 115.05 ㎡，试排候诊座位从 26 降至 17。按 10% 构造预留估算总量为 436.73 ㎡，超过目标 16.73 ㎡。

## 按新任务查找材料

| 用户关心的内容 | 入口 |
| --- | --- |
| 原图及边界疑点 | [原图](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/source)和[标注](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/boundary)，代码为 [sources](../../../z-MediPlanAgent/experiments/layout02h_sources.py) 和 [boundary](../../../z-MediPlanAgent/experiments/layout02h_boundary.py) |
| 任务书、空间关系和生成过程 | [冻结输入](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/inputs.json)、[A/B 入口](../../../z-MediPlanAgent/experiments/layout02h_base.py)、[C 分割与选门](../../../z-MediPlanAgent/experiments/layout02h_banks.py) |
| 具体空间及失败原因 | [C 逐室记录](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/C/quality.csv)、[独立复核](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/C/review.json)、[25 组回执](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/verification.json)、[校验代码](../../../z-MediPlanAgent/experiments/layout02h_review.py) |
| 重跑与出图 | 实验报告第 6 节有完整命令。另见[专项测试](../../../z-MediPlanAgent/tests/test_layout02h_a.py)、[图册代码](../../../z-MediPlanAgent/experiments/layout02h_atlas.py)、[验收索引](../../archive/acceptance.md) |

**本机实验资料不随 Git 自动恢复。** [证据包](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/Layout02H-A-evidence.zip)保留本阶段原图、标注、输出、报告及代码快照。完整复跑另需本机 `workspace/acceptance/layout02c-20261212/optimization-17/formal17/` 中的 inputs.json 和 source.sqlite3。缺档时先区分“无法复跑”和“实验未通过”。C0 至 C5 早期版本有参数和回执，未逐版保存全部生成源码。

已存档的[专项测试](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/focused-final.log)为 5 项通过，[全量测试](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/regression-verified.log)为 235 项和 21 个子测试通过。[空目录复跑](../../../z-MediPlanAgent/workspace/acceptance/layout02h-a-20261213/reproduction.log)核对 9 组运行和 20 份标注文件一致。以上均为离线试验。未联调 Rhino、前端或发布正式方案。

若用户安排继续研发，先核对最新工作树及[仓库规则](../../../AGENTS.md)、[系统规则](../../../z-MediPlanAgent/AGENTS.md)。沿用原输入做对照时，保持任务书、正式关系及 110 张样本原样，另建实验目录保存新结果与失败回执。用户尚未指定下一轮的案例、算法或验收目标。
