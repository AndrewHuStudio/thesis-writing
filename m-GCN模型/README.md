# 基于领域先验图的门诊空间连通关系预测模型

GCN 根据方案设计阶段可获得的空间语义预测同层空间的直接人员通行关系。06 阶段冻结了 110 张图的来源划分、监督和先验输入，07 阶段完成 Frequency、MLP 和 GCN 的统一训练、验证和小规模试跑。 [研究总纲](docs/GCN研究总纲.md) · [研发交接](docs/GCN研发交接.md) · [07 阶段验收](datasets/07阶段验收.md)

| 目录 | 职责 |
| --- | --- |
| [docs/](docs/) | 研究总纲、研发路线和阶段依据 |
| [datasets/](datasets/) | 样本、节点特征、通行监督、领域先验图和冻结划分 |
| [data_processing/](data_processing/) | 数据验证、统一读取、语义编码与先验构图 |
| [models/](models/) · [training/](training/) | 三个正式研究模型、共享训练入口和检查点机制 |
| [evaluation/](evaluation/) · [experiments/](experiments/) | 评价实现、实验配置、结果和历史档案 |
| [inference/](inference/) · [checkpoints/](checkpoints/) | 候选关系推理接口和模型资产记录 |

原始图纸和标注见 [标注试样](../p-平面标注与数据处理/标注试样/)。[历史基线代码](baselines/relation_prediction/) 和 [历史基线复现审计](experiments/GCN-V2/P0/基线复现审计.md) 提供旧研究的追溯入口。

运行入口见 [训练说明](training/README.md)。冻结数据的复现见 [06 阶段验收](datasets/06阶段验收.md)。正式训练前的配置建议见 [07-D 融合与候选筛选](<docs/07-D GCN统计先验融合与候选关系优化报告.md>)。 [07-B 架构选型](<docs/07-B GCN完整增强架构研发与选型验收报告.md>) · [07-C 性能诊断](<docs/07-C GCN性能诊断与空间关系预测优化报告.md>)
