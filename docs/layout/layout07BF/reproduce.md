# 复核、重放与源码索引

**检查本轮结果先读 evidence.zip 内的 JSON 和 measurements.csv。重算时在独立项目副本下运行，原验收目录保留不动。** 本地证据根目录为 `z-MediPlanAgent/workspace/acceptance/layout07BF-20261217`。相对路径都从 V2 目录开始。

## 恢复本轮材料

- [source.zip](source.zip) 采用 V2 相对路径，包含本次变更的后端、提示词、实验和测试文件。保留仓库基线 679e5154 的目录结构，在独立副本的 z-MediPlanAgent 下展开。它是增量源码包，仍需基线依赖。开发指南和总验收入口的文字更新另存于当前仓库。
- 复测会读取与 z-MediPlanAgent 同级的 [m-MediGraph/datasets/taxonomy.json](../../../m-MediGraph/datasets/taxonomy.json)。基线已有此文件，版本 0.4.0，SHA-256 为 `ce770af76b383657850aa0f8e7cfde0a201f77ceb44fde3d5ed59b4be39095cf`。只复制 V2 目录会导致空间语义复核失败。这里只读词表，不加载模型权重。
- [evidence.zip](evidence.zip) 内为相对证据根目录的资料。无数据库、环境配置、模型请求原文、追踪地址或原始医院图纸。两个压缩包均有 manifest.sha256。外层文件的校验值见 [SHA256SUMS.txt](SHA256SUMS.txt)。
- 在独立副本里将证据包展开到 `z-MediPlanAgent/workspace/acceptance/layout07BF-20261217`，确保 `z-MediPlanAgent/docs/layout07BF` 目录存在。只核对量测表与附表可直接运行 `python -m experiments.layout07bf.report`。核对公共候诊图使用 `python -m experiments.layout07bf.cohesion shared-halls audit`。后者重写独立副本中的该项复核记录。
- 原始标注调查需要仓库中既有的标注试样、manifest、splits 与 access_review。抽样和几何复测只读聚合先验与构造任务。完整项目库及每个环节的工具调用仍保留在本机原验收目录。
- 环境为 Windows、Python 3.12.7，Shapely 2.2.0、NetworkX 3.7、NumPy 2.5.5、OR-Tools 9.15.6755、jsonschema 4.26.0。图册使用 PyMuPDF 和 Windows 等线字体，另以 Poppler 全页渲染。随机种子只负责生成候选和试题，不能替代保存的实际几何。

| 证据位置 | 复核内容 |
|---|---|
| survey.json、morphology.json | 110 张资料的清单与通行图散列、聚合统计、逐方法实门分布 |
| control/M、N、H | 06 的 shared、gate、side 各自含输入、拓扑、试排和结果。A 含候选、发布数据和选案记录。A 的原输入按同题 shared/input.json 的 project、brief 取回，使用 options 的来源散列核对 |
| comparisons.json | 各题全部候选、原合格状态、共同判定、共同代价，以及 T 的成对门图和轮廓交并比 |
| final、blind、paired/standard | 正式工具入口开发与留出。各题 input 为清单与场地，options 为全部试探和比较，r01 等为按发布次序的拓扑、几何、指标与回执，result 记录已发布列表 |
| relay、paired/relay | 独立医护口实验。内部以脚本生成候选，正式工具负责采纳、落图、发布和复核 |
| courts、courtyard | 同一组团拆为两支廊的两轮独立实验。初版源码另存 courts/court_v1.py。初版入口冲突与其余失败均保留 |
| shared-halls | 七组公共候诊配对试验。每题 base 为公共候诊原委托，allocation 记录服务表、各厅负荷和跨厅情况。plain、grouped 各留所有试排，仅发布首案。audit 按原始委托重新求解并从图形独立复测 |
| revision-final-S、revision-final-T | before、after、rebuilt 和 change.json。局部修订选取有条件延长的第 4 案，未声称任一原方案都能原位加房 |
| audit.json、各分支 audit.json | 从独立 JSON 复测的逐方案成果。局部修订的全局重排对照 rebuilt 与后加的 shared-halls 只发布首案，其余批次核对全部已收录候选 |
| matched_roles.json | 六道共同成功题，取各自首案，按同一角色和同一个目标 ID 重算，并保留取消廊道权限后的绕厅计数 |
| blind、paired 中的 lock、seeds、inputs | 两次全部源码散列、抽样先后、种子和原始输入。V 轮的标准和分流使用相同的题目 |
| frozen.zip、replay/matches.json | 冻结时所校验的源文件字节、最终修复后的对应结果。每一份回执有几何、评估、就诊服务与角色路径四类散列 |
| live.json | 四次控制与诊断、四次真实新分支调用的状态与产物版本。失败不是一次模型完成的设计 |

## 校验顺序

在独立 V2 工作副本使用项目虚拟环境。下列命令使用当前版本，输出目录名须未被占用。重放使用两轮当时保存的输入，不会重抽题目。保留已完成的子目录便于恢复，遇到部分写入时应另起新目录并保留原错误。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m experiments.layout07bf.replay verification-new
.\.venv\Scripts\python.exe -m experiments.layout07bf.roles
.\.venv\Scripts\python.exe -m experiments.layout07bf.compare
.\.venv\Scripts\python.exe -m experiments.layout07bf.report
.\.venv\Scripts\python.exe -m experiments.layout07bf.atlas
```

[重放脚本](../../../z-MediPlanAgent/experiments/layout07bf/replay.py)逐字检查 frozen.zip 与两份锁文件，并断言唯一源文件差异是 `tools/layout07/__init__.py` 的旧搜索函数导入别名及对应调用。随后用原始种子重新构造每题，比对输入散列并逐案生成。两份 options 仅去掉 elapsed_s 后逐项相等。所有通过方案还要比对独立回执。若当前源码已继续演进，请用本次源码副本进行此项复核，禁止通过更新原锁文件消除差异。

重新执行开发实验可用以下命令。最后两个脚本以优先考虑科内留置策略后的序号 1 选择基准方案。正式采用的原候选号均为 4。

```powershell
.\.venv\Scripts\python.exe -m experiments.layout07bf.run dev-new S D T M N H R L XL XXL
.\.venv\Scripts\python.exe -m experiments.layout07bf.relay relay-new D T R L XL XXL
.\.venv\Scripts\python.exe -m experiments.layout07bf.court court-new S D T M N H R L XL XXL
.\.venv\Scripts\python.exe -m experiments.layout07bf.cohesion halls-new
.\.venv\Scripts\python.exe -m experiments.layout07bf.cohesion halls-new audit
.\.venv\Scripts\python.exe -m experiments.layout07bf.revision revise-new-S S 1
.\.venv\Scripts\python.exe -m experiments.layout07bf.revision revise-new-T T 1
```

原冻结版中 [holdout.py](../../../z-MediPlanAgent/experiments/layout07bf/holdout.py) 与 [paired.py](../../../z-MediPlanAgent/experiments/layout07bf/paired.py) 的 confirm 严格要求当时的源码。第一轮锁定后以 48 个十六进制字符的随机种子加题号构造 U01–U10，第二轮用另一个种子构造 V01–V08。每道题的组团数、入口数与形状类别事先给定，具体尺寸、退距、锚点、朝向和清单变体后抽。原题通过报告后已公开，再跑这些题只能称重放。开发搜索种子 2029，医护口原型 4147，环院实验 5791。均未调用 GCN 训练或推理。

## 研发入口

| 工作 | 位置 |
|---|---|
| 联合试排、采纳和落图 | [工具入口](../../../z-MediPlanAgent/tools/layout07/__init__.py)、[候选转拓扑与几何](../../../z-MediPlanAgent/tools/layout07/proposal.py) |
| B 服务域、成组与入口 | [服务分配](../../../z-MediPlanAgent/tools/layout_units.py)、[分区](../../../z-MediPlanAgent/tools/layout07/districts.py) |
| B 公共候诊补充实验 | [二次分配与独立复算](../../../z-MediPlanAgent/experiments/layout07bf/cohesion.py)、[同科与共享边界测试](../../../z-MediPlanAgent/tests/test_layout07_cohesion.py) |
| C 骨架、截面和落位 | [空间组合](../../../z-MediPlanAgent/tools/layout07/fabric.py)、[截面](../../../z-MediPlanAgent/tools/layout07/section.py)、[场地求解](../../../z-MediPlanAgent/tools/layout07/fit_site.py) |
| D 权限与反馈 | [门图](../../../z-MediPlanAgent/tools/layout07/network.py)、[设计反馈](../../../z-MediPlanAgent/tools/layout07/feedback.py)、[候选调度](../../../z-MediPlanAgent/tools/layout07/search.py) |
| E 修订与发布 | [原位扩容](../../../z-MediPlanAgent/tools/layout07/revision.py)、[几何入口](../../../z-MediPlanAgent/tools/layout_design.py)、[质量复核](../../../z-MediPlanAgent/tools/layout_quality.py)、[发布](../../../z-MediPlanAgent/tools/layout_tools.py) |
| F 抽样、审计和图册 | [研究脚本目录](../../../z-MediPlanAgent/experiments/layout07bf)、[主流程行为测试](../../../z-MediPlanAgent/tests/test_layout07bf.py)、[分流测试](../../../z-MediPlanAgent/tests/test_layout07_relay.py)、[环院与跨代引擎测试](../../../z-MediPlanAgent/tests/test_layout07_court.py) |
| 智能体委托 | [Lead](../../../z-MediPlanAgent/prompts/lead.md)、[Layout](https://github.com/AndrewHuStudio/thesis-writing/blob/009067bcc495f8995ca60612abfca3ad19f05051/z-MediPlanAgent/prompts/layout.md)、[Topology](../../../z-MediPlanAgent/prompts/topology.md)、[真实项目启动脚本](../../../z-MediPlanAgent/experiments/layout07bf/live.py) |

真实联合验收需可用的项目模型服务。live 模块以新的目录名启动 S、D 或 T，只给项目与用户确认的房间清单。仅当事件记录中可核对四个真实角色、有效产物和 Lead 的独立复测时计入完成。脚本补测、重放、模型返回的距离描述均不替代该证据。
