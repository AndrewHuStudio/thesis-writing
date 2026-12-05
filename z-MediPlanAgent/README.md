# MediPlan V2

MediPlan V2 通过 Lead 协调智能体推进建筑设计委托。当前可从命令行生成有原文出处的需求草稿、核算房间表净面积，并在项目档案中保存、修订和续办工作。总体设计、四个专业角色的交接及 V1 复用判断见[架构与资产](docs/架构与资产.md)。

## 运行一个项目

在本目录使用 Python 3.12。用环境变量 `APIYI_API_KEY`、`APIYI_MODEL` 配置模型，或显式指定已有的本机配置。命令会将委托、专业任务所需资料和中间成果发送至 APIYI。可用 `MEDIPLAN_MODEL_TIMEOUT` 设置单次调用超时秒数。

```powershell
$env:MEDIPLAN_ENV_FILE = (Resolve-Path ../.env).Path
python -B -m backend.kernel '请整理社区门诊需求草稿并核算房间净面积。' --project demo.sqlite3 --context 输入.json
```

`输入.json` 可提供任务书、房间表和结构化场地描述。例如以下房间表的净面积合计为 37.5 平方米。

```json
{
  "brief": "社区门诊服务老年居民，患者与后勤分别进入。",
  "rooms": [{"name": "诊室", "count": 3, "unit_m2": 12.5}],
  "site": {"arrival": "患者由场地北侧到达。"}
}
```

更新资料后省略目标，系统会续办同一委托，并按当前输入重新核验受影响的成果。要提供问题答复，可在续办命令加 `--answer '本轮答复'`。确认的面积数据应写入 `rooms`。再次明确传入目标会在同一项目开始新委托。省略 `--project` 运行一次性委托。

```powershell
python -B -m backend.kernel --project demo.sqlite3 --context 更正.json
python -B -m backend.kernel --project demo.sqlite3 --inspect
```

更正文件可只提供需要更新的字段。查看输出中的 `status`、`delivered_targets`、`artifact_versions` 和 `history`，分别确认状态、实际交付、输入与成果版本以及行动回执。`--inspect` 离线显示历史档案。调用方可用重复的 `--target` 明确交付类型。完成退出码为 0，需输入、部分完成或受阻为 2，输入、配置或档案错误为 1。

## 目录

| 路径 | 职责 |
| --- | --- |
| [backend/kernel/](backend/kernel/) | `lead.py` 负责模型决策，`execution.py` 执行，`project.py` 和 `store.py` 管理版本与 SQLite 档案。 |
| [agents.py](backend/kernel/agents.py)、[tools.py](backend/kernel/tools.py)、[capabilities.py](backend/kernel/capabilities.py) | 专业提示与草稿验证、确定性工具、当前可调用能力的登记。 |
| [runtime/](runtime/)、[rhino/](rhino/)、[frontend/](frontend/) | Rhino 9 命令 `MediPlanWorkspace`、本机 HTTP 与 WebView 健康面板。 |
| [tests/](tests/) | 程序约束、跨运行恢复、健康协议、发布回滚和合成在线委托。 |
| [docs/](docs/)、[AGENTS.md](AGENTS.md) | 架构、资产复核、阶段实测与开发约定。 |
| [release.py](release.py)、[build.ps1](build.ps1)、本机 `dist/` | 后端发布、宿主构建及历史发布包。 |

## 验证和发布

```powershell
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s tests -p live_cases.py -v
python -B release.py
```

在线测试使用合成委托并需要模型配置。可设置 `MEDIPLAN_CASE_OUTPUT` 保存实际回执。发布器验证健康协议并切换至 `dist/releases/<摘要>/`。在该发布目录用 `python -B -m kernel --help` 或实际委托验收包内入口。用 `python -B release.py --use <历史摘要>` 可回滚。宿主改动时通过 `./build.ps1` 构建，并在对应 Rhino 窗口检查运行结果。
