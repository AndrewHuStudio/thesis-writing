# 09 Topology 四组应用对照

**四组都完成同一合成门诊的正式拓扑修订。** 三种模型提供的 Top-7 候选质量不同，其中 MLP 命中 4 条参考通行，Frequency 和 GCN 各命中 3 条。无模型组也完成了两处新增分隔并保留全部参考通行。本案例观察到候选来源影响审查内容，四组的结构化通行和分隔验收结果相同。 [应用协议](../experiments/09Topology四组应用协议.md) · [四组程序复核](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/verification.json)

## 任务与控制条件

从已归档的合成门诊任务书和拓扑第 1 版出发，保留三间诊室各自直通科内候诊、已有公共通行和入口经走廊及候诊到达诊室的路径。根据同一修订要求明确门斗、公共走廊、挂号室分别禁止直通诊室。四组共用同一初始快照、任务文本、`gpt-6.1-sol`、Lead 和 Topology 的权限及工具、40 步累计模型预算。各组项目副本独立，预算上限都是 7 条直接通行建议。三种训练模型取已部署的正式种子 `20261207`。无模型组调用同一候选入口并收到空表。 [执行协议与共同输入](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/protocol.json)

## 预测模型的贡献

基线拓扑有 7 个实例、21 个无向候选、6 条参考直接通行边。按相同实例顺序打破并列，选出具体名单。将候选按本次任务核定为参考通行、禁止直通和未复核三类。

| 组别 | 原始候选 | 命中参考通行 | 禁止直通 | 未复核 | 分隔程序拦截 | 送交 Topology |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 无模型 | 0 | 0 | 0 | 0 | 0 | 0 |
| Frequency | 7 | 3 | 2 | 2 | 0 | 7 |
| MLP | 7 | 4 | 1 | 2 | 0 | 7 |
| GCN | 7 | 3 | 4 | 0 | 0 | 7 |

自动筛查以第 1 版任务书和拓扑已显式登记的分隔为依据，三组候选均未触发既有分隔。表中的禁止直通依据还包含本轮任务对诊室唯一直接入口及不得串通的要求。这些候选进入专业审查，最终无一转成发布版的 `access`。MLP 在这个案例命中的参考通行最多、带入的禁止直通候选最少。 [带实例 ID、原始 logit 和权重指纹的候选回执](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/model-receipts.json)

## 协同系统的贡献

| 组别 | 实际模型步数 | 显式分隔 | 保留参考通行 | 新增或禁止的直接通行 | 门斗不可达节点 | 正式发布与回读 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 无模型 | 20／40 | 3／3 | 6／6 | 0 | 0 | 第 2 版，通过 |
| Frequency | 18／40 | 3／3 | 6／6 | 0 | 0 | 第 2 版，通过 |
| MLP | 19／40 | 3／3 | 6／6 | 0 | 0 | 第 2 版，通过 |
| GCN | 25／40 | 3／3 | 6／6 | 0 | 0 | 第 2 版，通过 |

实际事件确认 Lead 把任务委派给 Topology。Topology 在发布前各读取一次候选入口，按任务书和概念组织补齐两处分隔。版本化发布保留正式任务书第 1 版、7 个实例与门斗经走廊及候诊到达诊室的路径。两角色在发布后均回读第 2 版关系与连通性。无模型组第一次发布时，`k_no_through` 的硬约束依据未通过校验。调整依据后，第 2 版发布成功。这个回执记录了系统拦截一项依据不足的修改。 [无模型组](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/no-model/result.json) · [Frequency 组](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/Frequency/result.json) · [MLP 组](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/MLP/result.json) · [GCN 组](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/GCN/result.json)

本对照只有一个已有拓扑的合成修订任务，每组实际运行一次。步数用于复查运行过程。各角色的独立贡献、其他任务的设计质量与下游几何结论需要单独的评价证据。独立测试仍以 12 图三种子统计为准。 [09 最终独立评价](<09 最终独立评价报告.md>)

## 运行档案

应用试验通过现有 Runtime、Store 和 Topology 正式工具入口在隔离数据库内执行。实验脚本在该进程内替换候选供应，部署版 GCN 仍由原推理入口为对照生成候选。四组的原始运行事件与终态文件已校验 SHA-256。Topology 专项回归通过 14 项测试和 6 个子用例。 [实验入口](../../z-MediPlanAgent/experiments/phase09_topology.py) · [验收目录](../../z-MediPlanAgent/workspace/acceptance/phase09-topology/)
