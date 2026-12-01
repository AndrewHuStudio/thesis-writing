# Rhino 与 Python 的本地协议

插件使用 `python -X utf8 backend/run.py <operation> --pipe`。标准输入是一份 UTF-8 JSON 对象，标准输出每行一个 JSON 对象。模型调用另需 `--allow-api`。Python 的[入口](../backend/run.py)与 C# 的[消息读取器](../rhino/Backend/BackendResponse.cs)共同使用[版本一的回归样例](pipe-v1.json)。

| 消息或操作 | 稳定含义 |
| --- | --- |
| `kind=stage` | `stage` 区分 `coordinator/task/gcn/generation/evaluation`。专业阶段通过 `status` 报告进度。主调度通过 `event` 表示思考、发言、调用、返回、重试或失败。 |
| `kind=text_delta` | `text` 是按顺序拼接的正文片段。主调度的 `speaking` 决定片段属于工作过程还是最终答复。 |
| `kind=result` | 请求的最终业务结果。解析所选操作对应的 `draft`、`handoff`、`report`、`message`、`lines` 或 `room_types`。成功退出码为 0。生成搜索耗尽时返回退出码 2 和 `no_layout_found` 报告。 |
| `kind=error` | `message` 提供失败原因，退出码为 1。已委派任务的失败也可以先表现为 `stage` 回执，由主智能体返回保留部分工作的结果。 |
| 取消 | Rhino 取消当前请求并终止对应的后端进程树。客户端在应用返回值前再次检查取消状态。 |
| `coordinate` | 原生选择建筑轮廓时传 `selection_only=true`，消息可为空。委派回执按同一 `handoff.id` 匹配，往返方向分别是 `mediplan → requirements` 和 `requirements → mediplan`。 |
| `requirements` | 保存的草稿为 `floor_requirements.v1`，`resume` 重新校验。经审核的整层交接为 `floor_topology_input.v1`，`receive` 校验必需字段与校验和。 |
| `design_research` 委派 | `task/running` 的 `search_phase` 仅供横向显示；`task/completed` 才携带可展开的 `cases` 或 `standards`。最终 `research` 供后续对话沿用，中断时保留已返回的部分。 |
| 边界与生成 | `building_footprint` 为建筑世界 XY 轮廓。`explicit_boundary_roles=true` 时 `site_redline` 才代表明确选定的用地红线。`generate_plan` 仅接受当前单区房间清单已确认、有建筑边界且用户要求生成的请求。 |
| `run` | 请求的 `boundary` 是米制二维闭合折线，首尾相同，`entrance_edge` 从零计数。算法使用沿入口边建立的局部坐标，输出报告带 `units=metres`，布局坐标还原到输入边界所在平面，由 Rhino 按拾取平面及单位映射到文档。 |
| `room_types` | 接收空对象，返回房间类型键与显示名的映射。编辑器使用该映射，走廊单独处理。 |

样例中的 `$file` 指向相对产品目录的 JSON，`$example/` 指向后端演示资料，仅供测试加载。样例列出按顺序必须出现的事件与需核对的字段。旧版实际输出中的扩展字段仍可随消息传递。委派用例固定模型决定，其余操作按真实入口执行。随附的[旧版交接包](examples/topology-v1.json)由 0.5.7 的实现根据测试审批生成，审批与规范文件名仅用于版本兼容验证。

[Python 测试](../backend/tests/test_pipe_contract.py)检查生产端的事件顺序与字段，[C# 测试](../rhino/tests/PipeContract/Program.cs)检查读取器交给界面的进度以及它对终态与退出码的处理。
