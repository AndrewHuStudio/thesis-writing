# 多智能体协同的单层门诊平面生成方法研究

**[MediPlan V2](z-mediplanagent-v2/README.md) 是唯一的应用开发入口。** 从委托和场地出发，Lead 负责委派与验收，Analyst 核对需求并形成任务书，Topology 组织功能关系和流线，Layout 生成几何候选并反馈冲突。LangGraph 编排四个角色，并通过 SQLite 检查点保存任务进度。

| 要做的事 | 从哪里开始 |
| --- | --- |
| 运行四角色界面，调试 PDF、Word 和 DXF 交接 | [V2 前端](z-mediplanagent-v2/frontend/README.md) |
| 检查原始委托，运行、恢复或核对已授权任务 | [V2 后端](z-mediplanagent-v2/README.md) |
| 加工本地专业资料，验证冻结模型，复核旧实验 | [V2 研究工具](z-mediplanagent-v2/research/README.md) |
| 按样本查原图、标注、几何、组团和训练资格 | [平面数据集与校验说明](p-平面标注与数据处理/README.md) |
| 查看空间语义、训练与预测 | [MediGraph](m-MediGraph/README.md) |
| 核对当前进展和设计试验 | [研发记录](z-mediplanagent-v2/docs/开发进度.md) · [验收记录](z-mediplanagent-v2/docs/验收记录.md) |

MediGraph 和 MediPlan V2 保持同级。MediGraph 维护训练数据、模型和推理代码。V2 默认以冻结 MLP 预测同层人员直接通行的候选关系。Topology 根据委托选择或否决候选，Layout 再检查门、路径和场地。候选分数不能作为规范依据。

[前端](z-mediplanagent-v2/frontend/README.md)的四角色演示使用固定样例。真实文件走本机预检，正式执行由已授权的操作端启动。专业资料、知识索引与任务回执保存在本地。历史版本保留在 Git 中。
