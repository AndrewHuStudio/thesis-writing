# 基于领域先验图的门诊空间连通关系预测模型

GCN 根据方案设计阶段可获得的空间语义预测同层空间的直接人员通行关系。06 阶段已冻结 110 张图的来源划分、监督和先验输入，接续开发 Frequency、MLP 和 GCN。 [研究总纲](docs/GCN研究总纲.md) · [研发交接](docs/GCN研发交接.md) · [06 阶段验收](datasets/06阶段验收.md)

| 目录 | 职责 |
| --- | --- |
| [docs/](docs/) | 研究总纲、研发路线和阶段依据 |
| [datasets/](datasets/) | 样本、节点特征、通行监督、领域先验图和冻结划分 |
| [data_processing/](data_processing/) | 数据验证、统一读取、语义编码与先验构图 |
| [models/](models/) · [training/](training/) | 正式模型、训练配置及共享训练流程的开发目录 |
| [evaluation/](evaluation/) · [experiments/](experiments/) | 评价实现、实验配置、结果和历史档案 |
| [inference/](inference/) · [checkpoints/](checkpoints/) | 候选关系推理接口和模型资产记录 |

原始图纸和标注见 [标注试样](../p-平面标注与数据处理/标注试样/)。[历史基线代码](baselines/relation_prediction/) 和 [历史基线复现审计](experiments/GCN-V2/P0/基线复现审计.md) 提供旧研究的追溯入口。

运行 06 的数据检查和统一读取见 [数据处理说明](data_processing/README.md#06-冻结划分与统一读取)。
