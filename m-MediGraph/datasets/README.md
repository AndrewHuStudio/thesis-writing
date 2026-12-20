# GCN 研究数据

110 张单层医疗建筑平面样本分别独立处理。A/B/C 表示样本粒度。实际建筑楼层留在来源台账，节点输入统一使用五项空间语义。

| 文件 | 内容 |
| --- | --- |
| [manifest.json](manifest.json) | 固定样本池、A/B/C、原始文件路径、来源资料和 SHA-256 |
| [taxonomy.json](taxonomy.json) | 用途、层级、功能确认状态、业务归属及功能分区词典 |
| [semantic_decisions.json](semantic_decisions.json) | 五项语义所需的片区、局部范围与名称判读 |
| [space_semantics.jsonl](space_semantics.jsonl) | 每行一个空间，含五项规范值、原始语义和判读依据 |
| [semantic_summary.json](semantic_summary.json) | 按图和样本类别统计的有效语义覆盖率、原始计数及指纹 |
| [features/node_features.npy](features/node_features.npy) | 10,523 × 74 的二元节点特征矩阵 |
| [features/node_features_index.json](features/node_features_index.json) | 矩阵行定位、列序、分块统计和输入／输出指纹 |
| [04阶段验收.md](04阶段验收.md) | 编码方案、验证结果与研究限制 |
| [access_review/direct_access.jsonl](access_review/direct_access.jsonl) | 逐图稳定节点编号与复核后无向直接通行边 |
| [access_review/supervision_scope.jsonl](access_review/supervision_scope.jsonl) | 逐图有效监督范围、原图定位和空间对计数 |
| [access_review/decisions.json](access_review/decisions.json) | 逐图复核记录、边变更与证据定位 |
| [access_review/summary.json](access_review/summary.json) | 05-A 总量、分组统计及复跑指纹 |
| [05-A阶段验收.md](05-A阶段验收.md) | 直接通行复核结果、数据读法及适用范围 |
| [prior_graph/graphs.jsonl](prior_graph/graphs.jsonl) | 逐图领域先验消息边，端点是图内零基矩阵行号 |
| [prior_graph/freeze.json](prior_graph/freeze.json) | 05-B.1 规则版本、上限以及输入、程序和输出指纹 |
| [prior_graph/structure.json](prior_graph/structure.json) | 先验图与全连接图对照，逐图及 A/B/C 统计 |
| [prior_graph/label_overlap.json](prior_graph/label_overlap.json) | 冻结后与 05-A 标签域的一次覆盖分析 |
| [05-B阶段验收.md](05-B阶段验收.md) | 建图结果、代表性案例和结构限制 |
| [splits.json](splits.json) | 冻结来源组、训练／验证／测试样本 ID、随机种子及输入指纹 |
| [06阶段验收.md](06阶段验收.md) | 来源划分、标签覆盖与数据完整性验收 |
| [03阶段验收.md](03阶段验收.md) | 八项语义版本的历史记录与归档引用 |

正式实验通过统一读取模块按 `sample_id` 加载数据。接口以图内零基行号统一表示节点特征、消息边、正负例和候选空间对，通过 `space_ids` 可查稳定空间编号。原始资料由 [标注试样](../../p-平面标注与数据处理/标注试样/) 管理。 [读取与复现](../data_processing/README.md#06-冻结划分与统一读取)
