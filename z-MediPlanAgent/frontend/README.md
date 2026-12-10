# MediPlan 前端

这是 MediPlan V2 的独立 React + TypeScript + Vite 工程。首页、对话和人工决策演示可在浏览器中独立运行，使用 Node.js 22.12 或更新版本和 npm。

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

## F04 人工决策演示

构建后执行 `npm run preview -- --host 127.0.0.1 --port 4174 --strictPort`。从[默认预览](http://127.0.0.1:4174/)发送「生成门诊平面」，或输入「请帮我设计一个医院门诊平面」。演示会在同一张 Decision Card 中发起门诊定位、优先功能和场地边界三项决策。可用左右箭头切换，已选项和自定义草稿会保留。定位点选后需点击「确认选择」。场地边界的红线和退线图框可点击选择或重选，面积在图框内显示。三项均确认后，演示继续交付参考资料、面积表和拓扑图。

单独发送「编制设计任务书」时，演示会请求确认优先功能。发送「优化设计方案」时，演示会请求确认后勤流线。

进入[五项决策 Mock](http://127.0.0.1:4174/?mock=decision)可以连续体验五种人工决策。可以从卡片翻页，也可以点击 Agent Crew 中等待的智能体定位。

面积填写 `500` 会收到范围校验错误，填写 `3400` 可通过。场地模拟选择器支持取消、未闭合、读取失败和过期。成功重选红线后，已选退线需要重新选取。接受全部答复后，模拟任务恢复并根据确认结果输出门诊组织建议。

```powershell
node --experimental-strip-types --test tests/decision-events.test.mjs
python tests/verify-decision-dock.py 1440
python tests/verify-decision-dock.py 400 --height 430
python tests/verify-decision-dock.py 320 --height 620 --reduced
```

浏览器验收使用 Playwright 和本机 Chrome，场地选择、重选与组合截图写入 `workspace/acceptance/f04-site-decision-compact/`。

目录职责与后续模式接入见[前端架构](../docs/frontend-architecture.md)。
