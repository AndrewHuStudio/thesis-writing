# MediPlan V2

V2 从同级 [MediGraph](../m-MediGraph/README.md) 读取共享空间词典，并通过 `predict_topology_access` 调用本地冻结模型。默认使用 Frequency，可选 MLP 或 GCN。候选分数供专业角色判断。环境配置、独立工作树与验证方法见[迁移说明](../m-MediGraph/docs/Migration.md)。

[第一阶段后端与正式运行方法](../docs/phase1/README.md) · [联合验收图册](../docs/phase1/MediPlan-Phase1.pdf) · [真实委托与失败记录](../docs/phase1/Acceptance.md) · [Rhino 数据交接](../docs/phase1/Rhino-Handoff.md)

[Phase 2.0](../docs/phase2.0/README.md) 采用 4+1 模式。新米制项目默认由 Lead 委派 Analyst 编制任务书、Topology 设计空间组织、Layout 生成平面，交付前校验几何、功能和可达性。用户可另行请求 Reviewer 分析流线或复核指定版本。修改需单独委托，新版本不继承旧版审查结论。见[三份冻结原案与六案比较](../docs/phase2.0/MediPlan-Phase2.0.pdf)。

新米制场地使用独立的 `layout_engine/`，历史项目保留读取和历史研究回放能力。查阅[研究索引](../docs/README.md)、[Phase 1.9 复现说明](../docs/phase1.9/README.md)和[三案平面图册](../docs/phase1.9/MediPlan-Phase1.9.pdf)。

[Layout 06 场地与整体组织](../docs/layout/layout03-07/Layout06场地与整体组织验收.md) · [Layout 05 规模验收](../docs/layout/layout03-07/Layout05规模验证验收.md) · [Layout 后端验收与运行示例](../docs/layout/layout03-07/Layout03-04后端闭环验收.md) · [空间拓扑成果契约](docs/topology.md) · [知识服务和本地索引](knowledge/README.md#knowledge-service)

## 项目结构

| 路径 | 职责 |
| --- | --- |
| `core/`、`agents/`、`prompts/`、`tools/`、`knowledge/` | Python 智能体运行、专业能力及知识 |
| `layout_engine/` | 组团分配、墙柱门洞、路径、局改边界与独立复测 |
| `frontend/` | 独立 React 前端，当前提供本地 Mock 模式入口 |
| `contracts/`、`rhino/` | 跨语言契约和 Rhino 宿主的目录及职责说明 |
| `tests/`、`frontend/tests/`、`rhino/Tests/` | Python、前端和 Rhino 宿主的独立测试目录 |
| `docs/`、`workspace/` | 研发文档及本地运行产物 |
| `mediplan.py`、`studio.py` | Python CLI 与 LangGraph Studio 入口 |

在 `frontend/` 下执行 `npm ci` 和 `npm run dev` 即可在浏览器开发，执行 `npm run build` 生成前端构建产物。前端入口可独立运行。参见[前端启动说明](frontend/README.md)和[前端架构](docs/frontend-architecture.md)。

## 本地运行

使用 Python 3.12，在本目录执行以下 PowerShell 命令。

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -r requirements-studio.txt
.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -v
```

智能体支持配置 OpenAI Chat Completions 接口。在本目录 `.env` 中同时设置以下三项，词易 DeepSeek Flash 的配置示例如下。

```dotenv
AGENT_MODEL=deepseek-v4.1-flash-1017/hs14
BaseURL=https://tokease.cn/v1
API_KEY=填写自己的词易Key
```

`BaseURL` 使用 HTTPS，填基础地址或完整的 `/chat/completions` 地址均可。通过新配置接入 DeepSeek 时，请求关闭思考模式，便于多轮工具调用。三项都未设置时，智能体沿用 `APIYI_*`，默认服务地址为 `https://api.apiyi.com/v1`，默认模型为 `gpt-6.1-sol`，并需要 `APIYI_API_KEY`。知识库的在线检索和图纸识别继续读取各自原有配置。

DeepSeek 官方直连使用 `AGENT_MODEL=deepseek-flash` 和 `BaseURL=https://api.deepseek.com`，凭据使用 DeepSeek 官方账号的 API Key。代理模型标识以代理实际登记值为准。 [DeepSeek 模型清单](https://api-docs.deepseek.com/quick_start/pricing/)

CLI 新任务可用 `--task-tokens` 设置所有角色共享的对话 Token 上限。先从同一模型端点核实服务端会强制执行的单请求最大输入 Token，并填入 `AGENT_MAX_INPUT_TOKENS`。用 `AGENT_MAX_OUTPUT_TOKENS` 设置请求输出上限，缺省为 9,000。限额未配置或剩余额度无法覆盖输入和输出预留时，CLI 会在发送前停止。无用量回执的尝试保留预留。用 `inspect` 查看累计已回传、未结算和剩余额度。`--local-research` 将该次运行的研究工具限制在本机索引和原文，便于独立控制对话用量。

追踪需要 `LANGSMITH_API_KEY`，非默认区域或工作区可另设 `LANGSMITH_ENDPOINT`、`LANGSMITH_WORKSPACE_ID`。配置优先读取进程环境，其次读取本目录 `.env`，最后补读仓库根目录的旧配置。`--env-file` 可显式指定文件。配置文件和本地数据库均已排除在 Git 外。

```powershell
$mp = '.venv/Scripts/python.exe'
& $mp -X utf8 mediplan.py --db workspace/acceptance/example.sqlite3 seed tests/acceptance-context.json
& $mp -X utf8 mediplan.py --db workspace/acceptance/example.sqlite3 --events --synthetic-trace start --task-type area_delivery --task-scope '{\"schedules\":[\"area_schedule\",\"area_alternative\"]}' '主表请交同事独立复核；若不能用就核验备选，并保存结果和来源。'
& $mp -X utf8 mediplan.py --db workspace/acceptance/example.sqlite3 inspect '<task_id>'
& $mp -X utf8 mediplan.py --db workspace/acceptance/example.sqlite3 resume '<task_id>' --task-type read_state --task-scope '{\"keys\":[\"area_memo\",\"area_alternative\"]}' --message '读取已存成果，确认来源版本。'
```

CLI 默认使用 `workspace/state/project.sqlite3`。使用 `--db` 可指定其他数据库，相对路径按当前工作目录解析。

CLI 启动新任务可用 `--task-steps` 设置累计步骤额度，默认 300 步。累计额度耗尽后，用 `resume <task_id> --extend-steps 30` 在原任务授权追加 30 步。CLI 和 Studio 使用相同的角色预算与图保护配置。 [预算和续办](docs/development.md#执行预算与续办)

Token 余量不足时，暂停结果会给出所需预留。用 `resume <task_id> --extend-tokens N` 给原任务追加已授权的额度。用 `inspect` 核对暂停原因、已用额度和未结算预留。

`seed` 只可写入此前缺失的键。调用方用 `--task-type` 和 `--task-scope` 声明完成标准。上面命令的 JSON 转义适用于 Windows PowerShell 5.1。使用 PowerShell 7.3 或更新版本的标准原生命令参数传递时，单引号内的 JSON 双引号直接书写。

| 任务类型 | 范围与完成标准 |
| --- | --- |
| `conversation` | 省略范围。普通对话可以直接结束。 |
| `read_state` | `keys` 为要查询的键。必须有这些键的当前版本读取回执，缺失键可报告版本 0。 |
| `area_review` | `schedules` 为待审查清单。每份清单都要有当前版本的审查结果，可以报告发现问题或资料不全。 |
| `area_delivery` | `schedules` 为允许采用的清单。备忘须在当前任务保存，且与所采用清单的当前版本和净面积一致。 |
| `ground_delivery` | `operation` 为 `design` 或 `revise`，默认设计并交付。`review` 默认关闭，需要联审时可显式开启。局改基于当前楼层，审查可另行委托。 |
| `floor_review` | `floor_revision` 指定现行平面版本，独立审查室内行程和通行问题。 |
| `requirements` | `operation` 为 `analyze`（专业分析）、`program`（分层组团策划）、`draft`（初建）或 `revise`（修订）。分析返回可直接交付的结构化发现，编制和修订交付当前任务书版本。发布任务可选传入 `confirmed_site_m2` 和 `confirmed_rooms` 核对已确认数值。 |

`resume` 使用原任务 ID。资料中断时传入 `--message`，连接失败时可直接重试。未指定任务类型的任务可以等待输入或停止。若它因为需要任务类型而暂停，恢复时可以随消息提供类型和范围。已分类任务恢复时沿用其标准，完成后可以用原 ID 启动新的委托并声明新标准。

任务书沿用相同的 `requirements` 入口。Analyst 创建并按需读取和更新私有草稿，通过校验后发布正式 `design_brief`。简单任务可在创建时一并填入内容。继续未发布任务时，使用原项目库、任务 ID，并在消息中说明继续已有草稿。

新首层设计用 `seed` 在独立项目库载入含 `layout_site` 的米制 `project`。新建 `start` 任务默认使用四角色设计。在 PowerShell 7.3 及以上版本，独立审查可用 `python mediplan.py --db $db start "检查到达和洁污路径" --task-type floor_review --task-scope '{"floor_revision":1}'`，版本号按当前平面填写。局改另用 `--task-type ground_delivery --task-scope '{"operation":"revise","review":false}'`。已有明确清单时同时提供 `rooms` 和 `trips`，仅有科室规模时由 Analyst 补齐。历史 `plan_delivery`、`restore_revision` 等研究操作限相应历史环境。用 `python -m experiments.layout_acceptance ../docs/layout/layout03-04` 可离线复测已归档的三版平面。`python -m experiments.layout05_report` 可离线核对规模试验。分区候诊、场地适应及真实旅程用 `python -m experiments.layout06_report` 复算，详见[当前输入条件与能力清单](../docs/layout/layout06/能力清单.md)。

旧项目的概念拓扑保留原接口。有正式任务书后，可用 `--task-type topology --task-scope '{"operation":"design"}'` 在同一项目库中发起拓扑设计。局部修订用 `revise`。Lead 收到 `spatial_topology` 的版本引用，可以按路径读取概念节点、独立实例、流线、约束和依据。正式任务书变化后，原拓扑保留供历史对照，修订发布后再用于下游。正式任务书的净面积和分组小计可用 `read_design_brief_areas` 按版本查询。

需要共享审查明细时，在委托中说明要发布报告。Reviewer 可以保存完整的 `area_review_report`，Lead 的交接回执会收到摘要及 `artifacts` 中的版本引用。模型可用 `read_artifact` 读取所需部分。例如，`{"key":"area_review_report","revision":1,"path":["reviews",0,"missing_ids"],"limit":10}` 读取首份审查报告的前十条缺项。若返回 `next_offset`，以同一版本和路径继续读取。引用过期时工具返回 `stale_revision` 和当前版本，任务应按原要求重新核对来源。

`--events` 将实时模型文本和工具回执输出到 stderr。`--trace` 或 `LANGSMITH_TRACING=true` 默认隐藏设计载荷。`--synthetic-trace` 会把输入和输出上传到 LangSmith，仅用于合成资料。正文还会进入本地 SQLite 和必要的模型请求，按项目管理数据库文件和发送内容。

### 需求策划 CLI

以下命令沿用 Windows PowerShell 5.1 的 JSON 参数写法。把 `$taskId` 替换为首次运行返回的任务 ID。同一数据库保存任务书版本，同一任务 ID 继续原对话。

```powershell
$mp = '.venv/Scripts/python.exe'
$db = 'workspace/acceptance/requirements-demo.sqlite3'
& $mp -X utf8 mediplan.py --db $db --events --trace start --task-type requirements --task-scope '{\"operation\":\"analyze\"}' '门诊一般有哪些功能分区？我只需要分区分析。'
& $mp -X utf8 mediplan.py --db $db --events --trace start --task-type requirements --task-scope '{\"operation\":\"draft\"}' '为社区医院策划单层门诊。需要20间普通诊室，每间净面积18平方米。'
$taskId = '<task_id>'
& $mp -X utf8 mediplan.py --db $db --events --trace resume $taskId --task-type requirements --task-scope '{\"operation\":\"revise\"}' --message '普通诊室单间净面积改成20平方米，其他要求照旧。'
& $mp -X utf8 mediplan.py --db $db --trace resume $taskId --task-type read_state --task-scope '{\"keys\":[\"design_brief\"]}' --message '现在普通诊室有几间？单间净面积是多少？'
```

外部案例检索使用腾讯云官方 WSA SDK 的 `SearchPro`。沿用根目录或本目录 `.env` 中的 `TENCENTCLOUD_SECRET_ID` 与 `TENCENTCLOUD_SECRET_KEY`，环境变量可以覆盖。只有 Analyst 发起外部案例检索时才读取凭据并调用接口。回执包含原页 URL、可用摘要、正文片段、原图链接和请求 ID。 [SearchPro 接口](https://cloud.tencent.com/document/product/1806/121811) · [Analyst 元宝搜索验收](../docs/analyst/Analyst元宝搜索验收报告.md)

## Studio

```powershell
.venv/Scripts/python.exe -X utf8 studio.py --port 2024
```

打开 [LangGraph Studio](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)。同机的 [本地 API 文档](http://127.0.0.1:2024/docs) 和 [健康检查](http://127.0.0.1:2024/ok) 可用于验证服务。Studio 输入为 `goal`、`task_type` 及适用的 `task_scope`，例如 `{"goal":"审查主清单","task_type":"area_review","task_scope":{"schedules":["area_schedule"]}}`。默认项目状态库为 `workspace/state/studio.sqlite3`，可用 `MEDIPLAN_STUDIO_DB` 指定，相对路径按项目根目录解析。Studio 调试线程由本地 Agent Server 保存到 `workspace/state/.langgraph_api/`，命令行线程用 SQLite Checkpointer 保存。如果需要在 Studio 里演练备选路径，可先对 Studio 的项目状态库运行上面的合成 `seed`。加 `--trace` 开启隐藏输入和输出的 Studio 追踪。

## 旧工作副本迁移

停止 Studio 和相关数据库写入进程，先备份再迁移。将 `.studio.sqlite3` 改名为 `workspace/state/studio.sqlite3`，将 `.langgraph_api/` 整体移入 `workspace/state/`。将 `.acceptance-*.sqlite3` 移入 `workspace/acceptance/` 并去掉文件名的 `.acceptance-` 前缀。保留 SQLite 的伴随文件并使用相同的新文件名前缀。旧启动日志移到 `workspace/logs/`。如有显式数据库路径，在重启前更新配置。迁移后核对 SQLite 完整性、Studio 健康检查和已有线程。

参见 [系统架构](docs/architecture.md)、[专业智能体开发规范](docs/development.md) 和 [历史验收](../docs/acceptance.md)。
