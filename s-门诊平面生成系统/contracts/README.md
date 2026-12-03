# Rhino 与 Python 的本地协议

`topology` 接受空对象、`{input:{...}}`、普通单区清单、未确认的 `floor_draft` 和已交接的 `packet`。独立设计返回 `space_topology.v1` 图谱并带 `design_version=plan_topology.v1`。结果状态分别表示待补信息、初始假设、待审阅或硬约束阻塞。带 `previous` 可继续补资料、提交反馈或 `select` 候选。使用 `run` 确认时传回当前图谱和对应校验码。完整字段与实例见[协议和算法说明](../docs/拓扑智能体架构与算法.md)及[真实管道回放](../backend/examples/run_topology_case.py)。

插件使用 `python -X utf8 backend/run.py <operation> --pipe`。标准输入是一份 UTF-8 JSON 对象，标准输出每行一个 JSON 对象。模型调用另需 `--allow-api`。Python 的[入口](../backend/run.py)与 C# 的[消息读取器](../rhino/Backend/BackendResponse.cs)共同使用[版本一的回归样例](pipe-v1.json)。

| 消息或操作 | 稳定含义 |
| --- | --- |
| `kind=stage` | `stage` 区分 `coordinator/task/topology/gcn/generation/evaluation`。专业阶段通过 `status` 报告进度。主调度通过 `event` 表示思考、发言、调用、返回、重试或失败。 |
| `kind=text_delta` | `text` 是按顺序拼接的正文片段。主调度的 `speaking` 决定片段属于工作过程还是最终答复。 |
| `kind=result` | 请求的最终业务结果。解析所选操作对应的 `draft`、`handoff`、`report`、`message`、`lines` 或 `room_types`。成功退出码为 0。生成搜索耗尽时返回退出码 2 和 `no_layout_found` 报告。 |
| `kind=error` | `message` 提供失败原因，退出码为 1。已委派任务的失败也可以先表现为 `stage` 回执，由主智能体返回保留部分工作的结果。 |
| 取消 | Rhino 取消当前请求并终止对应的后端进程树。客户端在应用返回值前再次检查取消状态。 |
| `coordinate` | 原生选择建筑轮廓时传 `selection_only=true`，消息可为空。委派回执按同一 `handoff.id` 匹配，往返方向分别是 `mediplan → requirements` 和 `requirements → mediplan`。启用 `decision_cards` 时，`awaiting_decision` 结果附带问题、理由、阻塞动作及选项。客户端随下一轮传 `pending_decision`，明确答复时另传包含同一编号及 `option_id` 或 `text` 的 `decision_answer`。收到同一编号的 `decision_acknowledged` 后清除旧卡片。 |
| `requirements` | 保存的草稿为 `floor_requirements.v1`，`resume` 重新校验。经审核的整层交接为 `floor_topology_input.v1`，`receive` 校验必需字段与校验和。 |
| `topology` | 接收确认的单区 `program`、`program_confirmed=true` 和建筑边界，或确认的整层 `packet`。返回 `topology`，包含 `space_topology.v1`、空间实例、带类型和通行权限的边、验证结果、候选分数和模型标识。修改请求传 `previous` 与 `feedback`，仅接受同一版边界和需求。 |
| `design_research` 委派 | `task/running` 的 `search_phase` 仅供横向显示；`task/completed` 才携带可展开的 `cases` 或 `standards`。最终 `research` 供后续对话沿用，中断时保留已返回的部分。 |
| 边界与生成 | `building_footprint` 为建筑世界 XY 轮廓。`explicit_boundary_roles=true` 时 `site_redline` 才代表明确选定的用地红线。`generate_plan` 仅接受当前单区房间清单已确认、有建筑边界且用户要求生成的请求。 |
| `run` | 请求的 `boundary` 是米制二维闭合折线，首尾相同，`entrance_edge` 从零计数。算法使用沿入口边建立的局部坐标，输出报告带 `units=metres`，布局坐标还原到输入边界所在平面，由 Rhino 按拾取平面及单位映射到文档。 |
| `room_types` | 接收空对象，返回房间类型键与显示名的映射。编辑器使用该映射，走廊单独处理。 |

支持图谱的 Rhino 客户端在协调请求中传 `topology_graphs=true`，通过 `start_topology`、`confirm_topology` 或 `revise_topology` 发起专业阶段。单区出图时，`run` 接收用户确认的 `topology` 与对应 `confirmed_topology` 校验和，重新核对建筑边界、空间清单和直连关系。图上选定的直连需要在平面中实现。整层图谱可审阅与修改，出图入口当前支持采用一条公共走廊的 2–12 间房单区。

单独查到的案例报告随下一轮 `coordinate.case_report` 传入，沿用会话中最近一份有结果的报告。协调端委派 `propose_floor` 新编整层需求，委派 `revise_floor` 补全当前整层草稿。编制请求包含动作、最新用户要求 `message`、最近的用户请求 `previous_user_requests`、现有整层草稿 `current_draft`（新建时为空），并携带可用的边界、任务书与解读、案例和调研、单区参考及已答复的决定。成功时 `coordinator/returned.result` 带 `status=floor_update`、`draft` 和 `changes`。草稿沿用 `floor_requirements.v1`，每项编制依据存为 `composition_basis`，改动清单包含增删改的理由和变更字段。`propose_floor` 在客户端创建草稿文件，`revise_floor` 更新当前文件。委派失败时没有草稿回执，客户端保留已打开的草稿。

整层草稿回执和调研结果可供协调端在同一轮继续核对或回复。单轮至多执行一次清单编制或修改。未完成的后续回复以 `status=partial` 返回已取得的结果。待决卡的 `blocked_action` 支持 `propose_floor` 和 `revise_floor`，提交决定后带着原任务和选项继续。

样例中的 `$file` 指向相对产品目录的 JSON，`$example/` 指向后端演示资料，仅供测试加载。样例列出按顺序必须出现的事件与需核对的字段。旧版实际输出中的扩展字段仍可随消息传递。委派用例固定模型决定，其余操作按真实入口执行。随附的[旧版交接包](examples/topology-v1.json)由 0.5.7 的实现根据测试审批生成，审批与规范文件名仅用于版本兼容验证。

聊天客户端可以同时传入当前 `topology`、`confirmed_topology`、`report` 和 `selected_scheme`。查阅时按所选方案读取实际审查数据，版本确认仍由原生成入口验证。缺少这些可选资料的旧请求继续可读。对建筑师决定的写操作，`returned` 可携带已有字段 `decision_acknowledged`，Rhino 成功接收草稿后即可记录该决定。只读回执及拟稿失败均不写草稿。草稿实际更新后，同一轮可以再次查阅新版本。

[Python 测试](../backend/tests/test_pipe_contract.py)检查生产端的事件顺序与字段，[C# 测试](../rhino/tests/PipeContract/Program.cs)检查读取器交给界面的进度以及它对终态与退出码的处理。

当前客户端完成聊天委派的拓扑或生成任务后，带原任务、实际 `design_result` 和当前产物回到 `coordinate`。该回合允许查阅、测量、补充证据和交付。布局搜索失败时，回执可附本轮的 `attempts`，其中包含实际未满足的要求及涉及的空间。协调端据此解释失败，Rhino 可以保留前一版通过质检的预览。单区可生成状态取决于本版图谱的几何交接能力，整层正式交接仍由首层草稿的确认条件决定。

协调端委派 `start_topology`、`revise_topology` 或 `confirm_topology` 时，可向 Rhino 返回 `topology_task`。该对象的 `sender="coordinator"`、`recipient="topology"`、`action` 标明任务，`request`、`original_request` 和 `focus` 分别保存本轮原话、待决卡的原请求及摘录的修改范围。Rhino 把对象原样传给 `topology`。已有客户端仍可单独使用 `feedback` 或 `message`。拓扑回执可区分待补资料、初始假设、硬约束冲突和待确认拓扑。

已交接清单的变更建议通过 `requirements_feedback` 回到协调端和需求智能体。查阅回执会核对图谱、交接包和当前需求版本。有效回执给出具体变更，已更新清单对应的旧回执返回 `stale`。本地图谱与生成报告均保留 GCN 的采用依据，UI 只展示与当前空间相关的评分摘要。[协作实测与重放](../docs/GCN辅助与智能体协作验证.md)

协作图按实际调用显示交接。协调端的 `handoff.id` 保留原动作标识，新增的 `invocation_id` 区分多次调用；同一次委派及其回执共享该值。生成工作流在已启动的 `gcn`、`generation`、`evaluation` 阶段事件中附加 `handoff` 和 `task_name`，发送方或接收方为实际运行这些节点的 `plan_workflow`。工具进度沿用原事件。旧记录缺少这些可选字段时，界面仅呈现其中已有的交接。
