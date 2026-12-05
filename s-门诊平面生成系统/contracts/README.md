# Rhino 与 Python 的本地协议

`topology` 接受空对象、`{input:{...}}`、普通单区清单、未确认的 `floor_draft` 和已交接的 `packet`。独立设计返回 `space_topology.v1` 图谱并带 `design_version=plan_topology.v1`。结果状态分别表示待补信息、初始假设、待审阅或硬约束阻塞。带 `previous` 可继续补资料、提交反馈或 `select` 候选。使用 `run` 确认时传回当前图谱和对应校验码。完整字段与实例见[协议和算法说明](../docs/拓扑智能体架构与算法.md)及[真实管道回放](../backend/examples/run_topology_case.py)。

插件使用 `python -X utf8 backend/run.py <operation> --pipe`。标准输入是一份 UTF-8 JSON 对象，标准输出每行一个 JSON 对象。模型调用另需 `--allow-api`。Python 的[入口](../backend/run.py)与 C# 的[消息读取器](../rhino/Backend/BackendResponse.cs)共同使用[版本一的回归样例](pipe-v1.json)。

| 消息或操作 | 稳定含义 |
| --- | --- |
| `kind=stage` | `stage` 区分 `coordinator/task/topology/gcn/generation/evaluation`。专业阶段通过 `status` 报告进度。主调度通过 `event` 表示思考、发言、调用、返回、重试或失败。 |
| `kind=text_delta` | `text` 是按顺序拼接的正文片段。主调度的 `speaking` 决定片段属于工作过程还是最终答复。 |
| `kind=result` | 请求的最终业务结果。解析所选操作对应的 `draft`、`handoff`、`report`、`message`、`lines` 或 `room_types`。成功退出码为 0。生成搜索耗尽时返回退出码 2 和 `no_layout_found` 报告。 |
| `kind=error` | `message` 提供失败原因，退出码为 1。已委派任务的失败也可以先表现为 `stage` 回执，由主智能体返回保留部分工作的结果。 |
| 取消与异常 | Rhino 在 Windows Job Object 中运行本次后端。主动停止、读取失败、进度处理异常或文档失效都会触发回收，包括已退出父进程的后代。客户端保留原始错误，在应用返回值前再次核对当前文档与输入。 |
| `coordinate` | 原生选择建筑轮廓时传 `selection_only=true`，消息可为空。旧记录保留 `handoff.id` 动作名，当前委派回执以 `invocation_id` 匹配，往返方向分别是 `mediplan → requirements` 和 `requirements → mediplan`。启用 `decision_cards` 时，`awaiting_decision` 结果附带问题、理由、阻塞动作及选项。客户端随下一轮传 `pending_decision`，明确答复时另传包含同一编号及 `option_id` 或 `text` 的 `decision_answer`。普通追问返回 completed。已有卡片答复尚未执行时，awaiting_decision 通过 decision_received 引用原卡。宿主待执行动作通过 action 区分。site_design_request 仅携带用户明确委托的待续场地编制请求。客户端核对同一编号及专业成果已应用后清除卡片。 |
| `requirements` | 保存的草稿为 `floor_requirements.v1`，`resume` 重新校验。经审核的整层交接为 `floor_topology_input.v1`，`receive` 校验必需字段与校验和。 |
| `topology` | 接收确认的单区 `program`、`program_confirmed=true` 和建筑边界，或确认的整层 `packet`。返回 `topology`，包含 `space_topology.v1`、空间实例、带类型和通行权限的边、验证结果、候选分数和模型标识。修改请求传 `previous` 与 `feedback`，仅接受同一版边界和需求。 |
| `design_research` 委派 | `task/running` 的 `search_phase` 仅供横向显示；`task/completed` 才携带可展开的 `cases` 或 `standards`。最终 `research` 供后续对话沿用，中断时保留已返回的部分。 |
| 边界与生成 | `building_footprint` 为建筑世界 XY 轮廓。`explicit_boundary_roles=true` 时 `site_redline` 才代表明确选定的用地红线。`generate_plan` 仅接受当前单区房间清单已确认、有建筑边界且用户要求生成的请求。 |
| `run` | 请求的 `boundary` 是米制二维闭合折线，首尾相同，`entrance_edge` 从零计数。算法使用沿入口边建立的局部坐标，输出报告带 `units=metres`，布局坐标还原到输入边界所在平面，由 Rhino 按拾取平面及单位映射到文档。 |
| `room_types` | 接收空对象，返回房间类型键与显示名的映射。编辑器使用该映射，走廊单独处理。 |

支持图谱的 Rhino 客户端在协调请求中传 `topology_graphs=true`，通过 `start_topology`、`confirm_topology` 或 `revise_topology` 发起专业阶段。单区出图时，`run` 接收用户确认的 `topology` 与对应 `confirmed_topology` 校验和，重新核对建筑边界、空间清单和直连关系。图上选定的直连需要在平面中实现。整层图谱可审阅与修改，出图入口当前支持采用一条公共走廊的 2–12 间房单区。

从场地决策中选择「分析场地并拟定需求」时，客户端可传 `site_analysis=true`。在已有场地条件及相应工具权限时，协调端先查阅案例，再编制或修订草稿。省略该字段时沿用普通对话调度。案例工具的 `pending` 仅表示取得待评估网页，已评估案例与资料缺口随最终报告展示。入口点选由客户端在本轮总结显示完毕后接受用户操作。

单独查到的案例报告随下一轮 `coordinate.case_report` 传入，沿用会话中最近一份有结果的报告。协调端委派 `propose_floor` 新编整层需求，委派 `revise_floor` 补全当前整层草稿。编制请求包含动作、最新用户要求 `message`、最近的用户请求 `previous_user_requests`、现有整层草稿 `current_draft`（新建时为空），并携带可用的边界、任务书与解读、案例和调研、单区参考及已答复的决定。成功时 `coordinator/returned.result` 带 `status=floor_update`、`draft` 和 `changes`。草稿沿用 `floor_requirements.v1`，每项编制依据存为 `composition_basis`，改动清单包含增删改的理由和变更字段。`propose_floor` 在客户端创建草稿文件，`revise_floor` 更新当前文件。委派失败时没有草稿回执，客户端保留已打开的草稿。

`requirements.suggest_entries` 返回 `entry_suggestions` 和以米计的 `entry_tolerance_m`。建筑师确认类型并在 Rhino 标记后，`confirm_entries` 携带所选 `entries` 和本轮人工点选的 `entry_points`。每次点选成功后提交已确认的入口与本次新点，坐标采用建筑退线的世界 XY 米制坐标，已有有效的人工确认点可沿用。自定义入口携带稳定编号和名称即可，缺省的服务对象由本地规则补齐。移除最后一个已确认入口时，空 `entries` 搭配 `clear_saved_entries: true`，草稿恢复为入口待确认状态。成功回执在 `draft.site.entries` 返回稳定 ID、名称、坐标和来源。草稿拓扑输入包含可用的已确认入口和 `entries_pending` 状态，整层正式交接要求完整确认。[入口协议样例](pipe-floor-entries-v1.json)

`requirements.site_dialogue` 读取现有草稿，回复 `message` 及 `dialogue`（阶段为 `collect`、`review` 或 `ready`）。继续讨论时原样传回 `dialogue` 并附当前 `text`。用户在总结后明确确认时才返回更新的 `draft`。概念拓扑输入沿用已确认的项目条件、目标面积、入口点和原先的房间及流线清单。

整层草稿回执和调研结果可供协调端在同一轮继续核对或回复。单轮至多执行一次清单编制或修改。未完成的后续回复以 `status=partial` 返回已取得的结果。待决卡的 `blocked_action` 支持 `propose_floor` 和 `revise_floor`，提交决定后带着原任务和选项继续。

样例中的 `$file` 指向相对产品目录的 JSON，`$example/` 指向后端演示资料，仅供测试加载。样例列出按顺序必须出现的事件与需核对的字段。旧版实际输出中的扩展字段仍可随消息传递。委派用例固定模型决定，其余操作按真实入口执行。随附的[旧版交接包](examples/topology-v1.json)由 0.5.7 的实现根据测试审批生成，审批与规范文件名仅用于版本兼容验证。

支持 `decision_dispatch` 的 Rhino 客户端在 `coordinate` 请求中附当前 `session_id`、`document_id`。有待决项时附 `dispatch_decision`。场地操作卡带 `operation` 与 `version`，多项决定带 `items`，每项有独立 `id` 和 `blocked_action`。提交 `dispatch_receipt` 时核对卡片的 `id`、`version`、`session_id` 和 `document_id`。普通选项附 `item_id` 和 `option_id` 或 `text`。场地操作附 `operation` 和 `status`。`adopted` 附已保存边界的 `area_m2`，`choice_required` 表示候选已保存、等待采用决定，`cancelled` 和 `rejected` 附 `reason`，保留当前卡片与原有边界。处理后仍有待决项时返回更新后的 `decision` 及版本。旧版单项答复继续使用 `pending_decision` 和 `decision_answer`。

带 `site_intake: true` 的场地信息卡可在 `dispatch_receipt.site_answers` 中一次提交当前 `items` 的全部答复。数组按题目顺序排列，每项包含 `item_id`，并提供 `option_id` 或 `text`。整组校验通过后，后端确认该卡并继续原请求。旧版 Rhino 的逐项回执仍可使用，已经记录的答复会随剩余题目的整组答复一起交接。

引导式场地回执校验通过后，Lead 读取原委托、已保存几何和本次 `boundary_receipt`，决定本轮是否继续。旧版固定卡可随会话恢复并携带已收到的答复，由 Lead 接续原委托。新编草稿时，后端复核并采用会话中的 `site_entry_selection` 人工点位。

`site_bounds` 的 `site_area_m2` 和 `buildable_area_m2` 使用米制坐标计算，保留原始面积精度。`selected=redline` 或 `selected=setback` 启用新选线的尺寸校验。低于 0.01 m² 的候选边界会返回实测范围和面积。已采用或导入的边界照常可读。`boundary_operation_status` 以 `cancelled` 或 `rejected` 区分取消与拒收，成功采用仍由 `boundary_receipt` 携带实际面积。

场地卡的 `pick` 和 `draw` 选项共用边界校验与回执。案例工具可以在 `stage=task` 时逐条发送 `case_preview`，完成时用 `cases.pages` 保留原页、`cases.options` 返回有效评价、`cases.evaluation_failures` 返回未通过的字段。

Lead 通过 `concept_candidates` 读取各候选的可落位性和原因。概念生成的 `execution_authorization` 含 `action=generate_concept`、`version`（图谱校验码）、`candidate_id` 和 `floor_revision`（草稿的 `release_hash`）。Rhino 将其原样作为 `concept_authorization` 随 `floor`、`topology` 传给 `run`。0.23 的仅图谱授权只允许执行图谱自身可落位的首选。概念报告的 `topology.selected_design`、`verification.routes` 和 `verification.relations` 均对应实际选用的候选。关系状态为已实现、未实现或未核验，规范适用性须独立核验。

首选落位检查失败时，Lead 可在委托范围内用 `revise_topology` 指定可执行的 `candidate_id` 和理由。专业端按 `topology_task.candidate_repair.base_checksum` 核对原版，在新版 `parent_checksum` 与 `repair` 中记录受影响空间、问题来源、责任方及复核结果。需要保留原方案的用户可以停在原图谱。宿主带 `design_result` 回到协调入口，已显示预览时一并报告 `rhino_preview`。

聊天客户端可以同时传入当前 `topology`、`confirmed_topology`、`report` 和 `selected_scheme`。查阅时按所选方案读取实际审查数据，版本确认仍由原生成入口验证。缺少这些可选资料的旧请求继续可读。对建筑师决定的写操作，`returned` 可携带已有字段 `decision_acknowledged`，Rhino 成功接收草稿后即可记录该决定。只读回执及拟稿失败均不写草稿。草稿实际更新后，同一轮可以再次查阅新版本。

核对协议时，检查 Python 发出的事件顺序与字段，以及 C# 如何把进度、终态和退出码交给界面。

当前客户端完成聊天委派的拓扑或生成任务后，带原任务、实际 `design_result` 和当前产物回到 `coordinate`。该回合允许查阅、测量、补充证据和交付。布局搜索失败时，回执可附本轮的 `attempts`，其中包含实际未满足的要求及涉及的空间。协调端据此解释失败，Rhino 可以保留前一版通过质检的预览。单区可生成状态取决于本版图谱的几何交接能力，整层正式交接仍由首层草稿的确认条件决定。

协调端委派 `start_topology`、`revise_topology` 或 `confirm_topology` 时，可向 Rhino 返回 `topology_task`。该对象的 `sender="coordinator"`、`recipient="topology"`、`action` 标明任务，`request`、`original_request` 和 `focus` 分别保存本轮原话、待决卡的原请求及摘录的修改范围。Rhino 把对象原样传给 `topology`。已有客户端仍可单独使用 `feedback` 或 `message`。拓扑回执可区分待补资料、初始假设、硬约束冲突和待确认拓扑。

已交接清单的变更建议通过 `requirements_feedback` 回到协调端和需求智能体。查阅回执会核对图谱、交接包和当前需求版本。有效回执给出具体变更，已更新清单对应的旧回执返回 `stale`。本地图谱与生成报告均保留 GCN 的采用依据，UI 只展示与当前空间相关的评分摘要。[协作实测与重放](../docs/GCN辅助与智能体协作验证.md)

Rhino 对有协作记录的调用向本次子进程传入 `MEDIPLAN_EXECUTION` JSON，包含 `session_id`、`turn_id`、`invocation_id` 和 `parent_task_id`。Python 从标准输入的实际 UTF-8 文本计算 SHA-256，随后在各条消息的 `execution` 中返回这些编号、`input_version` 和从 1 开始的 `sequence`。结果附 `output_version`，有图谱校验值时沿用该值，其他成果取内容指纹。未启用此选项的旧客户端继续使用原有逐行消息。

协作图收到去程 `handoff` 后显示已委派。专业入口接收对应输入后发出 `received`，开始处理后发出 `running`。同一调用的专业进度带 `task_ref`。回程含同一 `invocation_id`、反向收发方、专业输入版本和实际产出的版本。GCN、生成及审查节点使用各自的 LangGraph 输入和输出求指纹。对资料不足或处理失败的回执，界面保留等待或失败状态。Rhino 在应用设计前排除错误调用、版本和重复回执，恢复历史记录时按原事件重建静态状态。

`lead_note` 的 `text` 是交接前面向用户的说明。专业阶段可在真实的 `stage` 事件上附 `analysis_note`，说明该阶段的判断、证据或待核实项。Rhino 按所属智能体将说明展示在展开的过程记录中。

启用执行编号的请求中，去程 `handoff.parent_invocation_id` 指向直接委派者的调用。协调者直接派发时使用本次请求编号，嵌套委派时使用父智能体自己的调用编号。`handoff.parent_task_id` 仍用于校验本次 Python 请求的归属。旧记录缺少直接父编号时，只在父级可唯一辨认时按角色重建。

真实工具开始和结束时可随 `stage` 发送 `crew_tools`，或使用独立的 `kind=crew_tool` 消息携带同一数组。每项包含 `id`、`owner_id`、`worker`、`name`、`state`，有执行依据或返回摘要时附 `summary`。`running` 展开本次调用，`done`、`failed`、`waiting` 收回本次卡片并保留回执。并发调用各用独立编号。交接结束或整个请求停止时，仍未收到终态的卡片按中断状态收回。旧客户端仍可读取同一批业务进度和结果。

决定卡答复可由 `decision_received` 确认收到。对应专业修改已应用，或核验结果表明原值已满足决定时，才返回 `decision_acknowledged`。协议样例同时保留旧版读取场景。

首层需求修改若确实缺少用户给出的值，可返回 `awaiting_decision` 和带 `clarification: true` 的新 `decision`。此卡的 `options` 为空，使用 `decision_answer.text` 提交补充，`blocked_action` 仍指向原首层需求动作。若本轮已提交另一张卡的答复，`decision_received` 引用原卡，新卡的 `request` 保留已明确的选择供续做使用。草稿校验失败时保留已保存的草稿，客户端可沿用原卡和原答复重试。


`coordinate.task_state` 随同文档会话保存。当前及失效版本、已完成的专业回执、建筑师的决定、阻塞和剩余工作供下一轮调度读取。正式交接和按图生成另带 `execution_authorization`，其中 `action` 和 `version` 必须与正在应用的动作、当前草稿或图谱一致。聊天查询可用 `inspect` 的 `section`、`ids`、`offset` 读取具体空间、流线或关系。

同源附件作参考时返回 `status=reference`。重新解读保留活动草稿，替换项目单独授权。任务书批次通过核验后，事件中的 `analysis_checkpoint` 提供带文件摘要、版本及引用的累计结果，下一次随 `analysis` 传回。案例及规范查询返回独立报告，采用时随 `select_cases` 或 `confirm_standards` 交给草稿入口再次校验。


`task_state.deliverable` 记录本轮委托的成果类型。`outcome=delivered` 表示该项成果已核验，`answered` 表示咨询已答复，`limited` 表示现有候选均无法落位。`waiting` 等待专业端，`awaiting_decision` 等待建筑师补充。回复的 `status=partial` 可伴随 `capability_limits`，并保留上次有效成果。新旧版本核对、单区出图和协同回执可通过[协调回放](../backend/examples/replay_coordination.py)、[几何与 GCN 回放](../backend/examples/replay_delivery.py)和[逐行消息回放](../backend/examples/replay_protocol.py)复核。
