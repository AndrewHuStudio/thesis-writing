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

构建先做 TypeScript 类型检查，再生成 `dist/`。`preview` 用于本地检查构建结果。前端通过仓库中的正式空间词典构建，请从完整仓库检出。前端测试放在 `tests/`，随功能引入所需的测试工具。

首页从 [src/App.tsx](src/App.tsx) 进入。欢迎组件、Canvas 背景及房间线稿位于 `src/features/welcome/`。

首页的「生成门诊平面」「编制设计任务书」「优化设计方案」分别填入各自的示例请求。发送后，三个入口共用同一套决策和完整报告流程。「＋」菜单可选择本机任务书或参考图片，也可添加用地红线、建筑退线和出入口的模拟标记。按 Enter 模拟发送，Shift + Enter 换行。文件只在页面内暂存，消息气泡保留已选文件名与模拟场地标记。

## 作战室演示

构建后执行 `npm run preview -- --host 127.0.0.1 --port 4174 --strictPort`。在[本地预览](http://127.0.0.1:4174/)发送请求，进入统一的门诊作战室演示。Decision Card 发起空间组织、建设规模、场地边界、优先功能和后勤流线五项决策。可从卡片翻页，也可点击 Agent Crew 中等待的智能体定位。批次通过校验后，从圆点左侧点击对勾。演示继续生成一份完整报告，包括案例对照表、分区面积表、正文引用、参考资料和空间拓扑图。

五项演示中，可先把面积填写为 `500`，答完其余事项后统一提交，批次会返回面积校验错误并定位到该项。改为 `3400` 后可重新提交。场地模拟选择器支持取消、未闭合、读取失败和过期。成功重选红线后，已选退线需要重新选取。

```powershell
node --experimental-strip-types --test tests/decision-events.test.mjs
python tests/verify-decision-dock.py 1440
python tests/verify-decision-dock.py 400 --height 430 --shortcut brief
python tests/verify-decision-dock.py 320 --height 620 --reduced --legacy-url --shortcut review
```

浏览器验收使用 Playwright 和本机 Chrome。截图和记录写入 `workspace/acceptance/topology-semantics/`。图谱顶部支持多选功能分区和缩放。把鼠标移到图谱上，可用滚轮围绕指针位置缩放。双击图谱或在图谱聚焦时按 Home 可重置视图。 [空间语义适配验收](topology-acceptance.md)

目录职责与后续模式接入见[前端架构](../docs/frontend-architecture.md)。

## 首层审查对比

在 V2 现有页面使用 [六案生成与复验](http://127.0.0.1:4186/?review=process)。界面与[离线 HTML](../../docs/reviewer/Reviewer.html)使用同一 React 组件和[六案数据](../contracts/examples/review-process.json)。在“复验”中点选问题可同步定位两版几何，在“调整”中查看每次试排及取舍。点击“播放全过程”按原案组团依次展开，再展示审查、修改和复验。回放读取已经核验的结果，不会发起新的推理。

此处路径均使用建筑外门以内的长度。历史案例保留原始全程字段用于核对。更新样例后在前端目录运行 `npm run build` 和 `node scripts/reviewer.mjs`，执行 `python tests/verify-process.py` 检查预览服务和断网文件。

在现有 Vite 地址后加 `?review=compare`，按需载入[五科首层同题数据](../contracts/examples/review.json)。页面默认并排查看初案 01 和改选 07。用图层按钮切换分区和路径热力，点路径名称多选或隐藏。点空间反查问题，点问题查看高亮与局部放大。“全图”恢复当前图层的完整范围。几何和设计指标均来自封存方案的独立复核，实时宿主连接待开发。

```powershell
npm run build
npm run preview -- --host 127.0.0.1 --port 4186 --strictPort
```

打开[本机审查对比](http://127.0.0.1:4186/?review=compare)。在前端目录另一个终端执行下列检查。

```powershell
node --experimental-strip-types --test tests/decision-events.test.mjs tests/review-bridge.test.mjs
python tests/verify-review.py
```
