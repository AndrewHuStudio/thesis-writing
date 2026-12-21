
# Topology 03-A 阶段验收报告

2026-12-08，MediPlan V2 基线为 `ed4da24e`。本阶段接通 Frequency、MLP 和 GCN 的冻结推理，验证了从正式任务书出发的初次拓扑预测，并完成四组受控系统试跑。应用使用 Python 3.12.7 和 LangGraph 1.2.25，冻结推理使用 PyTorch 2.11.0 在 CPU 上执行。

## 工具与版本契约

`predict_topology_access` 在正常设计中默认使用 Frequency。Topology 可选择 MLP、GCN，或直接根据任务书和专业证据开展设计。首次预测从正式任务书提取房间、组团和数量，根据 Topology 提供的词典分类形成五项空间语义，并复用现有实例分配器生成稳定房间实例 ID。未定数量保留待定，缺省分类按冻结编码规则表示未知。已有有效拓扑时，工具同样支持指定版本读入已发布的完整实例。

三种模型独立加载冻结种子 `20261207` 的选定检查点，沿用 0.4.0 版空间词典、74 维编码、05-B.1 先验图、原始候选排序和全局 Top-K。程序核对运行记录、权重、编码与先验图的冻结指纹，运行前后检查任务书、拓扑及适用的项目版本。已确认的禁止直通用于候选筛选。工具输出保持只读，正式关系由 Topology 提交并通过原有发布检查。 [工具契约](../../z-MediPlanAgent/docs/topology.md#多模型直接通行候选) · [独立冻结评估](../../m-MediGraph/experiments/phase09-independent)

## 真实推理与异常验证

- 三个模型分别在只放入该模型权重、运行记录和冻结清单的目录中完成 CPU 推理。回执与受控试跑使用的候选包逐项一致。替换选定检查点后返回 `prediction_failed`，原冻结训练与评估源文件的指纹比对通过。 [最终冻结验证](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/retained-frozen-validation.json)
- 用正常 LangGraph 工具入口在拓扑发布前执行真实默认 Frequency 推理。工具返回 4 条筛选后的候选，正式拓扑此时仍为空。随后按任务书独立发布，输出包含 6 个空间实例，候选端点在正式成果中可定位。这条验收用脚本模型控制调用顺序，推理由真实冻结模型完成。 [正常入口证据](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/normal-entry/normal-entry.json)
- 全量 Python 回归通过 118 项测试和 18 个子测试。新增检查覆盖默认和显式模型选择、未定数量和未知语义、发布前调用、筛选、过期版本及推理期间版本变化。 [自动化回归](../../z-MediPlanAgent/tests/test_topology_prediction.py)

## 四组受控试跑

四组从同一个 SQLite 基线复制，各自只有同一份正式任务书第 1 版，包含 6 个空间实例。三个预测组使用同一语义输入、同一冻结种子和 6 条原始候选预算。无模型组使用相同的预算参数和空候选。筛选规则一致，筛掉的候选不补位。四组使用同一盲化工具描述、相同任务和完成标准、APIYI `gpt-6.1-sol` 和 36 个模型步骤的总预算。语言模型接口未固定随机种子。

盲化工具只向设计角色提供筛选后的实例对，模型标识、分数和原始候选另行归档。各组在首次发布前读取一次候选包，随后均完成正式概念拓扑并保持相同的任务书依赖。 [固定输入与配置](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/protocol.json) · [模型版本、原始候选和筛选结果](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/predictions.json) · [四组独立核对](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/pilot-check.json)

| 组别      | 原始候选 | 保留 | 拦截 | 最终拓扑版本 | 几何交接    |
| --------- | -------: | ---: | ---: | -----------: | ----------- |
| 无模型    |        0 |    0 |    0 |            2 | `blocked` |
| Frequency |        6 |    4 |    2 |            2 | `ready`   |
| MLP       |        6 |    5 |    1 |            2 | `ready`   |
| GCN       |        6 |    4 |    2 |            1 | `blocked` |

各组目录保留最终拓扑、SQLite 检查点和完整本地工具事件。本试跑验证了实验通道与成果可追溯性。几何交接属于额外观察，本轮共同完成标准为概念拓扑。单案例、每组一次运行仅用于系统验收。论文第三章的模型效果仍以独立测试集和多种子结果为依据。 [无模型组](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/no-model) · [Frequency 组](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/Frequency) · [MLP 组](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/MLP) · [GCN 组](../../z-MediPlanAgent/workspace/acceptance/topology03a-20261208/pilot/GCN)

## 复跑与本地发布

在 `z-MediPlanAgent/` 中运行，使用一个新的验收目录。

```powershell
$trial = 'workspace/acceptance/topology03a-replay'
.\.venv\Scripts\python.exe -X utf8 experiments/topology03a.py prepare $trial
foreach ($arm in 'no-model', 'Frequency', 'MLP', 'GCN') {
    .\.venv\Scripts\python.exe -X utf8 experiments/topology03a.py $arm $trial
}
```

修改已应用于本地 V2 源码。冻结权重、数据集和训练算法沿用现有成果。此次保留本地运行证据，未启用线上 LangSmith Trace。Rhino 插件未发布，当前 Rhino 实例未执行宿主验收。 [受控实验脚本](../../z-MediPlanAgent/experiments/topology03a.py)
