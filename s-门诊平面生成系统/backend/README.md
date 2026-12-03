# 门诊平面生成后端 Demo

主智能体与工作流在 `orchestration/`，专业执行入口在 `agents/`，共享计算在 `domain/`。开发入口见[产品架构](../ARCHITECTURE.md)，插件对接见[逐行 JSON 协议](../contracts/README.md)。

## 首层需求分析与拓扑交接

在 Rhino 聊天中可直接委托起草首层，也可打开已保存的 JSON 草稿后测面积、核对患者去向或局部修改。建筑外轮廓同时存在两个待选版本时，先核对采用哪一个。草稿目录内打开的文件沿用原路径，外部样例在草稿目录创建工作副本。草稿探索图谱与正式交接的入口见[产品架构](../ARCHITECTURE.md)。

在 Rhino 的「添加任务书」中选择含部门面积表和编号空间清单的 DOCX。核对附件，点击发送箭头，面板会生成首层需求草稿，显示配置表、红线边长和场地进场点。点入口名称可沿红线重选，再一次确认全部进场点。也可先自绘闭合折线，再选择它作为红线。任务书明确给出的首层固定外轮廓单独保留。坐标均为项目局部 XY，单位为米。

已有案例可直接查阅。需要新依据时按具体问题检索，返回实际核对到的项目页及资料缺口。首层正式拓扑交接只携带建筑师选用的案例。规范工具从项目知识库定位专题并核对原页，支持儿科分区、急诊入口与联系、抢救室每床面积。文件变更、版本冲突、无法读取或未定位条文时均退回待核查。

自动案例检索调用[腾讯云元宝搜索 SearchPro](https://cloud.tencent.com/document/api/1806/121811)。开通搜索服务后，在仓库根目录的本机 `.env` 或环境变量配置 `TENCENTCLOUD_SECRET_ID` 和 `TENCENTCLOUD_SECRET_KEY`。每轮对允许的案例来源各发一次站内搜索，交替使用本轮关键词。搜索结果通过项目原网页核对后才会进入案例列表。直接提供案例网址时可跳过搜索。

规范接入沿用 IMA 接口，可用 `IMA_API_SCRIPT` 指定本机接入脚本。规范原件及 OCR 缓存位于 `%LOCALAPPDATA%/OutpatientRhino/standards`。

每次操作后面板自动保存 JSON 草稿。「＋ → 打开首层需求草稿」可继续。核算通过，且建筑师确认场地、规范和配置表后，可导出版本化的 `floor_topology_input.v1`。其中 `spaces` 按任务书编号列项，`count` 表示处数，`target_net_m2` 是每处目标净面积。关系指向清单编号，`scope` 记录“至少一组”等适用范围。`transfer_window` 仅交接物品，`route_tasks` 单列人员和物流场景。拓扑接收接口读取整层交接包；单区 GCN 的 2–12 间演示入口仍用原有 `program`。

Rhino 上传确认后会调用需求分析模型。模型读取本次任务书的段落和表格，生成带原文引句的解读，并针对明确的使用场景提出候选流线。程序核对引句、空间编号和步骤引用，再把解读存入草稿与交接包的 `agent_analysis`。空间数量、面积、边界与已识别的明确关系由本机工具提取或校验。只有来源已核对的规范可以进入规范约束。分批解读中断时保留同源、同版本且引句通过核对的批次。重试后仍执行完整校验，成功才交付草稿。案例和规范的检索证据独立保存，明确选用或确认后才应用到草稿。

从仓库根目录也可生成草稿、恢复草稿或核验已导出的交接包。以下首条命令只做本地提取；加上 `--allow-api` 会同时运行需求分析智能体。输出路径须为新文件。

```powershell
$backend = 's-门诊平面生成系统/backend'
$python = '.venv/gcn-win/Scripts/python.exe'
& $python -X utf8 "$backend/run.py" requirements --brief 'b-任务书/片区综合医院建筑设计任务书.docx' --out '首层草稿.json'
& $python -X utf8 "$backend/run.py" requirements --action resume --input '首层草稿.json'
& $python -X utf8 "$backend/run.py" requirements --action receive --input '首层需求交接.json'
```

[指定任务书的首层需求草稿](examples/片区综合医院_首层需求草稿.json) 含 8 个部门、85 项空间和 4 个流线场景。五个候选案例和四项规范原页证据已列入草稿，建筑师的选择与确认留空。第一版的整层表格解析支持此类列结构；其他版式需先整理空间表，跨层服务保留为联系条件。

验收输入的 SHA-256 为 `a5a2f1f49145dc21faed1b9bcfb6782005d2f776bf5ffb4594d002f350ce5bd0`。实际核算为房间与开放功能区 2,758 m²、部门内交通与构造 1,422 m²、全层共享交通与构造 1,220 m²。用同一草稿的副本输入测试确认后，接收端可读取 116 个有唯一编号的 `space_instances`。例如 `M08.1` 和 `M08.2` 都归属清单项 `M08`；“至少一组”仍由拓扑阶段分配。真实项目确认记录保存在建筑师自己的草稿中。这一早期样例最初用于核对需求与交接读取。后续独立 Rhino 测试已用同规模的正式输入生成整层拓扑并逐项核对房间实例，详见[协调调度与草稿续做验收](../docs/协调调度与草稿续做验收.md)。

单区出图的 `run` 入口也可独立于 Rhino 使用。它接收米制二维闭合建筑边界和门诊空间清单，输出布局坐标、质检和概念评估 JSON。该生成工作流由 LangGraph 串联阶段，检查点仅在本次进程中保留。聊天入口 `coordinate` 根据本轮目标与工具回执继续调度，跨轮草稿、图谱和方案由 Rhino 会话保存。

## MediPlan 总图与 Studio

总图先调用协调智能体，接收需求分析和调研回执，再按本轮动作进入拓扑或单区出图子图。两张子图都可以在 Studio 展开。结果中的 `steps` 记录动作、状态和耗时，`artifacts` 带回草稿、图谱与出图报告。Rhino 的 `coordinate` 管道也运行总图的协调节点。专业阶段由 Rhino 按文档状态单独发起，运行记录按同一轮编号关联。[面板调试记录与 LangSmith 同步](../rhino/README.md)

从仓库根目录用内置单区样例运行总图。首轮返回待审阅的拓扑，出图须在下一轮提交当前图谱和确认校验码。

```powershell
$backend = 's-门诊平面生成系统/backend'
$python = '.venv/gcn-win/Scripts/python.exe'
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$case = (Get-Content -LiteralPath "$backend/examples/outpatient_topology.json" -Raw -Encoding UTF8 | ConvertFrom-Json).input
$request = @{ message='开始生成平面'; boundary=$case.site.boundary; entrance_edge=$case.site.entrance_edge
              program=$case.brief; program_confirmed=$true; select='central' }
$request | ConvertTo-Json -Depth 50 -Compress | & $python -X utf8 "$backend/run.py" mediplan --pipe
```

在本机开发环境安装 `langgraph-cli[inmem]`，从后端目录运行 `langgraph dev`。登录 [LangSmith](https://smith.langchain.com/)，在工作区左侧进入 **Studio → Connect a local server**，将 **Base URL** 设为 `http://127.0.0.1:2024`。连接后选择 `mediplan`，在 **Graph** 查看总图，在 **Interact** 中展开本轮的 `coordinate → steps` 查看案例工具回执和耗时。Studio 的输入为 `{"request": {...}}`，内层与管道请求相同。明确授权后可在 Studio 的 `request` 中设 `allow_api: true` 使用外部模型和调研工具，命令行使用 `--allow-api`。本地调试可设 `LANGSMITH_TRACING=false`。

Studio 通过 `langgraph.json` 读取仓库根目录的 `.env`。在这一份文件中维护 LangSmith、API 易和腾讯云搜索配置。启用云端追踪时配置 `LANGSMITH_API_KEY` 和 `LANGSMITH_TRACING=true`，可用 `LANGSMITH_PROJECT` 指定追踪项目。修改后重启 `langgraph dev`，使 Studio 载入新配置。

## Windows 快速运行

从仓库根目录执行，复用现有 PyTorch、Shapely 和 NetworkX 环境，不修改训练脚本：

```powershell
$backend = 's-门诊平面生成系统/backend'
$python = '.venv/gcn-win/Scripts/python.exe'
uv pip install --python $python -r "$backend/requirements.txt"
& $python -X utf8 "$backend/run.py" run --input "$backend/examples/jiaxing_nuclear_medicine.json"
& $python -X utf8 -m unittest discover -s $backend -p 'test_*.py' -v
```

上例从嘉兴市第一医院迁建工程一层标注选取 8 个核医学相关空间，保留空间编号、相对面积及三组有门洞的直连关系，调用两组本地 GCN 权重生成候选。特殊候诊 16 m² 是演示尺度，366 m² 的边界、入口和客流为重排设定。原四房示例保留在 `examples/l_shape.json`。若另需保存报告，增加 `--out` 指定一个不存在的文件。

[嘉兴案例原图局部与两套生成方案对照](examples/jiaxing_nuclear_medicine_comparison.png)

## 有任务书、无任务书

从仓库根目录的本地 `.env`（或环境变量）读取 `APIYI_BASE_URL`、`APIYI_API_KEY` 和 `APIYI_MODEL`。总调度、需求分析、拓扑建议和可选布局建议共用 `APIYI_MODEL`，默认 `gpt-6.1-sol`。默认不联网；只有显式传入 `--allow-api` 才调用 API 易。任务书先在本地提取，上传时只发送文字及边界摘要。选择真实任务书之前，先由使用者确认并脱敏；不发送原文件、边界坐标或模型权重，也不记录密钥。

```powershell
$draft = Join-Path $env:TEMP ('outpatient-draft-' + [guid]::NewGuid().ToString('N') + '.json')
& $python -X utf8 "$backend/run.py" propose --input "$backend/examples/l_shape.json" --brief "$backend/examples/brief.txt" --allow-api --out $draft
# 省略 --brief 时，模型根据边界摘要拟定房间清单，仍需确认。
# 检查并修订 $draft 后再生成；后一步的 --allow-api 只用于匿名拓扑建议，可省略。
& $python -X utf8 "$backend/run.py" run --input "$backend/examples/l_shape.json" --program $draft --allow-api
```

- 任务书支持 `.txt`、`.docx` 和文本型 `.pdf`。扫描件无 OCR，空文件会报错，不会默默切换到无任务书模式。任务书没写的关键尺寸可在草稿中留空，确认前必须补齐。
- 本地 `extract --pipe` 接收 `path` 或粘贴的 `brief`，返回文字与 `design_boundary`。文件支持 DOCX、带文字层的 PDF、PPTX、XLSX 和 UTF-8 TXT。附件预览在本机生成。可识别“可布置范围为东西向 12 m、南北向 16 m 的矩形”，也可识别“建筑外轮廓顶点（米）：(0,0)、(12,0)、(12,16)、(0,16)”。矩形采用西南角局部原点。只给面积、尺寸与面积冲突、顶点无法构成有效轮廓等情况返回 `unresolved` 和原因，仍可独立拟定清单。
- 缺省 `boundary` 时，`propose` 将识别出的几何及出处保存在草稿的 `design_boundary` 中，`run` 可随已核对的清单读取该边界。显式给定的边界优先。指定 `entrance_point` 时应同时给出 `entrance_edge`，坐标按米计且应在该边内部。原有仅指定边号的输入继续使用边中点。
- 草稿通过 `--out` 交给用户核对；无任务书时，模型只能建议可选连接，不会将推测标为必连或禁连。`run --program` 视为调用方已完成确认。使用示例中的内嵌 `program` 效果相同。
- 第二阶段发送房间匿名 ID、类型、允许的可选关系和分数。若外部建议失败，报告中标记降级，仍可使用本地 GCN；外部建议不能修改必连、禁连、面积和净宽。

## 输入、输出与适用边界

- `boundary` 用米表示单个建筑外轮廓，首尾点必须相同，每点为 `[x, y]`。允许凹形和斜边，跨度不设固定上限。搜索耗时随可布置区域的大小而变化。可用从零开始编号的 `entrance_edge` 指定入口边，省略时取最长边作为建议入口。
- 每次生成 2–12 间矩形房，使用 0.5 米搜索网格；房间直连只在共享边上有符合宽度的门洞才算实现。布局从现有 GCN 预测起步，算法只尝试两种确定性的走廊与摆位搜索，不保证任意边界下都能找到方案。
- 标准输出为一行一条 UTF-8 JSON，包含 `stage` 事件和最终 `result` 或 `error`。成功报告包含坐标已转换回输入坐标系的平面与评估，模型候选框另外标为局部坐标。退出码 `0` 表示完成或草稿可审，`2` 表示两次搜索或审查均未找到可交付布局，`1` 表示输入或工具错误。
- 视觉可达性采用二维直视线，流线共用长度采用指定起终点的最短示意路线。未设置分析对象时明确标记未评估。示例参数不是规范阈值；这些结果不表示建筑或临床合规。
- Rhino 插件在 `run` 输入中设置 `compare_schemes: true`。该模式最多搜索四次，保留最多两个分别通过质检的布局。走廊形状不同，或至少一间房的中心移动 1 m 及以上，才计为不同候选。报告的 `schemes` 逐项包含搜索策略、平面、静态评估和演示客流轨迹。顶层 `layout`、`evaluation` 默认对应首个合格方案。省略比较选项时沿用原有单方案搜索和报告格式。

独立拓扑入口 `topology --pipe` 支持空输入、首层草稿、正式交接和多源增量。存在可映射房间时默认读取项目已训练的 GCN 权重。可用 `use_gcn=false` 比较纯规则方案。图谱审查保留原始分、映射范围与实际采纳的门。[拓扑架构与输入协议](../docs/拓扑智能体架构与算法.md) · [GCN 开关与三智能体协作实测](../docs/GCN辅助与智能体协作验证.md)
