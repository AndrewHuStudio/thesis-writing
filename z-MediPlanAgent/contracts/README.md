# 跨语言通信契约

`schemas/` 保存 React、Python 和 C# 共用的契约，`examples/` 保存满足这些契约的通信示例。前端的 `src/contracts/` 保存 TypeScript 类型和必要适配，以本目录和 Core 的实际接口为依据。

接入时先核对 Core 的流式事件、任务暂停与恢复、共享状态和版本化成果，再定义跨语言边界。计划覆盖消息与执行事件、工具回执和智能体交接、用户决策、设计任务书、空间拓扑、建筑平面，以及 Rhino 操作请求与回执。

已有成果定义见[系统架构](../docs/architecture.md)及[空间拓扑契约](../docs/topology.md)。

## 首层成果

正式应用使用米制场地、设计任务书、组团组织、候选和选定平面。局部修改另有指定组团与基准版本。当前结构见 [成果定义](../tools/group_design.py)。通过 CLI 的 `handoff` 读取当前 `floor_revision`、`floor` 和 `check`。校验结果只覆盖模型内的几何、功能、面积、门洞和可达性。

[历史流线研究](../../docs/reviewer/Reviewer.pdf)与[离线交互图](../../docs/reviewer/Reviewer.html)按原版本保留。
