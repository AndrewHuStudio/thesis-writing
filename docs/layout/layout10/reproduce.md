# 复核与重现实验

**不需要模型服务就可以重生成冻结后的几何并复核逐案交付。** 命令在 `z-MediPlanAgent` 根目录运行。建议先直接验证已归档结果，另开新批次做研究。报告、表和图册在 `../docs/layout/layout10`，本机验收根目录为 `workspace/acceptance/layout10`，可重新生成的图像预览和导出依赖置于 `workspace/temp/l10`。

## 只读验证

```powershell
.venv/Scripts/python -m experiments.layout10.verify
.venv/Scripts/python -m experiments.layout10.verify known
.venv/Scripts/python -m experiments.layout10.verify repair
.venv/Scripts/python -m experiments.layout10.verify fresh
.venv/Scripts/python -m pytest tests -q --disable-warnings --tb=short
```

第一条核对五批输入摘要、可重建种子、两个真实协作组的委托、最终求解源码、两套压缩包内方案与几何摘要、协调版 DXF 摘要及全部文件校验值。另三条可分别重算 6 个历史原题、首批 21 题与第二批 21 题，逐候选比对方案摘要和独立复测字典。完整重生成依赖本仓库、样本源文件和实验环境。源码和清单按字节校验，修改换行符也会使锁失配。归档压缩包不能代替完整工程和 Python 环境。

冻结时使用 Windows、Python 3.12.7、Shapely 2.2.0、NumPy 2.5.5、NetworkX 3.7 和 OR-Tools 9.15.6755。版本清单记录了运行环境，几何求解实际使用自编有限搜索和几何运算。两次冻结均先记录 164 个源码文件及摘要，再调用随机数生成器。文件范围以每批 `lock.json` 为准，制图、后验分析和事后补测脚本另归档。

| 记录 | 值 |
|---|---|
| 10.2.0 源码摘要 | `92c3acf14a1a7e33e15e207cf1bc2aa5344a6bff9dd2aa4386b17c81d181ffce` |
| 10.2.1 源码摘要 | `6b79b34958a7b72f479c7d88afc1d3fae67cdb2fdb6649a1bb8cf05761a06534` |
| blind、repair 种子 | `ea70bae2bbd8fe367b7f401532e0b3fd7c0d3e12` |
| fresh 种子 | `5d1ac62dc5428d3982c99e04ddc5c05a420e6429` |
| live 委托种子 | `live-20261218-v1` |
| confirm 委托种子 | `c92133da00e56257410d27d58f91b28d22c7db5a` |

## 独立实验

以下是另开批次的示例。几何首选项采用 balanced、种子 10。旧版同题读取 Layout09 的本机证据和压缩包并核对原字节。replay 对照锁定的 blind 原输入。blind 自动抽新种子，使用全新目录名。已有同名批次只能在源码和输入摘要一致时补齐缺项。

```powershell
.venv/Scripts/python -m experiments.layout10.survey
.venv/Scripts/python -m experiments.layout10.bench historic historicRepeat
.venv/Scripts/python -m experiments.layout10.bench replay firstRepeat
.venv/Scripts/python -m experiments.layout10.bench blind newHoldout
```

单个案例可按下例检查。若 `plans` 为空，先检查面积、场地和 `journal`。返回候选里可能保留失败方案。只有生成器没有阻断项且委托方验算通过时才进入选案。独立复核收到的是交付坐标和任务条件。

```python
from experiments.layout10 import OUT
from experiments.layout10.audit_site import check
from experiments.layout10.bench import get
from tools.layout10.search import solve

case = get(OUT / "fresh/S02/input.json")
journal = {}
plans = solve(case["project"], case["schedule"], case["required"],
              seed=10, inner=0.16, outer=0.24, journal=journal)
assert plans and not plans[0]["issues"]
assert check(case, plans[0])["ok"]
```

`tools.layout10.search.revise` 支持单扇门加宽、换铰接侧和改推拉。`tools.layout10.local.exchange` 对调两间等面积异功能房的位置，限制调动已修改的房间、受保护的服务对象和必要共墙。两者均返回新版本，调用方要复查候选。追加门位优化的入口是 `experiments.layout10.refine.revise`，独立于模型的修改链。后续若再次运行原始改门或换房流程，需重新执行通行复核，因为这两个工具会由原参数重建开口。

## 多智能体

[模型实验入口](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/experiments/layout10/live.py)为单独的 V2 研究配置。只传合成场地、需求和设计成果。运行下列命令会调用本机已配置的模型服务并消耗额度。使用唯一批次名。第二条只适用于首条已交付并通过独立复测的情况。需要恢复的预算中止或异常见[多智能体记录](live.md)。

```powershell
.venv/Scripts/python -m experiments.layout10.live demoDesign L0A
.venv/Scripts/python -m experiments.layout10.live demoEdit L0A --amend demoDesign
```

A、B 类委托不预填房表。研究角色可自行决定 17 类功能的分组、数量和面积。非候诊单间 12–38 m²、候诊厅 36–60 m²，最多 250 个实体房间和 30 个候诊厅，均是本轮工具边界。C 类按客户明细保留。拓扑的硬关系按指定名称至少一对共墙，不能据此推断同名房间全部相邻。真实角色能根据候选失败重新组织。更改策划或组织后，下游成果失效，须重新选案并取得当前版本审查回执。

历史 `confirm.py` 只接受当时 10.2.0 的锁，现行源码直接执行会拒绝。若需重放历史程序，应在独立工作副本配合该批的 `solver.zip`。不得用历史包覆盖当前 Core。真实模型随机性未固定，不能保证原文或调用序列复现。

## 证据与成图

- [evidence.zip](evidence.zip) 中的 history、blind、known、repair、fresh 各含输入、种子、锁、程序、候选、日志、逐案结论和首案路线。每题 `r01.json` 是第一名。trials.csv 的 first 字段是整题首案通过标志，rank 是具体名次，problems 包含本候选失败原因。首次失利不从分母剔除。
- live、confirm 保留委托、实际工具决定、委派与用量事件、成果、结果、异常和验收。result 的私密跟踪地址改存有无记录。SQLite、服务凭据、原始医院图像不随包分发。完整本机库用于原线程恢复，不能单靠证据包恢复线上调用。resurvey101 和 resurveyEdits 保留旧版与新版路径，strategies 存放四偏好对照。refined、refined2 分别保存第一次和第二次门位复核，`reporting/` 为当期制图与验证脚本。
- [CAD.zip](CAD.zip) 中 73 份 DXF 对应 [plans.csv](plans.csv)。六个历史案例用原名，第二批为 O、D、S 开头，首轮修复复跑用 replay- 前缀。L 开头的 r1、r2、r3 为初次交付、改门和对调。new- 为四个补充任务。模型原案的 geometry 存首次提交时的指标，routes 和表格用现行路径程序复核，早期四条有差异。
- [refined.zip](refined.zip) 含同名的完整 73 份 DXF。37 份更新门位，另外 36 份保持原图。几何与路径按同名 JSON 保存，checks 记录改过门位的复核结果。[coordinated.csv](coordinated.csv) 按 sheet 查找母案、新摘要、开口偏距、数值与 DXF 指纹。父子版本按摘要关系追踪，事后协调和模型再次委托是两条不同的版本分支。

CAD 采用 DXF R2010、模型空间 1 单位等于 1 m，标注字体 SimHei。墙、门、开启弧、门框、推拉轨迹、服务窗口、设备、席位、场地、退界和保留物单独分层。A-AXIS、A-NET、A-MOVE、A-ID 默认关闭，可分别查看轴线、净面、扫掠和编号。原始 73 图合计 150,300 个实体、9,260 条圆弧。每图通过 ezdxf 回读、审计、弧数、半径、90°角与单位检查。未在用户的 Rhino 或 AutoCAD 前台打开图纸。

制图使用本机 PyMuPDF 2.2 和等线字体，DXF 只在导出时使用 ezdxf 1.4.5，已装入临时导出目录。以下命令按顺序在留有本机原始证据的工作副本中再出图，会改写报告表格、图册和校验值。校验既有交付时只用本页第一组命令。DXF 文件创建信息和 PDF 元数据可能变化，应比较几何摘要。

```powershell
uv pip install --python .venv/Scripts/python.exe --target workspace/temp/l10/exportlib ezdxf==1.4.5
.venv/Scripts/python -m experiments.layout10.live_report
.venv/Scripts/python -m experiments.layout10.issue
.venv/Scripts/python -m experiments.layout10.strategy
.venv/Scripts/python -m experiments.layout10.clearance
.venv/Scripts/python -m experiments.layout10.refine
.venv/Scripts/python -m experiments.layout10.atlas
.venv/Scripts/python -m experiments.layout10.package
```

`live_report` 会扫描该根目录下的研究批次。若已另开模型试验，重发原报告应使用保留原批次的独立副本。所有实测均为单层研究平面，材料、结构、消防、疏散、院感、轮椅担架及机电条件仍需专项输入和审查。
