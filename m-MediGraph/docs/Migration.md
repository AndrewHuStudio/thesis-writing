# MediGraph 目录迁移与验收

2026-12-21，分支 `refactor/medigraph-migration` 将 `m-GCN模型/` 整体改名为 `m-MediGraph/`。保留 `z-MediPlanAgent/`、研究目录层次、数据口径和算法标识。工作树之间只需共享已有 Python 环境，模型、词典与样本均从当前检出读取。

## 版本与职责

Phase 1.6 验收提交为 `a0858bb5`。主分支 `5d54bfb0` 多一份诊断交接文档。独立工作树在其上保存 Phase 1.7 已验收的 28 个文件，形成迁移前回退节点 `1e847048`。代码和提示词与当时的验收清单逐项相符。`441fd9a4` 将目录和必要路径一起迁移。

MediGraph 负责标注数据处理、空间分类、图数据和先验构建、训练、评价及预测。MediPlan V2 负责需求分析、知识检索、策划、拓扑设计、平面生成、审查与协同。模型返回同层直接人员通行的候选关系及排序分数。专业角色结合约束与复测结果决定是否采纳。GCN 仍指 Graph Convolutional Network。Frequency、MLP、GCN 和各自与 Agent 组合的实验组保持原定义。

| 依赖 | 迁移及核查范围 |
| --- | --- |
| 正式运行 | [资源定位](../../z-MediPlanAgent/tools/medigraph.py) 依据项目文件位置解析同一工作树的研究目录。前端直接导入同一份词典。 |
| 训练 | [正式训练](../training/README.md) 沿用现有参数、数据划分和输出策略。旧关系基线的四个脚本只改目录引用。 |
| 推理 | [拓扑工具](../../z-MediPlanAgent/tools/topology_gcn.py) 固定研究根目录启动 [预测程序](../training/predict_access.py)。单次和批量入口均校验原权重。 |
| 研究实验 | 检查 Layout05–18、Phase 09、Reviewer 和三份绘图脚本。更新清单、标注、词典、输出包映射和新实验的源码指纹清单。未重新出图或写入既有结果。 |
| 测试与验收 | 验证当前工作树、词典、权重实体、环境变量优先级和旧版源码校验。Phase 1、1.5、1.6、1.7 的智能体与调度策略沿用回退节点。 |
| 文档 | 更新仓库和两个项目入口、安装、复现、训练及架构指引。 |
| 历史归档 | 冻结运行记录、签名、图册、原始标注、论文及现场证据原样保留。 |

## 研究资产核验

迁移前模块共有 763 个文件，Git 识别 763 个重命名。与迁移前的逐文件 SHA-256 相比，原有 754 个文件完全相同，另外 4 个历史基线脚本只变更路径，5 个 README 更新指引。新增文件为本说明。274 份 `.pt` 文件、全部 23 份 datasets 文件及完整 phase09-independent 目录内容一致。原标注目录 490 个文件逐一核对，110 份样本对应的 440 个来源指纹均符合清单。训练、验证、测试划分仍为 88、10、12。9 个 Git LFS 对象均已展开，逐项核对真实文件 SHA-256。

独立评价的 20261207、20261208、20261209 三组冻结指纹通过校验。推理采用 [20261207](../experiments/phase09-independent/frozen/20261207/freeze.json) 的 CPU 部署模型，种子 20261207，Python 3.12.7、PyTorch 2.11.0+cu128、NumPy 2.5.4。迁移前后均使用 Layout03–04 initial 中原任务书和拓扑的 9 个实例，以及从 Layout17 封存包读取的 Marked 委托经 Layout18 投影产生的 86 个实例。前者走正式工具、完整回执，后者走批量推理。

| 模型 | 权重 SHA-256 前 12 位 | 两案原始候选数 | 得分最大绝对差 | 输入与返回结果合并 SHA-256 前 16 位 |
| --- | --- | --- | --- | --- |
| Frequency | ea96fb7d76dd | 36 + 120 | 0 | 368368ca1abe6555 |
| MLP | 3690bdc56e45 | 36 + 120 | 0 | 5a7d710cb4dae22a |
| GCN | 614d6aed88ed | 36 + 120 | 0 | c2416fb9e47c53f8 |

逐模型对任务书、拓扑、实例、正式工具首页、完整回执、批量输入与结果、冻结清单进行按键排序的 JSON 字节比对。468 条候选的端点、分数、顺序、边界权重及返回结构一致。Phase 09 独立评分入口的各模型前 9 项端点和分数也与正式工具相同。未重训、重划或刷新实验结果。

## 运行与复验

从仓库根目录按 [Windows 环境](../../docs/Windows-GCN-training.md#环境) 和 [V2 运行说明](../../z-MediPlanAgent/README.md#本地运行) 配置两个解释器。先取回 Git LFS 实体。下列命令以 PowerShell 为例，若在独立工作树复用既有虚拟环境，把前两项改为对应的绝对路径。

```powershell
$research = (Resolve-Path .venv/gcn-win/Scripts/python.exe).Path
$agent = (Resolve-Path z-MediPlanAgent/.venv/Scripts/python.exe).Path
$env:MEDIPLAN_PREDICTION_PYTHON = $research
Push-Location m-MediGraph
try {
    & $research -B -X utf8 -m unittest discover -s tests
    & $research -B -X utf8 -m unittest discover -s data_processing
    & $research -B -X utf8 -m training.predict_access --help
} finally { Pop-Location }
Push-Location z-MediPlanAgent
try {
    & $agent -X utf8 mediplan.py --help
    & $agent -X utf8 -m pytest tests -q -ra
} finally { Pop-Location }
```

在研究目录运行 `python -B -X utf8 -m training.predict_access experiments/phase09-independent/frozen/20261207 --model Frequency`，通过标准输入传入含 `taxonomy_version`、`spaces` 的 JSON。另可指定 MLP 或 GCN。V2 通过 `predict_topology_access` 调用。通用变量 `MEDIPLAN_PREDICTION_PYTHON`、`MEDIPLAN_PREDICTION_RUN` 优先于旧变量 `MEDIPLAN_GCN_PYTHON`、`MEDIPLAN_GCN_RUN`，后一个只对 GCN 生效。显式指定的冻结目录优先。工作树未配置解释器时，正式工具先查本地，再查主检出环境。复现冻结的 Layout18 批处理脚本时请显式设置解释器变量。

完整回归还需要本机已归档的 Layout02 验收输入、Phase 1.6 事件及 SQLite 检查点，以及 ezdxf 1.4.5。首次独立检出缺少资料与 CAD 库，出现 5 项失败、82 项跳过。补齐依赖后暴露了旧脚本哈希差异。测试按明确的三处脚本清单反向映射路径改动，仍核对原 117 项源码指纹。未改冻结清单。验收输入和日志位于本地 `z-MediPlanAgent/workspace/acceptance/`，源码管理不包含这些运行资料、知识索引或虚拟环境。

## 最终验证

- MediGraph 37 项研究测试和 20 项数据处理测试通过。训练入口只检查帮助和导入。
- MediPlan V2 全部 95 个测试文件分四组运行，分别通过 249、132、178、128 项，共 687 项及 21 个子测试，无失败或跳过。包含五角色、授权、恢复、预测、Layout18 及审查。
- 正式 CLI 在独立库完成项目载入。Studio 在临时库中通过健康、图及输入输出定义检查，随后正常关闭。Analyst 既有策划工具产出的 55 行房间表经专业接口映射到 70 个空间实例与五项语义，未增授角色权限。
- 从其他工作目录导入 14 个相关实验模块，校验 Layout05 三个来源样本。Reviewer 复测封存案例得到 118 条路径、13 项问题，分区图层读取同一词典。前端 17 项测试、118 个空间实例的跨端契约及生产构建通过，保留大于 500 kB 的分包警告。
- 两个 Phase 1.7 案例的 170 次请求回放结果与验收记录逐轮一致。未调用在线大模型，未启动 Rhino 或发布插件。

## 历史名称与回退

- A 类有效路径已迁移，现行代码不需要旧目录。新版检出无需创建兼容目录、链接或数据副本。
- B 类保留旧 Git 状态、封存实验脚本、旧验收说明、历史计划、论文图件、临时制图记录和原始来源文本。53 图基线资料已于 `b4ab9169` 移出当前树，完整旧环境见 `380a6625`。封存脚本按当时的检出版本复现。Layout18 封存源码中有 4 个文件在迁移前已与现行版本不同，已逐个核实封存包内的原始指纹及现行版本未变。
- C 类保留 GCN 算法、模型标识、文件名及原对照组名称。D 类保留历史环境变量和 [Layout02H-G 校验](../../z-MediPlanAgent/tests/test_layout02hg.py) 中的旧路径字面量。

需要回到迁移前的 Phase 1.7 时，在仓库根目录执行 `git worktree add --detach ../medigraph-before 1e847048`，目标目录须未占用。该方式保留当前工作区和版本历史。若后续把迁移纳入共享分支，按提交逆序撤销文档和代码迁移，保留独立的 Phase 1.7 基线。合并前重新核对在研分支是否已有后续提交，避免二次引入同一份优化。
