# MediPlan 后端执行效率优化阶段验收

本轮通过离线验收。使用相同的历史请求快照，提前压缩大成果页使累计模型请求字节下降 **10.0%**。按稳定 ID 读取正式成果，在县医院三项要求与单个拓扑实例的重放中分别减少 **88.5%** 和 **95.5%** 的回执字节。已接入共享累计 Token 控制和 DeepSeek V4.1 Flash 接口。两项真实模型复验待授权以及核实词易端点的硬上限，Layout 后端目前可引用本轮离线结果作为回归基线。

## 执行效率

| 改动 | 离线验收 |
| --- | --- |
| 较早压缩旧成果页 | 请求超过 64,000 字节时，先把较早的大页投影为版本、路径、筛选及分页位置。最近两次助手决策的即时回执完整保留。现有进一步压缩仍按原阈值执行，原始消息及可审计回执保存在检查点。 |
| 按稳定 ID 回读 | `read_artifact.item_ids` 复用现有权限、当前性与历史版本检查。按指定版本和列表路径取所需条目，保留原列表位置用于下钻。县医院的三项要求由两页 42,772 字节减至一页 4,899 字节，新增诊室实例由 8,980 字节减至 402 字节。目标行内容逐项一致。 |
| 防止原样重复提交 | 发布回应编号或参数校验被明确标记为需改参时，连续第二次相同提交直接返回原诊断和纠正提示。历史检查点中有 43 对相邻发布拒绝命中新保护。第三次仍原样提交则结束本轮，保留证据和进度。改正参数后仍可沿正常工具入口发布。 |
| 复用已完成的委派 | 连续提交完全相同的新委派时，若上一次已完成且成果引用仍有效，引导 Lead 使用已交付引用，子图只运行一次。发生版本变化、范围调整或明确续办时，沿用现有授权、交接和完成检查。 |

固定本地检查点、工具定义和角色提示，只调整成果页开始投影的时点。1,166 个快照来自联合验收各分支，含续办及分支快照。比较输入为重建后的请求字节。 [历史重放脚本](../../z-MediPlanAgent/experiments/local_efficiency_replay.py) · [重放指标](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/offline-efficiency-verified.json) · [重复提交与委派回归](../../z-MediPlanAgent/tests/test_execution_efficiency.py)

| 角色 | 请求快照 | 字节降低的请求 | 原投影累计字节 | 提前投影累计字节 | 下降 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lead | 181 | 76 | 10,811,832 | 7,337,321 | 32.1% |
| Analyst | 640 | 112 | 61,498,005 | 58,104,467 | 5.5% |
| Topology | 345 | 86 | 33,146,629 | 29,490,236 | 11.0% |
| 合计 | 1,166 | 274 | 105,456,466 | 94,932,024 | 10.0% |

## 累计 Token 与模型接入

CLI 为新任务设置 `--task-tokens` 后，Lead、子图、并行委派和重试共用 SQLite 账本。每次发送前按已核实的输入上限及请求输出上限预留。供应商回传完整一致的用量后按实际结算。无可靠回执的尝试继续保留最坏情况下的预留。数据库重开后可核对已回传用量、预算已用额度和未结算预留。同一次调用身份已经预留时，检查点重放会在发送前停止。预算不足或配置缺少可信上界时，在发送前停止。若供应商违反申报上界，账本记录实际回传并阻止后续调用。离线回归覆盖并行预留竞争、超时重试、跨角色计量、数据库重开和供应商超界。 [Token 账本](../../z-MediPlanAgent/core/token_budget.py) · [传输尝试计量](../../z-MediPlanAgent/core/model_turn.py) · [预算回归](../../z-MediPlanAgent/tests/test_token_budget.py)

DeepSeek 官方端点使用 `deepseek-flash`，对应 V4.1 Flash 1017。词易保留现有 `deepseek-v4.1-flash-1017/hs14`。两者使用非思考模式并保留工具调用与流式用量读取。官方格式用本地 HTTP 替身验证，词易格式用既有 CLI 回归验证。工作区另有本轮开始前留下的词易两次调用冒烟记录，验证模型可完成一次状态读取和回复。该记录没有云端追踪或专业成果复验数据。 [模型和定价](https://api-docs.deepseek.com/quick_start/pricing/) · [Chat Completions 契约](https://api-docs.deepseek.com/api/create-chat-completion/) · [既有词易冒烟记录](../../z-MediPlanAgent/workspace/acceptance/tokease-live-csh1pxh4/result.json)

程序侧降耗以固定快照字节与工具回执对照为依据。模型侧实测将记录提供方、配置模型、输入、缓存命中、输出和墙钟时间，费用按相应提供方账单费率计算。DeepSeek 官方费率与词易账单需各自核对。同一份历史 Token 用量可以做费率估算，程序降耗、模型决策变化和费率变化应各自列数。历史 APIYI 结果只能作为真实流程参照，不能据此把未来词易与 APIYI 的差值单独归因于程序。 [历史用量及指标](MediPlan%20后端执行效率与专业可靠性专项审计报告.md)

## 专业回归与运行状态

县医院历史发布参数再次离线重放。修订后的正式第 4 版保留三项要求的 4、1、2 条引用，实际原文位置逐条可回读。独立复算和 Lead 读取同为 1,567 m²，房间逐项保持。全量 Python 回归通过 **140 项测试及 21 个子测试**，覆盖 Reviewer、并行委派、权限控制、上下文及续办。V2 本机 Studio 的 `/ok` 与 `/assistants/search` 均返回 HTTP 200。机器无运行中的 Rhino，V2 Rhino 宿主仍待接入，未进行 Rhino 正式包发布或窗口验收。离线基线以提交 `d1e13594` 和本轮工作区差异为准。 [专业重放](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/analyst-replay.json) · [Studio 检查](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/studio-smoke.json)

## 待授权的两个真实模型切片

| 切片 | 上限 | 通过依据 |
| --- | ---: | --- |
| 县医院 Analyst→Lead | 140,000 Token | 从隔离数据库的正式第 3 版起步。验证仅执行所需修订，新版保留 7 条适用引用及既有房间，交付总量与分组同版一致。 |
| 既有 34→35 实例成果交付 | 100,000 Token | 使用含历史检查点及已发布成果的 SQLite 副本，在同一项目中新开已分类的只读交付委托。核对第 2 版任务书、623 m²、第 6 版 ready 拓扑和 35 个实例，检查无重复发布。独立记录与原交付回合的上下文差别。 |

两份隔离输入已生成。运行器将启用 LangSmith 的隐私追踪和本地研究工具，并对每个切片只发起一次 CLI 运行。两项合计 **240,000 Token**，包括可能失败的尝试。首段未完成或模型服务拒绝时保留检查点及专业成果，停止试验。本机词易 `/models` 查询返回 HTTP 200，清单未列出配置中的完整代理标识，也未取得其强制输入上限。公开 DeepSeek 文档给出的 1M 总上下文超过两项预算。待用户授权及核实端点限制后，才可启用真实运行。该轮新增付费模型调用 **0 次**，两个真实切片的专业表述、用量、墙钟与费用均待实测。 [端点清单探测](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/provider-models.json) · [两段复验运行器](../../z-MediPlanAgent/experiments/bounded_model_recheck.py) · [已冻结的验收用例](../../z-MediPlanAgent/workspace/acceptance/backend-efficiency-20261210/recheck-inputs-verified/cases.json)
