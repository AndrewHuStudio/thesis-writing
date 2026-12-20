# GCN 研发交接 · 08-B 验收完成

**截至 08-B，门诊直接通行关系预测已完成正式训练、跨来源五折和轻量融合验证。保留 Frequency、MLP 和普通双层 GCN 三个独立专家，训练配置及 N 预算已冻结，本轮门控研发到此结束。** 下一位 Codex 先读本页，再按用户明确指定的开发任务选择下方入口。做论文证据整理时，从 08-A、08-B 和正式独立评价三份报告提取结果。

## 研究对象与现行口径

- 06 阶段冻结 110 张单层医疗建筑平面、10,523 个空间节点、74 维语义特征、21,339 个有效监督对和 27,034 条领域先验边。有效监督含 10,494 个已知正例和 10,845 个已知负例。05-A 的目标是直接人员通行，05-B 的先验边供 GCN 传播。空间 ID 通过 `space_ids[i]` 回溯。 [冻结划分](../datasets/splits.json) · [统一读取](../data_processing/research_dataset.py) · [研究总纲](GCN研究总纲.md)
- 候选是同图全部无向空间对。未知对参与排行和占用名额。BCE、AP、ROC-AUC 和有效域精确率只使用各自定义范围内的已复核标签。正式主预算为每图 `K = min(节点数, 同图候选数)`，评价按并列均摊。 [评价细则](../evaluation/README.md)
- 现行 GCN 为普通双层、64 维隐藏层、绝对差与逐元素乘积的对称解码器。Adam 学习率 0.001、β=(0.9, 0.999)，图内有效对平均 BCE，每图更新一次，最多 30 轮。按验证 N 预算召回择轮，同分取最早轮。Dropout 0.2 经过 08-A 五折复验，保留为实验对照。 [训练入口与复现](../training/README.md)

## 一直在调优什么

主线是提高固定候选预算内的已知通行命中，并同时检查有效域精确率、未知占比、A 类医院整层、跨分区及无先验边正例的召回。早期比较编码和解码，随后把重点转到择轮、训练策略、跨来源稳定性和专家互补性。

| 阶段 | 本阶段改动或诊断 | 留下的决定 |
| --- | --- | --- |
| 07-B、07-C | 比较增强 GCN、原与变体解码器，诊断已复核域排序与全候选排序的落差 | 保留普通双层 GCN 和原解码器，正式训练改用验证预算召回择轮。 [架构选型](<07-B GCN完整增强架构研发与选型验收报告.md>) · [排序诊断](<07-C GCN性能诊断与空间关系预测优化报告.md>) |
| 07-D | 比较预测后排名融合、节点感知筛选及混合筛选 | 保留三个独立模型和每图全局 Top-K。 [07-D 报告](<07-D GCN统计先验融合与候选关系优化报告.md>) |
| 07-E | 补齐 0.5N 至 10N 的六档预算、节点排名、分类曲线与分层；在训练来源内诊断共同先验邻域 | 保留 N 为主预算，暂缓 NCN，建立 98 张开发图、93 个来源的五折清单。 [07-E 报告](<07-E GCN多维评价体系与性能诊断报告.md>) |
| 07-F | 三组配对种子比较学习率、Adam 参数、正则化、图级／空间对级损失、样本规模和困难对权重 | 保留基准训练配置。Dropout 有小幅验证增益，留作五折复验。 [07-F 报告](<07-F GCN训练策略优化报告.md>) |
| 07-G | 按来源交叉拟合 Frequency，训练 Frequency＋MLP、Frequency＋GCN 的固定 logit 偏置残差 | 残差候选未通过门槛。GCN 残差的跨分区召回提高，但有效域精确率明显下降。 [07-G 报告](<07-G GCN统计先验残差学习报告.md>) |
| 08-A | 用内层来源择轮和外层折外预测验证 Frequency、MLP、GCN、Dropout GCN；分析语义异配及互补性 | 整体召回 Frequency 5/5 折领先，同分区 Frequency 与跨分区 MLP 也各领先 5/5 折。Dropout 未达到替代门槛。 [08-A 报告](<08-A 来源分组五折稳健性与差异化预测报告.md>) |
| 08-B | 用十组双折留出临时专家生成内层折外分数，对比固定权重、分区规则和轻量门控，外评复用 08-A 的原预测 | 固定权重全部退回纯 Frequency。分区规则召回为 15.00%，比 Frequency 的 14.30% 高 0.70 个百分点，五折同向但未过门槛。门控召回 14.24%。保留独立专家。 [08-B 报告](<08-B 分区条件专家融合研究报告.md>) |

## 接续开发的模块入口

| 任务 | 先读 | 核对要点 |
| --- | --- | --- |
| 数据、样本或标注问题 | [data_processing/research_dataset.py](../data_processing/research_dataset.py)、[training/data.py](../training/data.py)、[datasets/splits.json](../datasets/splits.json) | 冻结资产 SHA-256、来源互斥、节点顺序、已知正负对与未知域。 |
| 训练、权重或择轮 | [models/relation.py](../models/relation.py)、[training/engine.py](../training/engine.py)、[training/run.py](../training/run.py)、[training/heldout.py](../training/heldout.py) | 正式入口 `training.run fit`，区分训练 BCE 和验证 N 预算召回；独立评价读取冻结运行。 |
| 指标、图表或论文数据 | [evaluation/relation_metrics.py](../evaluation/relation_metrics.py)、[evaluation/multidimensional.py](../evaluation/multidimensional.py)、[evaluation/README.md](../evaluation/README.md) | 核对候选预算、并列规则和标签分母。分开报告验证、独立测试和五折，保留来源数与指标适用范围。 |
| 五折、语义异配与专家互补 | [training/nested_partitions.py](../training/nested_partitions.py)、[training/phase08a.py](../training/phase08a.py)、[evaluation/phase08a.py](../evaluation/phase08a.py)、[evaluation/feature_heterophily.py](../evaluation/feature_heterophily.py) | 内层按来源择轮，在完整外训池以固定轮数重训，再算外评。事后专家选择上界只用于诊断。 |
| 08-B 融合复算 | [training/phase08b_cache.py](../training/phase08b_cache.py)、[evaluation/fusion_cache.py](../evaluation/fusion_cache.py)、[evaluation/fusion_weights.py](../evaluation/fusion_weights.py)、[evaluation/phase08b.py](../evaluation/phase08b.py) | 临时专家的拟合与择轮同时排除目标评估来源和被评分来源。各目标折权重使用其外训池专属缓存，外评复用 08-A 原分数。 |
| Topology 推理或案例 | [training/predict_access.py](../training/predict_access.py)、[V2 工具](../../z-MediPlanAgent/tools/topology_gcn.py)、[Topology 契约](../../z-MediPlanAgent/docs/topology.md) | 已验证冻结 GCN 的候选评分、空间实例 ID、分隔冲突拦截及案例回执。它提供直接通行建议，正式拓扑还需专业判断及发布校验。 |

历史 53 图模型的代码仍服务于早期复现及旧入口。需要追溯时读取 [P0 基线复现审计](../experiments/GCN-V2/P0/基线复现审计.md)，正式结果使用冻结的 110 图数据。

## 复用证据，避免混用口径

- **正式独立评价。** `88/10/12` 划分、单种子 `20261207` 已完成冻结后的独立测试。Frequency、MLP、GCN 的测试 N 预算召回分别为 15.73%、13.23%、8.51%。正式 GCN 权重同时用于既有 Topology 候选工具验收。后续 08-A、08-B 的拟合和选型只使用原训练与验证组成的 98 图开发集，12 张测试图仍封闭。 [正式训练与案例证据](GCN正式训练与独立评价报告.md)
- **08-A 五折。** Frequency、MLP、GCN 的折外 N 预算召回为 14.30%、11.31%、9.69%。不同模型在不同分层有优势。15.00% 是 08-B 分区规则的实际折外召回，16.50% 是 08-A 使用真实标签事后选择名单的同预算诊断上界。 [五折分割与预测](../experiments/phase08a-nested/) · [08-A 汇总](../experiments/phase08a-diagnostics/summary.json)
- **08-B 最终证据。** 十组缓存、70 份临时专家权重通过来源与指纹校验，08-A 原专家及原预测保留。70 项研究测试通过，两次融合评价的运行记录、汇总及融合分数指纹一致。 [08-B 预登记](../experiments/08-B分区条件专家融合预登记.md) · [交叉拟合缓存](../experiments/phase08b-crossfit/) · [08-B 汇总](../experiments/phase08b-fusion/summary.json) · [结果图](figures/gcn-08b-fusion.png)

07-F 至 08-B 的主要档案已纳入 `experiments/`。命令默认读写仓库根目录下的 `.venv/gcn-runs/`，换设备时先检查档案位置，按命令参数指向已核验归档或补齐本机缓存。正式运行及 07-E 原始清单在本机运行目录。08-A/08-B 训练入口要求 07-E 的外折清单指纹，复算时可用 `evaluation.grouped_folds.propose_folds` 对冻结训练与验证重新生成，同步核验原始指纹 `672097f182e3176924ccdeaae5ce3df67f0d0d1756a8d8a595240f7bc03c1578`。 [命令与运行约定](../training/README.md)

## 下一位 Codex 的接续方式

1. 先确定用户要求是论文证据整理、指标复算、数据审计还是实际案例接入，再从对应模块入口读代码和记录。摘要核对先读已归档 JSON，重训须有当前任务依据。
2. 沿用冻结划分、74 维输入与独立模型配置。新实验须先明确数据使用范围、基准、采纳门槛及可复查产物。以来源为划分单位，防止被评分来源或外评来源通过专家拟合或择轮进入融合训练。
3. 论文整理优先写清固定预算下的模型差异、跨来源证据和 08-B 的小幅收益。实际接入优先核对版本及回执，保留硬约束、专业审查和几何验收的独立职责。不同任务均以当前入口和可核验产物验收。
