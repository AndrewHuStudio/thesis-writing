# GCN V2 数据目录

本目录统一管理固定 110 张医疗建筑平面的清单、空间语义、后续节点特征、图结构及来源划分。

| 文件 | 内容 |
| --- | --- |
| [manifest.json](manifest.json) | 已确认的 A/B/C 入库类别、楼层证据、原始文件路径与 SHA-256 |
| [taxonomy.json](taxonomy.json) | 43 项空间用途、6 项层级、14 类功能分区及其他语义词表 |
| [semantic_decisions.json](semantic_decisions.json) | Codex 判读结果、已有片区轮廓取舍、局部组团、名称映射与范围说明 |
| [space_semantics.jsonl](space_semantics.jsonl) | 每行一个空间，以 `sample_id` 与 `space_id` 唯一定位，含原值、规范属性和字段依据 |
| [groups.json](groups.json) | 图内组团类别、名称、定位依据及成员 |
| [semantic_summary.json](semantic_summary.json) | 完整 110 图的原始统计、分类与覆盖率、分图结果和产物指纹 |
| [03阶段验收.md](03阶段验收.md) | 代表性案例、复核结果与主要问题 |

原始资料由 [标注试样](../../p-平面标注与数据处理/标注试样/) 管理。读取方法见 [数据处理说明](../data_processing/README.md)。
