# Layout11　实验记录与复现

**2026 年 12 月 18 日，按两份冻结委托集重新求解，47 题的 188 份完整方案、复核结果及 47 份首案路径均与首次存档相同。** [复放记录](../../../z-MediPlanAgent/workspace/acceptance/layout11/recheck.json)列出批次、题号和每个候选的摘要。结果只覆盖本次版本及输入。模型未设置随机种子，其文字和决策不能保证重现。

## A　确定比较对象

先读 Layout07 的 section、fit_site，08 的 cells、commons，09 的 frame、response，10 的 partition、organization、location、search 与智能体接口。对读 07BF、08、09、10 图册和 73、75、91、95、15 原图。[版本审计](methods.md)保留旧程序的入口与测量条件。复核 297 条 Layout10 存档，重生成原 21 题的初始与定位候选，175 个留孔初排都在定位时消失。此次只改变研究入口，保留 10 的矩形高密度路线。

[实图统计](survey.md)使用 110 份标注和经复核的通行关系，统计训练部分按 20261207 划分，仅把外轮廓填充率的分档中位作为选案软参考。标注范围不明、用途缺失与尺度限制保留在实测表里。未修改数据，未重新训练模型。

## B、C　场地与组团

先用 34 间小型委托和 F 的 50 间房试排，检查转向、围厅、受控入口与必要共墙。生长法从可用通廊边向外扩展，递归法从场地净深向内分配。两者分别试验不同房间进深与接入方向。通过后扩至 X08、Y09、Y10 和 200 间以上。下列开发记录只用于定位问题。

| 本机批次 | 目视检查与发现 | 处理 |
|---|---|---|
| [first](../../../z-MediPlanAgent/workspace/acceptance/layout11/first) | F 的诊室可以围厅，但 16 条员工路径经候诊。与 73 的护士站工作区对照，患者厅承担了过多内部交通。 | 试加独立工作廊与受控后门。开发中源文件发生变化，批末一致性检查未通过。 |
| [scale](../../../z-MediPlanAgent/workspace/acceptance/layout11/scale) | S05 初排有 85 条员工路径经候诊。S08 转向后仍有重复长翼。与 15 的长短翼和跨翼联系对比，单靠增加转折无法缩短通行。 | 增加穿厅、连续排列与最远路径比较。开发期快照发生变化，不纳入冻结结论。 |
| [adjust](../../../z-MediPlanAgent/workspace/acceptance/layout11/adjust) | 10 题首案复核通过。F、court 穿厅减少，局部试案有门垛不足、门口方形通行受阻和诊室无可用门位。 | 对不满足门位的候选保留拒绝原因。继续检验厅端转角、分支接入和通行。 |
| [corners](../../../z-MediPlanAgent/workspace/acceptance/layout11/corners) | 7 题首案复核通过。F 有 14 间诊室直接开向本科厅，仍有 10 条员工路径经候诊。 | 保留方向变化与厅端房间，拒绝门口通行失败者。另开正式批次。 |

## D　深化、调整与制图

沿用 Layout10 实体墙、门扇、家具、入口、角色路径与委托方复查。新布局增加受控医护门和局部接入。每份输出先落盘再读回。第一轮正式同题深化中有 11 次方形通行失败、2 次超出可建区，另抽批次有 6 次方形通行失败、2 次超界和 1 次员工不可达。失败项保留在各题 journal.json，均未进入四案存档。

另做扩库、加宽单门、移除医护后门与同进深房间调序。按母版摘要追踪局部改动。图册第 40、41 页可对照库房与首间诊室门，第 65 至 78 页单列调序后的图。全部图使用同一份已复核坐标。第 79 页单因素改变场地，第 80、81 页将真实原图与生成平面并排。已逐页渲染、检查页数和文字，并目视抽查同题、围庭、局部、实模、修订及案例对读页。

[页码清单](../../../z-MediPlanAgent/workspace/acceptance/layout11/pages.json)与[图纸清单](../../../z-MediPlanAgent/workspace/acceptance/layout11/drawing-audit.json)按相同顺序记录 74 个平面。CAD 包为 R2010，单位米。用 ezdxf 回读后无错误或自动修复，11,435 条门扇圆弧逐一核对了数量、半径和 90° 转角。另按 SHA-256 复核压缩包内各文件，并比较平面摘要。原建筑图仅供研究对读，未作为施工底图。

## E　真实模型

[五角色记录](live.md)包括 34 间房试点、冻结后的 68 间房正式试验与同任务续办。模型为 tokease 的 deepseek-v4.1-flash-1214/bd3。累计 98 次模型调用、887,998 tokens。五个角色使用同一款真实模型。试点出现文字与候选错配，后续把构思编号、候选编号与实测数据一起交付。正式委托首次用尽 48 步，在原检查点追加预算并提示选案权限后完成。模型未参与新抽 21 题的出题与独立验收。

## F　冻结、对照和补测

- Python 3.12.7、NumPy 2.5.5、Shapely 2.2.0、NetworkX 3.7。制图使用本机 PyMuPDF、等线和微软雅黑字体，CAD 回读使用 ezdxf 1.4.5。复现需保留项目数据、字体与原 Python 环境。
- 生成器 11.0.0，求解种子 11，内墙 0.16 m，外墙 0.24 m，策略 balanced，方法 auto。每题生长最多深化 6 案，递归最多 4 案。正式批次均未按结果换题或替换首案。新抽批次的留出范围只覆盖新参数和新委托。
- [同题锁](../../../z-MediPlanAgent/workspace/acceptance/layout11/historic/freeze.json)和[新抽锁](../../../z-MediPlanAgent/workspace/acceptance/layout11/heldout/freeze.json)包含 177 个文件。共同源摘要为 `2415ee2a3cb4df567ea1a1580f6ea6c87d5863e05d27956e7d5e9dbc80816735`。锁定后才抽取种子 `36fa3779f3a48dc222c4875bcc312be33f682a0d`。已从原图来源和该种子重新构造出完全相同的 21 题。后续分析、出图和打包脚本不参与冻结求解。
- 同题 26 题、首次 104 案全部复核通过。新抽 21 题、首次 84 案全部复核通过。复放时比对源文件、压缩快照、输入摘要、首案路径、全方案及独立复核结果。另有[四类对照与后门消融](../../../z-MediPlanAgent/workspace/acceptance/layout11/controls/summary.json)、[单因素场地变化](../../../z-MediPlanAgent/workspace/acceptance/layout11/sensitivity/summary.json)及[墙端协调](../../../z-MediPlanAgent/workspace/acceptance/layout11/coordinate/summary.json)。配对和同题备选详见[总报告](README.md)。
- 全库 [451 项测试与 21 个子测试](../../../z-MediPlanAgent/workspace/acceptance/layout11/regression.log)通过，无跳过。独立专业复核只验证列明事项。未开展临床运行、通行容量、规范合规或真实医院委托交付验收。

### 按实体房间数补测

分别用 layout11-scale-100、layout11-scale-150、layout11-scale-200 确定随机序列，取首份符合房间数的详细清单，随后生成斜边地块。墙厚与冻结种子保持不变。[三题记录](../../../z-MediPlanAgent/workspace/acceptance/layout11/scalecheck/summary.json)不计入盲测。数值为首案实测。

| 实体房 | 通过 | 患者中位 / 最远，m | 员工中位，m | 员工穿厅 | 交通占比 | 最长连续排 |
|---|---:|---:|---:|---:|---:|---:|
| 100 | 4 / 4 | 91.56 / 144.95 | 72.86 | 0 | 37.42% | 9 |
| 150 | 4 / 4 | 118.42 / 221.44 | 63.63 | 18 | 37.89% | 8 |
| 200 | 4 / 4 | 146.83 / 258.10 | 73.40 | 24 | 38.86% | 5 |

三张首案均已打开核图。100 间方案的南侧长排最明显。150 间的两向候诊接在分支交界，北翼仍有连续排列。200 间方案通过分散候诊和转折缩短了单排长度，几个分支重复使用相近的局部单元，仍需检查穿厅和远端通行。

## 如何复查

在 z-MediPlanAgent 下执行。现有工作区可直接运行下列命令。recheck 仅重写独立复放摘要，保留原始输入、排序、计划和审查记录。复放不调用语言模型。

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
.venv/Scripts/python.exe -X utf8 -m experiments.layout11.recheck
.venv/Scripts/python.exe -X utf8 -m pytest -q
```

[源码包](source.zip)按 V2 相对路径收录冻结源文件、实模运行依赖和实验脚本。[证据包](evidence.zip)的根目录对应 workspace/acceptance/layout11，另含 baseline 下的 26 份旧输入和旧首案，以及 tables 下的四张汇总表。冻结快照位于 historic 和 heldout 内。live 下的 decisions 只导出工具、角色、参数和是否受理，续办部分只保留新增决策。私密追踪链接、数据库和原始事件仅在本机保存。两个包供研究复核，未打包完整仓库、历史原始数据、原始影像、字体、凭据或 Python 环境。

下列为原始执行入口。需要重新建立所有批次时，使用含 09、10 原始档案和研究数据的独立工作副本。独立抽题会产生新种子。bench 只在原文件锁及输入完全匹配时续跑，已完成的题会跳过。其他对照使用新目录，生成表格和图册会重写副本内相应文件。图册依赖已有实模选案和独立复核记录，原模型调用与续办条件见[协作记录](live.md)。

```powershell
.venv/Scripts/python.exe -m experiments.layout11.survey
.venv/Scripts/python.exe -m experiments.layout11.survey_plates
.venv/Scripts/python.exe -m experiments.layout11.baseline
.venv/Scripts/python.exe -m experiments.layout11.bench replay historic
.venv/Scripts/python.exe -m experiments.layout11.bench blind heldout
.venv/Scripts/python.exe -m experiments.layout11.compare
.venv/Scripts/python.exe -m experiments.layout11.controls controls
.venv/Scripts/python.exe -m experiments.layout11.sensitivity
.venv/Scripts/python.exe -m experiments.layout11.scale
.venv/Scripts/python.exe -m experiments.layout11.coordinate coordinate
.venv/Scripts/python.exe -m experiments.layout11.recheck
.venv/Scripts/python.exe -m experiments.layout11.atlas atlas
.venv/Scripts/python.exe -m experiments.layout11.atlas cad
.venv/Scripts/python.exe -m experiments.layout11.archive
```

[打包程序](../../../z-MediPlanAgent/experiments/layout11/archive.py)按本次 188 案复放规模和正式实模快照核对，生成 [SHA256SUMS](SHA256SUMS)。本地开发试次与新批次分别保存，未将研究配置接入 Studio 或正式 Rhino 插件。
