# MediPlan V2

第一阶段提供可独立运行的 Lead、Reviewer 方案审查子图、版本化共享状态与本地 Studio。Reviewer 当前的工具能力是净面积核算与复核。Lead 可以委派审查和复用已保存成果。

## 本地运行

使用 Python 3.12，在本目录执行以下 PowerShell 命令。

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -r requirements-studio.txt
.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -v
```

APIYI 至少需要 `APIYI_API_KEY`。默认服务地址为 `https://api.apiyi.com/v1`，默认模型为 `gpt-6.1-sol`。追踪需要 `LANGSMITH_API_KEY`，非默认区域或工作区可另设 `LANGSMITH_ENDPOINT`、`LANGSMITH_WORKSPACE_ID`。配置优先读取进程环境，其次读取本目录 `.env`，最后补读仓库根目录的旧配置。`--env-file` 可显式指定文件。配置文件和本地数据库均已排除在 Git 外。

```powershell
$mp = '.venv/Scripts/python.exe'
& $mp -X utf8 mediplan.py --db example.sqlite3 seed tests/acceptance-context.json
& $mp -X utf8 mediplan.py --db example.sqlite3 --events --synthetic-trace start '主表请交同事独立复核；若不能用就核验备选，并保存结果和来源。'
& $mp -X utf8 mediplan.py --db example.sqlite3 inspect '<task_id>'
& $mp -X utf8 mediplan.py --db example.sqlite3 resume '<task_id>' --message '沿用已存成果，确认来源版本。'
```

`seed` 只可写入此前缺失的键。`resume` 使用原任务 ID，遇到资料中断时接收 `--message`，遇到连接失败时可直接重试。完成任务也可沿用原 ID 添加后续委托。

`--events` 将实时模型文本和工具回执输出到 stderr。`--trace` 或 `LANGSMITH_TRACING=true` 默认隐藏设计载荷。`--synthetic-trace` 会把输入和输出上传到 LangSmith，仅用于合成资料。正文还会进入本地 SQLite 和必要的模型请求，按项目管理数据库文件和发送内容。

## Studio

```powershell
.venv/Scripts/python.exe -X utf8 studio.py --port 2024
```

打开 [LangGraph Studio](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)。同机的 [本地 API 文档](http://127.0.0.1:2024/docs) 和 [健康检查](http://127.0.0.1:2024/ok) 可用于验证服务。Studio 的输入字段是 `goal`，默认项目状态库为 `.studio.sqlite3`，可用 `MEDIPLAN_STUDIO_DB` 指定。Studio 调试线程由本地 Agent Server 管理，命令行线程用 SQLite Checkpointer 保存。如果需要在 Studio 里演练备选路径，可先对 Studio 的项目状态库运行上面的合成 `seed`。加 `--trace` 开启隐藏输入和输出的 Studio 追踪。

参见 [架构与验收](docs/architecture.md)。
