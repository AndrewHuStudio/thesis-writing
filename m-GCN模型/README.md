# MediPlan GCN V2

本工程研究如何依据门诊空间的领域先验图预测候选连通关系。研究问题与阶段验收见 [研究总纲](docs/GCN-V2研究总纲.md)。P1 已完成通行监督和领域先验图构建，见 [05-A 阶段验收](datasets/05-A阶段验收.md) 与 [05-B 阶段验收](datasets/05-B阶段验收.md)。

| 目录 | 职责 |
| --- | --- |
| [docs/](docs/) | 研究总纲与阶段方案 |
| [datasets/](datasets/) | P1 样本清单、空间语义、节点特征、通行监督和领域先验图 |
| [data_processing/](data_processing/) | 数据审计、清单和语义处理、节点编码、通行监督重放、先验图构建与分析 |
| [models/](models/) | P3 的领域先验图 GCN |
| [baselines/](baselines/relation_prediction/) | 原始全连接关系 GCN、空间对 MLP、关系频率统计模型及复现入口 |
| [training/](training/) | P2–P3 的训练流程、损失和运行配置 |
| [inference/](inference/) | P3/P5 的候选关系图生成与推理接口 |
| [checkpoints/](checkpoints/) | 正式模型权重、模型配置和数据版本引用 |
| [evaluation/](evaluation/) | 评价程序、指标和实验执行代码 |
| [experiments/](experiments/) | 数据审计报告、运行配置、结果、图表及历史运行快照 |
| [tests/](tests/) | 跨模块回归与数据验证。旧模块已有测试随各模块保留 |

原始图纸和标注在 [标注试样](../p-平面标注与数据处理/标注试样/)。本地已清理的历史训练数据和权重可通过 [历史基线复现说明](experiments/GCN-V2/P0/基线复现审计.md) 从 Git 版本读取。

从仓库根目录可运行原始基线测试。环境依赖和训练命令见 [原始基线说明](baselines/relation_prediction/README.md) 与 [Windows 训练记录](../docs/Windows-GCN-training.md)。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-GCN模型/baselines/relation_prediction' -p 'test_*.py' -v
```
