# 模型评价

正式评价使用 06 阶段的统一读取模块和冻结划分。Frequency、MLP、GCN 与消融实验共用有效标签域、候选预算和排序约定。验证集用于选型和调参，测试集仅用于最终评价。运行报告、配置、统计表和图表归档于 [experiments/](../experiments/)。 [正式评价口径](../docs/GCN研究总纲.md#三正式对照与评价)

## 历史模型复现

原始关系基线保留其 [指标实现](../baselines/relation_prediction/benchmark_metrics.py) 和逐折运行入口，用于历史运行追溯。

以下检查读取历史 53 图清单及已有权重，核对特征列序和无向边评分。它用于工程复现验收，测试集性能由独立评估报告给出。

```powershell
$baseline = 'm-GCN模型/experiments/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7/weights.pt'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/evaluation/verify_baseline.py' --checkpoint $baseline
```
