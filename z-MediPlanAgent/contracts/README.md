# 跨语言通信契约

`schemas/` 保存 React、Python 和 C# 共用的契约，`examples/` 保存满足这些契约的通信示例。前端的 `src/contracts/` 保存 TypeScript 类型和必要适配，以本目录和 Core 的实际接口为依据。

接入时先核对 Core 的流式事件、任务暂停与恢复、共享状态和版本化成果，再定义跨语言边界。计划覆盖消息与执行事件、工具回执和智能体交接、用户决策、设计任务书、空间拓扑、建筑平面、审查成果，以及 Rhino 操作请求与回执。

本阶段建立目录。现有成果定义见[系统架构](../docs/architecture.md)及[空间拓扑契约](../docs/topology.md)。
