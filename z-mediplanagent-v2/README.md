# MediPlan Agent V2

从原始委托与场地开始。Lead、Analyst、Topology、Layout 在同一张 LangGraph 图中分工、退修和复核。当前入口是命令行。浏览器保留本地预检和独立演示，Rhino 尚未接入新图。已有历史任务及签名安装继续独立保存。

[架构](docs/总体架构设计.md) · [协作](docs/智能体协作机制.md) · [进度](docs/开发进度.md) · [验收](docs/验收记录.md) · [迁移](docs/旧工程清理与迁移清单.md)

## Windows 接收与离线检查

在已有仓库根目录打开 PowerShell，保存并关闭 Word，使用项目的多端同步接收器。它只快进更新干净的 main 分支，并检查 Git LFS。接收成功后核对冻结推理所用的 11 份文件。旧工作副本可能仍保留 CRLF，下面的第二条命令只将与提交内容相差整份换行的文件还原为 LF。如果发现其他内容改动，检查会在写入前停止。移除 `--restore-lf` 可只读检查。

```powershell
py -3 -X utf8 .agents/skills/multi-device-sync/scripts/receive.py --repo .
if ($LASTEXITCODE -eq 0) { py -3 -X utf8 z-mediplanagent-v2/research/check_checkout.py --restore-lf }
```

首次接收时可在短路径的空目录下执行 `git clone -c core.autocrlf=false https://github.com/AndrewHuStudio/thesis-writing.git`，再执行 `cd thesis-writing`。保留同级 m-MediGraph 与 b-任务书 目录。

以下命令从仓库根目录运行。Windows 冻结预测固定使用仓库根目录的 `.venv\gcn-win\Scripts\python.exe`。新机可用 Python 3.12 创建并共用这个环境。如果已有独立的 gcn-win 训练环境，先将下一段首行的目录改成 `.\.venv\mediplan-v2`，以免改动训练依赖。

```powershell
$envDir = '.\.venv\gcn-win'
if (!(Test-Path "$envDir\Scripts\python.exe")) { py -3.12 -m venv $envDir }
$python = (Resolve-Path "$envDir\Scripts\python.exe").Path
Set-Location .\z-mediplanagent-v2
& $python -m pip install -r requirements.txt
& $python -I -B -X utf8 . --help
$case = '..\b-任务书\03-小型门诊首层'
& $python -I -B -X utf8 . check --brief "$case\成都武侯小型门诊首层设计任务书.docx" --site "$case\ZP-03_场地总平面条件底图_单位米.dxf"
& $python -I -B -X utf8 research\verify_mlp.py
```

最后两步分别核对完整成都委托的导入和冻结模型推理环境，不向 DS1 发送请求。

主仓库不包含密钥、知识库原件、索引或本机任务数据库。新检出可直接做离线开发。真实检索需另行准备[知识库](knowledge/README.md)。`zp03-01` 保存在原开发机，恢复该任务需要原机的完整检查点与请求账本，不能在空目录用同名任务代替。

## macOS 本机启动

在 V2 根目录执行。已配置的 macOS 研究环境为 Python 3.12。首次在另一台电脑建立环境时执行前两行，已有环境直接设置 PY。

```sh
uv venv --python 3.12 workspace/temp/langgraph-1231/venv
uv pip install --python workspace/temp/langgraph-1231/venv/bin/python -r requirements.txt
PY=workspace/temp/langgraph-1231/venv/bin/python
"$PY" -I -B -X utf8 . --help
"$PY" -I -B -X utf8 . knowledge status
```

DS1 读取仓库根的本地 .env，字段为 BaseURL、AGENT_MODEL 和 API_KEY。服务地址和模型必须与 infrastructure/deepseek.py 的已选路由一致。不要把密钥写入项目。知识原件和运行索引见 [knowledge](knowledge/README.md)。冻结预测使用相邻 m-MediGraph 的训练入口与权重，macOS 与当前解释器共用 Torch，Windows 按原研究配置使用仓库的 .venv/gcn-win。

## 以完整委托为起点

当前联调使用成都武侯小型门诊首层，保留原始 DOCX 和 ZP-03 DXF。先本地检查，只有明确授权的内容才可送往 DS1。check 的计数来自辅助解析，未解析的表格仍由 Analyst 对照原始委托。PDF 场地预览没有可计算边界，配套 DXF 或闭合场地 JSON 才能用于设计。

```sh
BRIEF=../b-任务书/03-小型门诊首层/成都武侯小型门诊首层设计任务书.docx
SITE=../b-任务书/03-小型门诊首层/ZP-03_场地总平面条件底图_单位米.dxf
"$PY" -I -B -X utf8 . check --brief "$BRIEF" --site "$SITE"
"$PY" -I -B -X utf8 . status zp03-01
```

run 与 resume 会按授权发送文本与本地坐标并产生 API 费用。新任务必须用新编号。已存在任务用 status 读回，不要因等待时间长重复启动。已完成或封存的任务不能恢复。下列命令分别展示新任务与控制方式，根据当前状态选用。

```sh
"$PY" -I -B -X utf8 . run TASK_ID --input REVIEWED.json --allow-ds1
"$PY" -I -B -X utf8 . pause TASK_ID
"$PY" -I -B -X utf8 . resume TASK_ID --allow-ds1
"$PY" -I -B -X utf8 . stop TASK_ID
"$PY" -I -B -X utf8 . draw COMPLETED_TASK_ID
```

- run 支持和 check 相同的 --brief、--site，或者 --input 指定已核对的 JSON。intake 只在本机输出委托内容，注意保护终端和重定向文件。输入结构为 project 对象，内含 commission、layout_site 和可选的正文摘要 source_sha256。另一种结构以 commission 和 site 为根字段，可附 requirements、journeys、access_rules。后者保留事先确认的指标和行程，不能用来缩减原委托。
- 默认 design 调用四角色。solo 只运行 Analyst，brief 运行两人房表评审。--pause-after 可在指定节点后暂停。遇到图内请求补充或暂停在角色调用之前，可用 resume 的 --reply 提供已审阅的说明。pause 和 stop 在节点边界生效，不能撤销已经发出的请求。
- 成果在 workspace/langgraph/TASK_ID/。graph.sqlite 保存原生检查点，requests.sqlite 保存请求摘要、响应和用量。result.json 保存阶段结果与交接记录。Lead 选案并由本机重新复核后生成 plan.svg。draw 从同一检查点重验重绘，不请求模型。建筑专业审查仍需另做。
- 未知送达会保留占位，禁止自动重发。不要修改账本、删除工作目录或换编号绕过。闭合边界和文本检测不能代替人工披露审阅。

本地回归入口为 `"$PY" -I -B -X utf8 . test`。研究复验与前端运行分别见 [research](research/README.md) 和 [frontend](frontend/README.md)。
