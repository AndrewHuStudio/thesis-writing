# MediPlan 前端

这是 MediPlan V2 的独立 React + TypeScript + Vite 工程。F01 首页与 F02 对话可在浏览器中独立运行，使用 Node.js 22.12 或更新版本和 npm。

在本目录执行：

```powershell
npm ci
npm run dev
```

打开终端显示的本地地址，默认是 [127.0.0.1:5173](http://127.0.0.1:5173)。Vite 会在修改源码后热更新页面。

```powershell
npm run build
npm run preview
```

构建先做 TypeScript 类型检查，再生成 `dist/`。`preview` 用于本地检查构建结果。前端测试放在 `tests/`，随功能引入所需的测试工具。

首页从 [src/App.tsx](src/App.tsx) 进入。欢迎组件、Canvas 背景及房间线稿位于 `src/features/welcome/`。

首页的「生成门诊平面」「编制设计任务书」「优化设计方案」将可编辑的请求填入输入框。「＋」菜单可选择本机任务书或参考图片，也可添加用地红线、建筑退线和出入口的模拟标记。按 Enter 模拟发送，Shift + Enter 换行。文件只在页面内暂存，消息气泡保留已选文件名与模拟场地标记。

发送后进入 F02 对话。第一轮展示完整门诊设计协作，涵盖五个角色、并行执行、工具失败与模拟重试。第二轮展示 Lead 与 Reviewer 的专项复核。可展开协作摘要、智能体卡片和工具记录，也可在输入框中停止模拟执行。模型、Token 用量和工具结果均为模拟数据。

目录职责与后续模式接入见[前端架构](../docs/frontend-architecture.md)。
