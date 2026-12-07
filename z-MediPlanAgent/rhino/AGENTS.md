# MediPlan Rhino 宿主开发规范

遵循[项目开发准则](../AGENTS.md)及[仓库规则](../../AGENTS.md)。各目录职责见 [README.md](README.md)。

- 通过一个 WebView2 加载完整的 React 应用，由 Host 管理生命周期。
- 通过 Bridge 接收请求并返回回执，通信语义以[共享契约](../contracts/README.md)为依据。
- C# 实现 Rhino 文档、几何与原生交互。Core 和智能体负责业务协调与专业判断。
- 将 C# 宿主测试放入 `Tests/`，在宿主工程中管理构建与测试产物。
