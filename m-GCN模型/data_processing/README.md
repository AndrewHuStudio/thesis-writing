# GCN V2 数据处理

从仓库根目录刷新固定样本清单、重放五项语义判读并编码节点特征。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/catalog_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/semantics_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/encode_nodes_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-GCN模型/data_processing' -p 'test_encode_nodes_p1.py' -v
```

入库以单层医疗建筑平面为单位。清单刷新核对原路径、四类文件指纹和原始标注计数。原始楼层条目作为来源记录，清单刷新无需重新识读图签。语义提取读取空间名称、用途、层级、scope、稳定编号及已选 SVG 片区。字段依据中的 `annotation.*` 定位原始值，`svg:Zxx` 定位同图已有片区，`local_context:…` 定位已判读的图面范围，`name_review:n` 定位第 n 条名称映射，`space_review` 定位同图同 S 编号的判读。

编码器校验清单、词典和精简语义的指纹及行数，按固定分块及词项顺序编码。在相同分块中，未知值全零，明确不适用值有自己的列。文件输出到 [datasets/features](../datasets/features/)。可用 `--output` 在独立目录复跑。

```python
import json
from pathlib import Path

import numpy as np

folder = Path("m-GCN模型/datasets/features")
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
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/data_processing/build_access_p1.py'
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-GCN模型/data_processing' -p 'test_*_p1.py' -v
```

按 `sample_id` 读取同图的 `direct_access.jsonl` 和 `supervision_scope.jsonl`，保留 `space_ids` 的 04 阶段行序。`access` 内的无向空间对取值 1。仅枚举每个 `areas[].space_ids` 内的无向空间对，去重后减去 `access`，得取值 0 的集合。重叠范围各自枚举。同图以外、范围外无边和暂悬置的旧边均在有效标签域之外。读取程序可直接使用 `build_access_p1.supervision_pairs(access, areas)`。

`box_px` 使用原图左上为原点的 `[左, 上, 右, 下]` 像素框，可按固定清单中 `files.image.path` 读取源图，再用 `PIL.Image.crop(box_px)` 回查证据。负例的成员以 `space_ids` 为准。口径及局限见 [05-A 阶段验收](../datasets/05-A阶段验收.md)。
