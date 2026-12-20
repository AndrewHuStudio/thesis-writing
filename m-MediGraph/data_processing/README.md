# MediGraph 数据处理

从仓库根目录刷新固定样本清单、重放五项语义判读并编码节点特征。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-MediGraph/data_processing/catalog_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-MediGraph/data_processing/semantics_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-MediGraph/data_processing/encode_nodes_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-MediGraph/data_processing' -p 'test_encode_nodes_p1.py' -v
```

入库以单层医疗建筑平面为单位。清单刷新核对原路径、四类文件指纹和原始标注计数。原始楼层条目作为来源记录，清单刷新无需重新识读图签。语义提取读取空间名称、用途、层级、scope、稳定编号及已选 SVG 片区。字段依据中的 `annotation.*` 定位原始值，`svg:Zxx` 定位同图已有片区，`local_context:…` 定位已判读的图面范围，`name_review:n` 定位第 n 条名称映射，`space_review` 定位同图同 S 编号的判读。

编码器校验清单、词典和精简语义的指纹及行数，按固定分块及词项顺序编码。在相同分块中，未知值全零，明确不适用值有自己的列。文件输出到 [datasets/features](../datasets/features/)。可用 `--output` 在独立目录复跑。

```python
import json
from pathlib import Path

import numpy as np

folder = Path("m-MediGraph/datasets/features")
index = json.loads((folder / "node_features_index.json").read_bytes())
matrix = np.load(folder / index["matrix"], allow_pickle=False)
plan = next(plan for plan in index["plans"] if plan["sample_id"] == "107")
rows = matrix[plan["row_start"]:plan["row_stop"]]
# rows[i] 对应 plan["space_ids"][i]。各列由 index["blocks"] 定位。
```

P0 审计和原 53 图基线复放入口见 [P0 审计方案](../docs/P0数据集与模型审计方案.md)。

## 05-A 直接通行监督

从仓库根目录复跑已保存的 110 图判读。程序校验原始文件指纹、SVG 与 JSON 的开口归属、04 阶段节点行序以及复核变更，再生成两个 JSONL 和统计文件。使用 `--output <目录>` 可独立复跑。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-MediGraph/data_processing/build_access_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-MediGraph/data_processing' -p 'test_*_p1.py' -v
```

按 `sample_id` 读取同图的 `direct_access.jsonl` 和 `supervision_scope.jsonl`，保留 `space_ids` 的 04 阶段行序。`access` 内的无向空间对取值 1。仅枚举每个 `areas[].space_ids` 内的无向空间对，去重后减去 `access`，得取值 0 的集合。重叠范围各自枚举。同图以外、范围外无边和暂悬置的旧边均在有效标签域之外。读取程序可直接使用 `build_access_p1.supervision_pairs(access, areas)`。

`box_px` 使用原图左上为原点的 `[左, 上, 右, 下]` 像素框，可按固定清单中 `files.image.path` 读取源图，再用 `PIL.Image.crop(box_px)` 回查证据。负例的成员以 `space_ids` 为准。口径及局限见 [05-A 阶段验收](../datasets/05-A阶段验收.md)。

## 05-B 领域先验图

从仓库根目录运行构图及回归检查。图由五项规范语义构建，程序还用 04 阶段索引和矩阵逐行核对输入。可加 `--output <目录>` 独立复跑。构图写出 `graphs.jsonl`、`structure.json` 和 `freeze.json`。覆盖分析在冻结后单独运行，默认输出到所选先验目录的 `label_overlap.json`。

```powershell
.venv/gcn-win/Scripts/python.exe -B -X utf8 'm-MediGraph/data_processing/build_prior_p1.py'
.venv/gcn-win/Scripts/python.exe -B -X utf8 'm-MediGraph/data_processing/audit_prior_p1.py'
.venv/gcn-win/Scripts/python.exe -B -X utf8 -m unittest discover -s 'm-MediGraph/data_processing' -p 'test_*_p1.py' -v
python -B -X utf8 'm-MediGraph/data_processing/plot_prior_p1.py'
```

绘图使用含 NumPy 和 Matplotlib 的 Python 环境。单独检查某次复跑时，可为覆盖分析和绘图传 `--prior <目录>`，为绘图传 `--output <文件.png>`。每条图记录的 `space_ids` 和矩阵行区间与 04 一致。`edges` 中 `[i, j, rule]` 记录一条无向边，`i < j`，`space_ids[i]` 对应矩阵全局第 `row_start + i` 行。构造对称邻接时，可为每条无向边写入两项并在归一化时加自环。无边图仍需保留节点和相应矩阵行。规则码只用于审计。 [构图规则](../docs/05-B领域先验构图规则.md) · [05-B 验收](../datasets/05-B阶段验收.md)

## 06 冻结划分与统一读取

在仓库根目录运行以下命令，重放来源核验及划分并逐字节比较冻结文件。需要独立导出时传入 `--output <新文件>`，脚本拒绝覆盖已有的不同内容。

```powershell
.venv/gcn-win/Scripts/python.exe -B -X utf8 'm-MediGraph/data_processing/freeze_research_split.py'
.venv/gcn-win/Scripts/python.exe -B -X utf8 -m unittest discover -s 'm-MediGraph/data_processing' -p 'test_*_p1.py' -v
```

从 `data_processing/` 导入统一入口。调用方可将此目录加入 Python 模块搜索路径。加载时校验冻结资产的指纹、节点对齐及来源分组。

```python
from research_dataset import ResearchDataset

dataset = ResearchDataset()
train = dataset.plans("train")
validation = dataset.plans("val")
plan = train[0]
features = plan.node_features
known_positive = plan.positive_pairs
known_negative = plan.negative_pairs
candidate_pairs = plan.candidate_pairs()
prior_edges = plan.prior_edges
source_group = dataset.source_group(plan.sample_id)
```

各类空间对均为 `i < j`，按 `space_ids[i]` 回查空间 ID。`prior_edges` 额外保存规则码。`candidate_pairs()` 覆盖全图，二元监督只使用 `positive_pairs` 与 `negative_pairs`。特征矩阵为只读 NumPy 数组，训练时需要修改的消融输入应复制。实验运行记录 `dataset.seed` 和 `dataset.split_sha256`，最终评价时显式读取 `dataset.plans("test")`。 [评价口径](../docs/GCN研究总纲.md#三正式对照与评价)
