# MediPlan GCN V2

本工程研究如何依据门诊空间的领域先验图预测候选连通关系。研究问题、数据分层和阶段验收见 [研究总纲](docs/GCN-V2研究总纲.md) 与 [P0 审计方案](docs/P0数据集与模型审计方案.md)。

| 目录 | 职责 |
| --- | --- |
| [docs/](docs/) | 研究总纲、阶段方案和工程迁移记录 |
| [datasets/](datasets/) | 标准化训练样本、词表、清单和数据划分。现有两套数据是历史版本 |
| [data_processing/](data_processing/) | 数据适配、审计、特征编码与先验图构建。当前保留米制历史数据的导出与校验入口 |
| [models/](models/) | P3 的领域先验图 GCN |
| [baselines/](baselines/relation_prediction/) | 原始全连接关系 GCN、空间对 MLP、关系频率统计模型及复现入口 |
| [training/](training/) | P2–P3 的训练流程、损失和运行配置 |
| [inference/](inference/) | P3/P5 的候选关系图生成与推理接口 |
| [checkpoints/](checkpoints/) | 正式模型权重、模型配置和数据版本引用 |
| [evaluation/](evaluation/) | 评价程序、指标和实验执行代码 |
| [experiments/](experiments/) | 数据审计报告、运行配置、结果、图表及历史运行快照 |
| [tests/](tests/) | 跨模块回归与数据验证。旧模块已有测试随各模块保留 |
| [legacy/](legacy/) | 历史几何布局与复测程序，其中边界布局仍供旧版 MediPlan 调用 |

原始标注在 [标注试样](../p-平面标注与数据处理/标注试样/)。旧版平面生成及设计条件试验归入 [MediPlan 实验档案](../z-MediPlanAgent/experiments/)。[迁移记录](docs/工程迁移与旧代码处置.md) 列明旧入口、新路径和归档依据。

从仓库根目录可运行原始基线测试。环境依赖和训练命令见 [原始基线说明](baselines/relation_prediction/README.md) 与 [Windows 训练记录](../docs/Windows-GCN-training.md)。

```powershell
.venv/gcn-win/Scripts/python.exe -X utf8 -m unittest discover -s 'm-GCN模型/baselines/relation_prediction' -p 'test_*.py' -v
```
