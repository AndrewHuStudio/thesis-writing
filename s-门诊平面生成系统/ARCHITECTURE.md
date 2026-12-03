# MediPlan 代码架构

按功能定位源码、查看实际调用关系，先读[架构逻辑图](AGENTS.md)。

MediPlan 由一个 Rhino 9 插件和一个按请求启动的 Python 后端组成。插件负责跨轮次保留设计状态，后端负责在一次请求中调度智能体、执行工具和验证设计结果。稳定入口为 Rhino 命令 `OutpatientPlanner` 和 [backend/run.py](backend/run.py)。

## 从哪里开始改

| 开发任务 | 实现位置 | 由谁调用 |
| --- | --- | --- |
| 欢迎背景、输入框、聊天气泡 | [原生面板 UI](rhino/UI/) | 插件面板绑定控件和会话。 |
| 工作时间线、搜索过程、最终答复 | [过程界面](rhino/ChatOutput/Progress/)、[最终答复](rhino/ChatOutput/Reply/) | 面板把进度事件和答复数据交给各自的渲染模块。两处案例展示分别读取本轮检索报告。 |
| 文档会话、发送消息、处理草稿和取消请求 | [DesignSession](rhino/Session/DesignSession.cs)、[聊天命令](rhino/Session/ChatCommands.cs)、[调度回执](rhino/Session/CoordinatorPanel.cs) | 会话保存边界引用、空间清单、当前草稿、已选方案和活动请求。收到结果时核对取消状态及文档身份。 |
| Rhino 原生选界、预览、写入文档 | [RhinoHost](rhino/RhinoHost/)、[宿主几何](rhino/RhinoHost/PlanGeometry.cs) | 宿主把所选曲线转为米制平面坐标，保留文档序号、单位及源对象指纹。 |
| Python 进程与跨语言消息 | [BackendClient](rhino/Backend/BackendClient.cs)、[消息读取](rhino/Backend/BackendResponse.cs)、[协议及样例](contracts/README.md) | 插件启动后端，逐行读取进度、正文、结果和错误。房间类型也通过后端读取。 |
| 修改主智能体何时追问、选工具或委派 | [对话调度](backend/orchestration/coordinator.py) | `coordinate` 根据可用动作和实际回执选择下一步。委派在独立的本轮状态副本上执行，成功后才接收变更。 |
| 修改任务书解读或首层需求处理 | [需求分析智能体](backend/agents/requirements/)、[首层草稿规则](backend/domain/floor_draft.py) | 需求入口组合附件、案例、规范与清单工具。草稿规则校验面积、审批状态及交接包。 |
| 修改生成阶段顺序、确认点或失败去向 | [生成工作流](backend/orchestration/workflow.py) | 工作流将任务清单、确认、拓扑、生成和评估串联。各阶段通过返回值交接，通过回调报告进度。 |
| 修改某个专业阶段 | [拓扑](backend/agents/topology.py)、[生成](backend/agents/generation.py)、[审查](backend/agents/evaluation.py) | 工作流直接调用对应阶段。生成和审查共用[净空计算](backend/domain/geometry.py)及[路线图](backend/domain/routes.py)，审查自行判断是否通过。 |
| 更换工具、模型或资料位置 | [工具](backend/tools/)、[外部服务与模型接入](backend/integrations/)、[本地模型资源位置](backend/integrations/resources.py) | 工具组织可复用操作。模型接入负责请求服务、读取词表及调用研究仓库内的 GCN。 |

[Rhino 面板入口](rhino/OutpatientPanel.cs) 保留原命令和面板标识。Eto 控件事件与会话操作仍由同一面板实例连接，界面开发可沿着绑定找到会话命令。专用的 [会话快照](rhino/Session/LivePanelState.cs) 通过版本号和显式数据字段跨插件加载上下文恢复。旧面板的控件树和历史字段由[兼容读取代码](rhino/Session/LegacyPanelState.cs)处理。

## 两条实际运行路径

- **对话与需求分析。** 用户提交消息或选择边界 → Rhino 会话 → `coordinate` → 主智能体。主智能体可以直接测量、查阅资料，或委派需求分析。专业结果返回后，主智能体决定继续调用还是回复。附件预览、已有草稿恢复等明确操作可直接调用后端入口。
- **空间拓扑与出图。** 发送「进入平面拓扑」即可按当前可用的场地、任务书和案例提出候选，信息不足时图谱卡显示待补条件。可发送「探索平面拓扑」使用未确认的首层草稿。图谱卡支持比较策略、选择候选、查看关系依据和提交修改。确认可承接的单区版本后，`run` 在同一建筑外轮廓落实门关系并执行几何质检。首层正式需求仍经过 `release/receive` 交接。详见[输入与算法](docs/拓扑智能体架构与算法.md)及[实测报告](docs/拓扑场景与联调报告.md)。

恢复草稿后，测量读取已采用的建筑轮廓，查阅读取当前清单、流线、图谱和所选方案的审查结果。面板在收到有效草稿时保存，后续答复中断仍保留成果。待决卡与项目版本关联，独立核对可以继续。聊天发起的拓扑或生成任务完成后，Rhino 把实际回执交回协调端完成本轮，重新生成须有新的授权。不同起点和故障分支的验收见[调度与恢复记录](docs/协调调度与草稿续做验收.md)。

当前文档的 `task_state` 随回执和快照保存。主调度从实际成果计算版本、审批和已失效项，从最新任务与未完成事项确定下一步。大图和大清单支持按空间编号、关系、流线名称和分页查阅。模型可选择探索或提出修改，正式交接及单区生成在执行端另行核对授权和版本。

需求智能体把检索证据和分批解读存入当前会话。明确采用资料时才更新审批关联的设计。重新附上同源任务书可继续当前工作文件。故障与跨文档验收见[第二轮调度与恢复记录](docs/协调调度与草稿续做验收.md)。

## 多个功能同时开发

1. 在表中找到负责模块，先用该模块已有的测试复现所需输入。例如，修改边界测量用[调度测试](backend/tests/test_coordinator.py)，修改布局用[生成与审查测试](backend/tests/test_backend.py)。
2. UI 改版可使用稳定事件绘制卡片。专业智能体通过工作流交接。领域规则只依赖领域内代码与通用库。[依赖测试](backend/tests/test_dependencies.py)会检查反向导入、专业智能体相互导入和模块循环。
3. 修改动作名、事件语义、坐标单位或持久化格式时，同时更新[共同样例](contracts/pipe-v1.json)、Python 生产端和 C# 消费端测试。旧草稿及交接包继续使用原版本验证。
4. 本机重大功能或界面更新验收后，提升插件主版本或次版本并运行 [Build.ps1](rhino/Build.ps1)。正式构建自动登记独立版本目录，并为已打开的面板尝试一次热更新。宿主命令在下次启动采用新版本。补丁可显式用 `-Install` 发布；指定输出目录的开发构建独立于正式安装。详见[发布说明](rhino/README.md)。

## 验证入口

从本产品目录运行。Python 路径使用项目已有 Windows 环境，`dotnet` 使用 .NET 10 SDK。

```powershell
& '../.venv/gcn-win/Scripts/python.exe' -X utf8 -m unittest discover -s backend -v
dotnet run --project rhino/tests/PipeContract
& ./rhino/Build.ps1
```

[会话迁移验证](rhino/tests/SessionSnapshotSmoke.py)在独立的空白 Rhino 进程中运行，读取本机 0.5.7 插件与当前注册插件，核对真实生成的预览、已选方案、输入框和首层草稿。[时间线验证](rhino/tests/WorkTimelineSmoke.py)与[工具回执验证](rhino/tests/ToolReceiptSmoke.py)覆盖原生控件和展开状态。

历史基线（2026-12-01，正式版 0.5.8）验收通过。77 项 Python 测试和 7 组 C# 协议样例通过。对同一组输入，改造前后的普通对话、附件预览、旧草稿恢复、真实 GCN 生成以及未授权选界调度的逐行输出一致。在独立 Rhino 9 进程中验证了注册命令、选界与取消、0.5.7 与 0.5.8 会话恢复，以及生成期间切换文档后丢弃旧结果。
