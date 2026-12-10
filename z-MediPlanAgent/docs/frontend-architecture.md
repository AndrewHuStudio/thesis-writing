# MediPlan 前端架构与工程初始化

## 工程边界

| 路径 | 职责 |
| --- | --- |
| `core/`、`agents/`、`prompts/`、`tools/`、`knowledge/` | Python / LangGraph 协调、专业设计能力及知识 |
| `mediplan.py`、`studio.py`、`langgraph.json` | CLI 与 Studio 入口及配置 |
| `frontend/` | React / TypeScript / Vite 应用 |
| `contracts/` | `schemas/` 管理共享契约，`examples/` 管理有效样例 |
| `rhino/` | C# / RhinoCommon / WebView2 宿主。目录职责见 [README.md](../rhino/README.md) |
| `docs/`、`workspace/` | 开发文档、本地运行数据及日志 |

Python、前端和 C# 测试分别使用 `tests/`、`frontend/tests/` 和 `rhino/Tests/`。依赖和构建配置归各自工程所有。锁文件和正式源码进入 Git，本地依赖、构建产物、测试报告、缓存、数据库、日志和密钥由忽略规则管理。

## React 目录

| `frontend/src/` 下的路径 | 职责 |
| --- | --- |
| `App.tsx`、`main.tsx`、`app/` | 应用入口、React 挂载和应用级布局 |
| `components/`、`hooks/`、`stores/` | 通用组件、可复用交互与共享界面状态 |
| `features/welcome/`、`chat/`、`answer/`、`execution/`、`crew/`、`decision/`、`history/`、`settings/` | 欢迎页、聊天、专业回复、工具活动、Agent Crew、Decision Card、会话历史和设置 |
| `features/artifacts/` | `brief/` 任务书、`site/` 场地、`cases/` 案例、`topology/` 拓扑、`floorplan/` 平面、`review/` 审查 |
| `bridge/`、`contracts/`、`mocks/` | 环境适配、前端通信类型、本地数据和执行事件 |
| `styles/`、`assets/` | 全局样式、设计系统及视觉资源 |

将功能专属组件、样式和逻辑放在同一模块。F01 与 F02 共用 `components/Composer.tsx`。F02 使用 Motion 渲染 Thinking，并在首次输出时加载 Streamdown。Agent Crew 沿用旧版 React 的树状布局、像素动画和 SVG 交接光效。

## 运行模式和职责

F01 首页在浏览器本地实现文件选择与场地标记。F02 发送消息后进入对话，由 `mocks/conversation.ts` 提供本地模拟事件。运行环境之间的通信由后续 Bridge 接入。下表列出规划中的接入路径。

| 模式 | 接入路径 |
| --- | --- |
| Mock | 浏览器 → `useConversation` → 本地模拟事件 |
| Web | 浏览器 → WebBridge → MediPlan 后端 API，传输方式待设计 |
| Rhino | WebView2 → RhinoBridge → C# 宿主 → RhinoCommon，Core 接入路径待联调 |

前端负责信息呈现、交互、用户输入及视图状态。Core 管理任务调度、预算、暂停恢复、共享状态和成果版本，是任务状态及业务成果的权威来源。智能体执行专业分析和设计。Rhino 执行文档和几何操作。共享契约以现有 Core 的事件、状态及成果为依据，前端通信类型随其演进。参见[共享契约](../contracts/README.md)与[系统架构](architecture.md)。

## F02 对话事件

`features/chat/runEvents.ts` 定义前端事件类型，并将事件归入对应轮次。文字增量和新工具调用按到达顺序进入信息流，工具调用按本轮调用 ID 保存，摘要行引用该 ID 并在原位置更新。协作图按所属智能体的调用 ID 挂载工具节点，保留完成、失败、取消的调用。聊天信息流与协作图共用同一份调用记录。展开聊天摘要后按工具单行显示，失败项可以展开错误。完整回执在协作图的工具节点详情中查看。重试使用新调用 ID 并关联原调用。协作树在本轮首次协作事件的位置展示，后续委派和交接更新同一棵树。结束后自动折叠，历史关系可重新查看。

`useConversation` 回放模拟事件，`AgentCrew` 接收本轮节点、交接记录和工具回执渲染入口。工具摘要、回执及协作图共用 `features/execution/tool-registry.ts`。注册表按执行事件的工具标识解析中文名称和图标，未知标识使用原始名称和通用图标。合并摘要使用首个工具的图标，展开后各项显示各自的图标。交接动画的完成回调只维护动画状态。接入 Bridge 时可将 Core 事件映射为前端视图事件，再交给同一归并逻辑。角色、模拟模型、Token 数量和示例证据来自本地场景。

Thinking、协作摘要和工具摘要共用 `components/TextShimmer.tsx`。轮次暂停、等待或结束时停止摘要流光。工具摘要额外要求组内仍有执行中的调用，计时及结果更新沿用当前动画进度。

协作树按当前分支确定逻辑画布宽度。视口变窄时，卡片、SVG 连线和交接光效同步缩放，最低 85%。余下宽度通过图内横向滚动查看，详情浮层保持屏幕坐标与可读尺寸。

## F03 专业回复

专业回复使用 `answer-sources`、`answer-delta`、`answer-topology` 和 `answer-suggestions` 事件，按本轮 `replyId` 合并到现有对话块。来源卡片与预览读取同一份来源集合，正文通过 `{{cite:source-id,another-id}}` 按稳定 ID 引用。Streamdown 继续负责 Markdown 与文字淡入，引用插件处理正文文本节点并保留代码和普通链接。

推荐提示在本轮结束后显示。点击会把完整请求追加到现有输入框并聚焦。复制操作提供已渲染的正文和来源清单。独立案例、规范和任务书回复来自 `mocks/answers.ts`，附件来源只展示本轮收到的文件名及状态。首页快捷入口预填约 3,000 m² 门诊的演示委托，区分平面、任务书与方案复核主题。完整场景由 `mocks/design-study.ts` 提供内容，`mocks/conversation.ts` 回放协作、工具和专业回复事件。规范与案例命中记录沿用各自的来源对象，工具展开详情和最终引用按来源 ID 对应。

拓扑事件携带本轮专业回复的图谱数据。`features/artifacts/topology/` 延用旧版按功能分区布点的 d3-force 布局、曲线连线及节点样式，缩略图和展开视图共用 SVG 渲染。拖动与视口变更是本地交互，空间数据和关系由 Mock 事件提供。

## 初始化验收

运行入口见[前端 README](../frontend/README.md)，实测结果见[系统验收记录](acceptance.md#mediplan-v2-前端工程初始化)。

## F04 人工决策与底部输入区

`ComposerDock` 在首页和对话共用同一个 `Composer`。输入框以相同字体和单行宽度测量草稿渲染高度，按实际换行切换布局。附件预览与展开书写共用原有草稿、附件和光标状态。决策卡在输入框后方展开，通过独立滚动区限制底部区域的高度。

`Turn.decisions` 保存决策请求、当前提交、校验回执与恢复状态。请求通过轮次、决策与任务标识关联，提交和回执额外关联尝试标识。接受回执后在聊天信息流写入一条决策记录，Agent Crew 根据尚未恢复的决策展示等待状态。卡片内编辑中的草稿按决策 ID 保存，普通 Composer 草稿独立。

默认平面演示在同一决策卡发起门诊定位、优先功能和场地边界三项决策。定位需要显式确认，切换卡片时按决策 ID 保留选项和草稿。任务书与方案复核演示分别确认优先功能和后勤流线。收到所需的有效回执后继续专业成果回放，正文会说明本轮确认的条件。`?mock=decision` 提供五项决策的集中演示，审核在部分智能体等待时继续运行。两个场景都在事件声明的等待点检查对应决策是否已恢复，满足后继续交付。

场地 Decision Box 是 `rhino-action` 请求的一种内容。红线、退线及当前选择尝试随当前 `Turn.decisions` 记录保存，切换决策不会丢失选择。模拟选择回执按尝试标识匹配，退线回执还绑定当时的红线标识。成功重选红线后，原退线标记为待重选。两项边界均校验通过后，用户可以显式提交组合场地，再沿用统一的决策回执与恢复事件。
