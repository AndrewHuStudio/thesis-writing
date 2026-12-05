# MediPlan V2 开发约定

- 提示词集中在 `prompts/`，由 `agents/lead.py` 的统一加载入口读取。修改角色行为时先改所属 Markdown，运行协议放在 `runtime.md`。
- Core 与 Agents 使用 LangGraph 的状态、路由、子图、流式事件、Checkpointer 和 `interrupt`。由模型选择下一项动作。注册新角色时明确交付物、允许调用的工具、可读写键和失败回执。业务约束由所属工具执行和核验。
- 有副作用的工具应在重放时保持幂等。写共享产物时校验读取版本，并保留实际来源版本和回执。扩展持久化状态、执行权限或子图时，读 [架构与验收](docs/architecture.md)。
- 使用独立的 `MediPlan-V2` Tracing Project。默认移除云端追踪的设计正文，只在合成数据验收中开放输入和输出。凭据通过本机环境变量或忽略提交的 `.env` 提供。
- 交付时分别报告脚本化模型测试和真实调用证据。修改追踪或运行入口时，至少核对实际 Trace 和 Studio API 能否执行该图。第一阶段工作限定在本目录。
