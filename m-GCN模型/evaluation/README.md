# 模型评价

正式评价使用 06 阶段的统一读取模块和冻结划分。Frequency、MLP、GCN 与消融实验共用有效标签域、候选预算和排序约定。验证集用于选型和调参，测试集仅用于最终评价。运行报告、配置、统计表和图表归档于 [experiments/](../experiments/)。 [正式评价口径](../docs/GCN研究总纲.md#三正式对照与评价)

## 07 统一评价

- 对每张图的全部无向空间对排序。给定每节点预算系数 `r`，每图选择 `ceil(r × 节点数)` 个候选，以候选总数为上限。试跑取 `r = 1`。
- 分数并列且横跨预算边界时，按并列集合内均匀选取的期望计算。期望命中数除以已确认正例数得到召回，除以期望选中有效标签数得到精确率。未知对可占用候选预算，单独报告其入选占比。
- 节点覆盖率是期望至少被一条所选边触及的节点比例。跨功能分区召回以两端均有已知且适用的不同分区的正例为分母。BCE 只用有效正负例。
- 整体及 A/B/C 指标分别汇总对应图的分子和分母再计算。零分母输出 `null`。逐图统计同样保留。 [评价实现](relation_metrics.py)

## 07-B 验证选型

三组配对种子分别比较 U 与 D。每图取 0.5、1 和 2 倍节点数的预算并向上取整，主口径为 1 倍预算微平均正例召回。AP 只用有效正负例，按不同分数阈值累加递增召回量与对应精确率的乘积。固定 sigmoid 0.5 的 Precision、Recall 和 F1 作为二元诊断，主比较仍使用预算排序。验证同时报告逐图及来源宏平均、A/B/C、是否含零度或度数至少 15 的端点、是否命中先验和等价组混合标签。 [07-B 预登记](../experiments/07-B选型预登记.md) · [验证诊断实现](selection_metrics.py)

## 07-E 多维评价

复用 07-D 验证预测缓存与 07-C 权重，在六个预算上比较 Frequency、MLP 和 GCN，附节点级排名、二元分类阈值曲线及空间分层。训练集共同邻域诊断按来源留一，开发集五折只生成评估计划。 [评价协议](../experiments/07-E多维评价协议.md) · [性能诊断报告](<../docs/07-E GCN多维评价体系与性能诊断报告.md>)

在 `m-GCN模型/` 下运行，首次生成使用新目录。绘图在装有 NumPy 和 Matplotlib 的 Python 环境执行。

```powershell
$output07e = '../.venv/gcn-runs/phase07e-multidimensional'
& '../.venv/gcn-win/Scripts/python.exe' -B -X utf8 -m evaluation.phase07e --output $output07e
if ($LASTEXITCODE) { throw '07-E evaluation failed' }
python -B -X utf8 -m evaluation.plot_phase07e "$output07e/run.json" 'docs/figures/gcn-07e-validation-curves.png'
```

## 历史模型复现

原始关系基线保留其 [指标实现](../baselines/relation_prediction/benchmark_metrics.py) 和逐折运行入口，用于历史运行追溯。

以下检查读取历史 53 图清单及已有权重，核对特征列序和无向边评分。它用于工程复现验收，测试集性能由独立评估报告给出。

```powershell
$baseline = 'm-GCN模型/experiments/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7/weights.pt'
.venv/gcn-win/Scripts/python.exe -X utf8 'm-GCN模型/evaluation/verify_baseline.py' --checkpoint $baseline
```
