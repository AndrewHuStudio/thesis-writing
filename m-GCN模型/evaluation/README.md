# 模型评价

此目录维护评价指标、对照与消融的执行代码。运行报告、日志、统计表和图表保存在 [experiments/](../experiments/)。原始关系基线采用 [原运行的指标实现](../baselines/relation_prediction/benchmark_metrics.py)，并保留其逐折运行入口。

以下检查读取历史 53 图清单及已有权重，核对特征列序和无向边评分。它用于工程复现验收，测试集性能由独立评估报告给出。

```powershell
$baseline = 'm-GCN模型/experiments/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7/weights.pt'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/evaluation/verify_baseline.py' --checkpoint $baseline
```
