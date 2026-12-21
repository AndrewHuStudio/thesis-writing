# MediPlan 研究成果总索引

研究课题《多智能体协同的医院首层平面生成方法研究》。按阶段查看联合实验，按模块追溯算法与失败记录。[研发总览](acceptance.md)保留各版验收口径，[早期记录](archive/acceptance.md)保存历史结论。原始证据包按原版本封存，项目内运行记录位于本机 `z-MediPlanAgent/workspace/acceptance/`，与正式成果分开。

## 多智能体联合实验

| 阶段与技术记录 | 设计图册 | 研究问题与结论 |
|---|---|---|
| [Phase 1.10](phase1.10/README.md) | [中型门诊 B 三张首层图](phase1.10/MediPlan-B.pdf) | 四角色直接交付。三案交通网络两两不同，模型请求减少，医护穿越候诊减少，洁物配送距离增加。 |
| [Phase 2.0](phase2.0/README.md) | [四角色设计与独立审查](phase2.0/MediPlan-Phase2.0.pdf) | 同一 B 案先冻结三份首版，再独立审查。交通网络两两不同，公共及交通占比下降，预约患者折返与洁污共线增加。 |
| [Phase 1.9](phase1.9/README.md) | [独立引擎与门诊三案](phase1.9/MediPlan-Phase1.9.pdf) | 同一 B 案三份真实交付，五类局部图两两不同。入口重排保护其余七组，医护绕行和药品交接仍需改进。 |
| [Phase 1.8](phase1.8/README.md) | [三尺度盲测](phase1.8/MediPlan-Phase1.8.pdf) | 受控补测中 A、B 交付，C 未成图。24 条记录的入口前排均相同，见[组团复核](phase1.8/MediPlan-Group-Design-Review.md)。 |
| [Phase 1.7](../z-MediPlanAgent/docs/development.md#phase-17-离线复验) | 离线回放 | 170 次历史请求中，F 局改和 B 改案的输入字节数分别下降 56.24% 和 53.21%。[原始诊断](phase1.5/Token-Consumption-Diagnosis.md)与线上 Token 分开统计。 |
| [Phase 1.6](phase1.6/README.md) | [稳定性](phase1.6/Stability.pdf) | 冻结版首组 8/8 交付，第二组遇服务错误。 |
| [Phase 1.5](phase1.5/README.md) | [性能](phase1.5/Performance.pdf) | 两轮八题均完成预算内交付，恢复与耗时仍有波动。 |
| [Phase 1](phase1/README.md) | [首层方案](phase1/MediPlan-Phase1.pdf) | 8 个委托完成交付，另有调整、复验和历史重选。见[真实委托](phase1/Acceptance.md)。 |

## 平面生成

| 研究记录 | 图册 | 主要发现 |
|---|---|---|
| [Layout18](layout/layout18/README.md) | [Layout18](layout/layout18/Layout18.pdf) | 引入关系预测后 8 题有 7 题改变几何，患者全程 3 短、4 长、1 不变。 |
| [Layout17](layout/layout17/README.md) | [Layout17](layout/layout17/Layout17.pdf) | 同题五种外形与公共交通网络，交通占比和洁污接触仍高。 |
| [Layout16](layout/layout16/README.md) | [Layout16](layout/layout16/Layout16.pdf) | 分层策划改善十科和十三科往返，部分中小项目行程增加。 |
| [Layout15](layout/layout15/README.md) | [Layout15](layout/layout15/Layout15.pdf) | 六组同题均减小最长直通段，四组患者全程变长。 |
| [Layout14](layout/layout14/README.md) | [Layout14](layout/layout14/Layout14.pdf) | 共享后墙改善错台，医护内廊占用更多面积。 |
| [Layout12](layout/layout12/README.md) | [Circulation](layout/layout12/Circulation.pdf) · [Comparison](layout/layout12/Comparison.pdf) · [Layout12](layout/layout12/Layout12.pdf) · [RealCases](layout/layout12/RealCases.pdf) · [Studies](layout/layout12/Studies.pdf) | 引入真实空间先验后，服务厅能聚合挂号和取药，医护穿候诊仍未解决。 |
| [Layout11](layout/layout11/README.md) | [Layout11](layout/layout11/Layout11.pdf) | 21 份委托最远患者往返均缩短，员工绕行与排房仍有代价。 |
| [Layout10](layout/layout10/README.md) | [Layout10](layout/layout10/Layout10.pdf) | 六例墙体近错位由 60 处降至 6 处，21 份新题仍有 11 份需移门。 |
| [Layout09](layout/layout09/README.md) | [Layout09](layout/layout09/Layout09.pdf) | 10 份首案均消除窄槽，仍有员工穿越候诊问题。 |
| [Layout08](layout/layout08/README.md) | [Layout08](layout/layout08/Layout08.pdf) · [Study](layout/layout08/Study.pdf) | 50 间房的长排房间从 42 间降到 13 间，交通面积增加约 105 ㎡。 |
| [Layout07BF](layout/layout07BF/README.md) | [Layout07BF](layout/layout07BF/Layout07BF.pdf) | 18 块合成场地有 15 块通过工具发布和复测，四角色闭环尚未通过。 |
| [Layout07A](layout/layout07A/README.md) | [Layout07A](layout/layout07A/Layout07A.pdf) | 共享挂号取药缩短含这两站的行程，模型中断后由脚本补完。 |

## 早期设计与组团实验

- [03–07 验收及迁移记录](layout/layout03-07/)整理设计交接、场地与规模实验。[03–04 原始样例](layout/layout03-04/) · [05 规模边界](layout/layout05/能力清单.md) · [06 场地与整体组织](layout/layout06/能力清单.md) · [07 研究底稿](layout/Layout07建筑整体空间生成引擎研究底稿.md)
- [01–02 阶段记录](layout/layout01-02/)保留设计方案、算法取舍、尺度校准、输入审计及盲测失败。[早期文献及专业依据](layout/research/) · [02F 多尺度实验](layout/Layout02F多尺度多形态门诊平面生成与稳定性验证实验报告.md) · [02F 补充图册](layout/layout01-02/02F/)
- [Layout02D](layout/layout01-02/Layout02D.pdf) · [Layout02E](layout/layout01-02/Layout02E.pdf) · [Layout02F](layout/layout01-02/Layout02F.pdf) · [Layout02G](layout/layout01-02/Layout02G.pdf) · [Layout02H-A](layout/layout01-02/Layout02H-A.pdf) · [Layout02H-B](layout/layout01-02/Layout02H-B.pdf) · [Layout02H-C](layout/layout01-02/Layout02H-C.pdf) · [Layout02H-D](layout/layout01-02/Layout02H-D.pdf) · [Layout02H-E](layout/layout01-02/Layout02H-E.pdf) · [Layout02H-F](layout/layout01-02/Layout02H-F.pdf) · [Layout02H-F平面效果图册](layout/layout01-02/Layout02H-F平面效果图册.pdf) · [Layout02H-G平面效果图册](layout/layout01-02/Layout02H-G平面效果图册.pdf) · [Layout02H-H平面效果图册](layout/layout01-02/Layout02H-H平面效果图册.pdf) · [Layout02H-I平面效果图册](layout/layout01-02/Layout02H-I平面效果图册.pdf)

## 角色与基础能力

- **Reviewer**　[历史流线复核](reviewer/Reviewer.pdf) · [定向改案](reviewer/Reviewer-process.pdf) · [交互回放](reviewer/Reviewer.html) · [契约](../z-MediPlanAgent/contracts/README.md)。六案保留 673 条路径任务，医护穿候诊由 24 条降至 0，患者室内平均往返增加。
- **MediGraph**　[模型迁移与复现](../m-MediGraph/docs/Migration.md) · [独立评价](../m-MediGraph/docs/GCN正式训练与独立评价报告.md) · [预测参与平面生成](layout/layout18/prediction.md)。预测为带分数的候选关系，最终通行以实际开口为准。
- **Core 运行、恢复和性能**　[fix-log](core/fix-log.md) · [MediPlan 任务停止与长程执行机制研究报告](core/MediPlan%20任务停止与长程执行机制研究报告.md) · [MediPlan 后端执行效率与专业可靠性专项审计报告](core/MediPlan%20后端执行效率与专业可靠性专项审计报告.md) · [MediPlan 后端执行效率优化阶段验收](core/MediPlan%20后端执行效率优化阶段验收.md) · [MediPlan 长程任务执行机制实施与阶段验收报告](core/MediPlan%20长程任务执行机制实施与阶段验收报告.md) · [MediPlan前序开发交接](core/MediPlan前序开发交接.md)
- **Lead 跨角色交接**　[Lead、Analyst、Topology三智能体联合稳定性验收报告](lead/Lead、Analyst、Topology三智能体联合稳定性验收报告.md)
- **Analyst 需求策划与检索**　[Analyst元宝搜索验收报告](analyst/Analyst元宝搜索验收报告.md) · [Analyst综合能力验收报告](analyst/Analyst综合能力验收报告.md) · [independent-sources](analyst/independent-sources.md)
- **Topology 空间关系和预测**　[Topology01阶段验收报告](topology/Topology01阶段验收报告.md) · [Topology02阶段验收报告](topology/Topology02阶段验收报告.md) · [Topology03A阶段验收报告](topology/Topology03A阶段验收报告.md) · [Topology03B阶段验收报告](topology/Topology03B阶段验收报告.md) · [Topology04专业能力结项验收报告](topology/Topology04专业能力结项验收报告.md)
- **知识库与视觉增强**　[KnowledgeService与Analyst接入验收报告](knowledge/KnowledgeService与Analyst接入验收报告.md) · [RAG统一索引验收报告](knowledge/RAG统一索引验收报告.md) · [VLM图文增强验收报告](knowledge/VLM图文增强验收报告.md) · [VLM模型选型测试报告](knowledge/VLM模型选型测试报告.md)

[应用开发](../z-MediPlanAgent/README.md) · [系统架构](../z-MediPlanAgent/docs/architecture.md) · [空间拓扑契约](../z-MediPlanAgent/docs/topology.md) · [独立图学习工程](../m-MediGraph/README.md)
